"""NSE End-of-Day F&O Bhavcopy Data Provider.

Ingests real historical NSE F&O bhavcopy data using nselib:
- Validates 4-quarter window guard (rejects dates older than 365 days).
- Retrieves trading holiday calendar to skip non-trading days.
- Downloads daily F&O bhavcopy with rate-limiting (1.5s delay) and exponential backoff retries.
- Caches raw bhavcopy data locally as CSV files in data/raw/bhav_{YYYY-MM-DD}.csv.
- Prefers bhavcopy's reliable 'UndrlygPric' for underlying index spot, with capital_market.index_data fallback.
- Filters options: drops zero volume AND zero OI rows, non-positive price rows, and past expiries.
- Uses settlement price when present, else close price.
- Solves Black-Scholes implied volatilities (r=0.065, q=0.0) and tracks solver convergence.
- Detects volatility shocks: flags shock_flag=True when day-over-day |ΔATM IV| >= 0.03 (approx. 95th percentile jump shock).
"""

from datetime import datetime, date, timedelta
import logging
import os
import time
from typing import Dict, Iterable, List, Optional, Set, Tuple, Union
import numpy as np
import pandas as pd

import nselib
from nselib import derivatives, capital_market

from config import DEFAULT_RISK_FREE_RATE, DEFAULT_DIVIDEND_YIELD, MIN_OPTION_PRICE
from ingestion.base import DataProvider
from ingestion.upstox_provider import enforce_four_quarter_window
from iv_surface.builder import RawChainSnapshot, OptionQuote
from pricing.iv_solver import solve_iv

logger = logging.getLogger(__name__)


class BhavcopyProvider(DataProvider):
    """NSE End-of-Day F&O Bhavcopy Data Provider implementing DataProvider."""

    def __init__(
        self,
        raw_data_dir: str = "data/raw",
        r: float = DEFAULT_RISK_FREE_RATE,
        q: float = DEFAULT_DIVIDEND_YIELD,
        delay_sec: float = 1.5,
        max_retries: int = 3,
        days: int = 365,
        min_price: float = MIN_OPTION_PRICE,
        otm_only: bool = True,
    ):
        self.raw_data_dir = raw_data_dir
        self.r = r
        self.q = q
        self.delay_sec = delay_sec
        self.max_retries = max_retries
        self.days = days
        self.min_price = min_price
        self.otm_only = otm_only
        os.makedirs(self.raw_data_dir, exist_ok=True)

        # Ingestion metrics
        self.days_skipped: List[Tuple[str, str]] = []  # (date_str, reason)
        self.cached_days_loaded: int = 0
        self.downloaded_days: int = 0
        self.rows_dropped_zero_vol_oi: int = 0
        self.rows_dropped_zero_price: int = 0
        self.rows_dropped_penny_options: int = 0
        self.rows_dropped_itm: int = 0
        self.rows_dropped_past_expiry: int = 0
        self.total_quotes_processed: int = 0
        self.total_iv_solved: int = 0
        self.total_iv_success: int = 0

        # State for day-over-day ATM shock detection
        self.prev_atm_iv: Optional[float] = None

    def get_nse_holidays(self) -> Set[date]:
        """Fetch official NSE trading holiday calendar dates."""
        holidays: Set[date] = set()
        try:
            h_df = nselib.trading_holiday_calendar()
            if h_df is not None and not h_df.empty and "tradingDate" in h_df.columns:
                for d_str in h_df["tradingDate"].dropna().unique():
                    try:
                        dt = pd.to_datetime(d_str, format="%d-%b-%Y").date()
                        holidays.add(dt)
                    except Exception:
                        pass
        except Exception as e:
            logger.warning(f"Could not fetch NSE trading holiday calendar: {e}")
        return holidays

    def get_trading_days(
        self,
        start_date: Union[datetime, date],
        end_date: Union[datetime, date],
    ) -> List[date]:
        """Build list of trading days skipping weekends and exchange holidays."""
        enforce_four_quarter_window(start_date)

        start_d = start_date.date() if isinstance(start_date, datetime) else start_date
        end_d = end_date.date() if isinstance(end_date, datetime) else end_date

        holidays = self.get_nse_holidays()
        trading_days: List[date] = []

        cur = start_d
        while cur <= end_d:
            if cur.weekday() >= 5:  # Saturday or Sunday
                pass
            elif cur in holidays:
                self.days_skipped.append((cur.strftime("%Y-%m-%d"), "Exchange holiday"))
            else:
                trading_days.append(cur)
            cur += timedelta(days=1)

        return trading_days

    def _fetch_bhavcopy_df(self, trade_date: date) -> Optional[pd.DataFrame]:
        """Retrieve bhavcopy dataframe from local CSV cache or via nselib API."""
        date_str = trade_date.strftime("%Y-%m-%d")
        csv_path = os.path.join(self.raw_data_dir, f"bhav_{date_str}.csv")

        if os.path.exists(csv_path):
            try:
                df = pd.read_csv(csv_path)
                self.cached_days_loaded += 1
                return df
            except Exception as e:
                logger.warning(f"Error reading cache {csv_path}: {e}. Refetching from API.")

        # Query nselib with retries and exponential backoff
        trade_date_nselib = trade_date.strftime("%d-%m-%Y")
        for attempt in range(1, self.max_retries + 1):
            try:
                time.sleep(self.delay_sec)
                df = derivatives.fno_bhav_copy(trade_date=trade_date_nselib)
                if df is not None and not df.empty:
                    df.to_csv(csv_path, index=False)
                    self.downloaded_days += 1
                    return df
                else:
                    self.days_skipped.append((date_str, "Empty bhavcopy returned"))
                    return None
            except Exception as e:
                logger.warning(
                    f"Attempt {attempt}/{self.max_retries} failed for {trade_date_nselib}: {e}"
                )
                if attempt == self.max_retries:
                    self.days_skipped.append((date_str, f"API error after {self.max_retries} retries: {e}"))
                    return None
                time.sleep(self.delay_sec * (2 ** (attempt - 1)))

        return None

    def _get_spot_price(self, df_opts: pd.DataFrame, symbol: str, trade_date: date) -> Optional[float]:
        """Extract spot price preferring bhavcopy 'UndrlygPric' with index_data fallback."""
        # 1. Prefer reliable bhavcopy UndrlygPric / UNDERLYING_PRICE
        for col in ["UndrlygPric", "UNDERLYING_PRICE", "UndrlygVal", "UNDERLYING_VALUE"]:
            if col in df_opts.columns:
                valid_vals = df_opts[col].dropna()
                if len(valid_vals) > 0 and float(valid_vals.iloc[0]) > 0:
                    return float(valid_vals.iloc[0])

        # 2. Fallback to capital_market.index_data
        idx_name = "NIFTY 50" if symbol.upper() == "NIFTY" else "NIFTY BANK"
        try:
            date_str = trade_date.strftime("%d-%m-%Y")
            idx_df = capital_market.index_data(index=idx_name, from_date=date_str, to_date=date_str)
            if idx_df is not None and not idx_df.empty:
                for close_col in ["CLOSE_INDEX_VAL", "Close", "Closing_Value"]:
                    if close_col in idx_df.columns:
                        val = float(idx_df[close_col].iloc[0])
                        if val > 0:
                            return val
        except Exception as e:
            logger.warning(f"Fallback index_data failed for {symbol} on {trade_date}: {e}")

        return None

    def _determine_shock(self, quotes: List[OptionQuote], spot: float) -> bool:
        """Determine if current trading day experienced an ATM volatility regime shock.

        Rule:
        - Identify front-expiry Call quote closest to ATM (strike closest to spot).
        - Compute its implied volatility.
        - If absolute day-over-day change |ΔATM IV| >= 0.03 (approx 95th percentile jump shock),
          mark shock_flag = True.
        """
        if not quotes:
            return False

        # Find front expiry
        min_tte = min(q.tte for q in quotes)
        front_calls = [q for q in quotes if q.is_call and abs(q.tte - min_tte) < 0.01 and q.iv is not None and q.iv > 0]
        if front_calls:
            atm_quote = min(front_calls, key=lambda q: abs(q.strike - spot))
        else:
            front_quotes = [q for q in quotes if abs(q.tte - min_tte) < 0.01 and q.iv is not None and q.iv > 0]
            if not front_quotes:
                return False
            atm_quote = min(front_quotes, key=lambda q: abs(q.strike - spot))
        current_atm_iv = atm_quote.iv

        is_shock = False
        if self.prev_atm_iv is not None and current_atm_iv is not None:
            delta_iv = abs(current_atm_iv - self.prev_atm_iv)
            if delta_iv >= 0.03:
                is_shock = True

        self.prev_atm_iv = current_atm_iv
        return is_shock

    def fetch_snapshots(
        self,
        symbol: str = "NIFTY",
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: Optional[int] = None,
        trading_days: Optional[List[date]] = None,
    ) -> Iterable[RawChainSnapshot]:
        """Fetch sequence of option chain snapshots from NSE bhavcopy."""
        if trading_days is None:
            now = datetime.now()
            if end_date is None:
                end_date = now
            if start_date is None:
                start_date = datetime.combine(end_date.date() - timedelta(days=self.days), datetime.min.time())

            trading_days = self.get_trading_days(start_date, end_date)
            if limit is not None and limit > 0:
                trading_days = trading_days[-limit:]
        elif limit is not None and limit > 0:
            trading_days = trading_days[-limit:]

        symbol_clean = symbol.strip().upper()

        for t_date in trading_days:
            df = self._fetch_bhavcopy_df(t_date)
            if df is None or df.empty:
                continue

            # Identify symbol column
            sym_col = "TckrSymb" if "TckrSymb" in df.columns else ("SYMBOL" if "SYMBOL" in df.columns else None)
            if sym_col is None:
                self.days_skipped.append((t_date.strftime("%Y-%m-%d"), "Missing symbol column"))
                continue

            # Identify option type column
            opt_col = "OptnTp" if "OptnTp" in df.columns else ("OPTION_TYP" if "OPTION_TYP" in df.columns else None)
            if opt_col is None:
                self.days_skipped.append((t_date.strftime("%Y-%m-%d"), "Missing option type column"))
                continue

            # Filter symbol and option types (CE, PE)
            sym_mask = df[sym_col].astype(str).str.strip().str.upper() == symbol_clean
            opt_mask = df[opt_col].astype(str).str.strip().str.upper().isin(["CE", "PE"])
            df_opts = df[sym_mask & opt_mask].copy()

            if df_opts.empty:
                self.days_skipped.append((t_date.strftime("%Y-%m-%d"), f"No {symbol_clean} option rows"))
                continue

            # Determine spot price
            spot = self._get_spot_price(df_opts, symbol_clean, t_date)
            if spot is None or spot <= 0:
                self.days_skipped.append((t_date.strftime("%Y-%m-%d"), "No valid spot price found"))
                continue

            # Identify key columns
            exp_col = "XpryDt" if "XpryDt" in df_opts.columns else "EXPIRY_DT"
            strike_col = "StrkPric" if "StrkPric" in df_opts.columns else "STRIKE_PR"
            vol_col = "TtlTradgVol" if "TtlTradgVol" in df_opts.columns else "CONTRACTS"
            oi_col = "OpnIntrst" if "OpnIntrst" in df_opts.columns else "OPEN_INT"
            settle_col = "SttlmPric" if "SttlmPric" in df_opts.columns else "SETTLE_PR"
            close_col = "ClsPric" if "ClsPric" in df_opts.columns else "CLOSE"

            # Parse expiries
            exp_series = pd.to_datetime(df_opts[exp_col], errors="coerce")
            trade_dt = datetime(t_date.year, t_date.month, t_date.day, 15, 30)

            quotes: List[OptionQuote] = []
            quotes_to_solve = []

            for idx, row in df_opts.iterrows():
                exp_d = exp_series.loc[idx]
                if pd.isna(exp_d):
                    self.rows_dropped_past_expiry += 1
                    continue

                diff_days = (exp_d.date() - t_date).days
                if diff_days < 0:
                    self.rows_dropped_past_expiry += 1
                    continue

                # Filter zero volume AND zero open interest
                vol = float(row[vol_col]) if (vol_col in row and pd.notna(row[vol_col])) else 0.0
                oi = float(row[oi_col]) if (oi_col in row and pd.notna(row[oi_col])) else 0.0
                if vol <= 0.0 and oi <= 0.0:
                    self.rows_dropped_zero_vol_oi += 1
                    continue

                # Settlement price preferred over close
                price = float(row[settle_col]) if (settle_col in row and pd.notna(row[settle_col]) and float(row[settle_col]) > 0) else (
                    float(row[close_col]) if (close_col in row and pd.notna(row[close_col])) else 0.0
                )
                if price <= 0.0:
                    self.rows_dropped_zero_price += 1
                    continue

                # Drop penny options with price below Rs 1
                if price < self.min_price:
                    self.rows_dropped_penny_options += 1
                    continue

                strike = float(row[strike_col])
                opt_type = str(row[opt_col]).strip().upper()
                is_call = (opt_type == "CE")
                tte = max(diff_days, 0.5) / 365.0

                # Use out-of-the-money options only (puts for strikes below forward, calls above)
                if self.otm_only:
                    forward = spot * np.exp((self.r - self.q) * tte)
                    is_otm = (is_call and strike >= forward) or ((not is_call) and strike < forward)
                    if not is_otm:
                        self.rows_dropped_itm += 1
                        continue

                q = OptionQuote(
                    strike=strike,
                    tte=tte,
                    is_call=is_call,
                    price=price,
                    bid=0.0,
                    ask=0.0,
                    iv=None,
                )
                quotes.append(q)
                quotes_to_solve.append((len(quotes) - 1, price, strike, tte, is_call))

            self.total_quotes_processed += len(quotes)

            # Solve IV in vector batch for this day
            if quotes_to_solve:
                indices = [item[0] for item in quotes_to_solve]
                prices_arr = np.array([item[1] for item in quotes_to_solve], dtype=np.float64)
                strikes_arr = np.array([item[2] for item in quotes_to_solve], dtype=np.float64)
                ttes_arr = np.array([item[3] for item in quotes_to_solve], dtype=np.float64)
                calls_arr = np.array([item[4] for item in quotes_to_solve], dtype=bool)

                self.total_iv_solved += len(quotes_to_solve)
                solved_ivs, valid_mask = solve_iv(
                    price=prices_arr,
                    spot=spot,
                    strike=strikes_arr,
                    tte=ttes_arr,
                    is_call=calls_arr,
                    r=self.r,
                    q=self.q,
                )
                self.total_iv_success += int(np.sum(valid_mask))

                for pos, i in enumerate(indices):
                    if valid_mask[pos]:
                        quotes[i].iv = float(solved_ivs[pos])

            # Determine shock flag
            shock_flag = self._determine_shock(quotes, spot)

            snapshot = RawChainSnapshot(
                timestamp=trade_dt,
                symbol=symbol_clean,
                spot_price=spot,
                quotes=quotes,
                shock_flag=shock_flag,
            )

            yield snapshot
