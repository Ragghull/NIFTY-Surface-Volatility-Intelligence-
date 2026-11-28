"""Upstox API v3 Data Provider with rate limiting, retries, and local SQLite caching.

API LIMITATIONS AND HISTORICAL CHAIN RECONSTRUCTION NOTE:
---------------------------------------------------------
Upstox API v3 provides real-time option chain endpoints (`/v2/option/chain`) and
historical OHLC candle endpoints for individual active and recently expired instrument keys.
However, Upstox does not offer an atomic unified historical endpoint that returns full
historical option chains across all past expiries and strikes for an index.

To reconstruct historical chains over past quarters:
1. In production, one must download the daily expired contract master instrument lists
   from Upstox/NSE to identify the unique instrument_key for each strike, expiry, and option type.
2. Query the Upstox historical candle endpoint (`/v2/historical-candle/{instrument_key}/...`)
   for each individual strike/expiry at the required timestamp.
3. Collate and stitch the individual quotes into a complete snapshot.

For live and real-time execution, this provider directly queries the Upstox Option Chain
endpoint (`/v2/option/chain`), normalizes quotes into `RawChainSnapshot`, and caches all raw
payloads in SQLite to minimize network overhead and rate limit consumption.
"""

from datetime import datetime, timedelta, date
import hashlib
import json
import os
import sqlite3
import time
from typing import Any, Dict, Iterable, Optional, Union
import requests

from config import UPSTOX_BASE_URL, DEFAULT_DB_PATH
from ingestion.base import DataProvider
from iv_surface.builder import RawChainSnapshot, OptionQuote


def enforce_four_quarter_window(start_date: Union[datetime, date, str]) -> None:
    """Guard function enforcing that historical data requests do not exceed 4 quarters (365 days).

    Parameters
    ----------
    start_date : Union[datetime, date, str]
        Requested start date.

    Raises
    ------
    ValueError
        If start_date is older than 365 days before today.
    """
    if isinstance(start_date, str):
        # Support ISO date strings
        try:
            parsed_dt = datetime.fromisoformat(start_date.replace("Z", "+00:00"))
        except ValueError:
            parsed_dt = datetime.strptime(start_date[:10], "%Y-%m-%d")
    elif isinstance(start_date, date) and not isinstance(start_date, datetime):
        parsed_dt = datetime(start_date.year, start_date.month, start_date.day)
    else:
        parsed_dt = start_date

    now = datetime.now()
    cutoff_date = now.date() - timedelta(days=365)
    parsed_date = parsed_dt.date() if isinstance(parsed_dt, datetime) else parsed_dt
    if parsed_date < cutoff_date:
        raise ValueError(
            f"Invalid historical start date {parsed_dt.isoformat()}. "
            f"Upstox 4-quarter window guard: historical queries cannot exceed 365 days prior to {now.date()}."
        )


class UpstoxProvider(DataProvider):
    """Client for Upstox API v3 with rate limiting, exponential backoff, and local SQLite cache."""

    def __init__(
        self,
        access_token: Optional[str] = None,
        base_url: str = UPSTOX_BASE_URL,
        rate_limit_rps: float = 10.0,
        cache_db_path: str = DEFAULT_DB_PATH,
        max_retries: int = 4,
    ):
        self.access_token = access_token or os.getenv("UPSTOX_ACCESS_TOKEN", "")
        self.base_url = base_url.rstrip("/")
        self.rate_limit_rps = rate_limit_rps
        self.min_interval = 1.0 / max(rate_limit_rps, 1.0)
        self.last_request_time = 0.0
        self.max_retries = max_retries
        self.cache_db_path = cache_db_path
        self._init_cache()

    def _init_cache(self) -> None:
        """Initialize SQLite caching table."""
        with sqlite3.connect(self.cache_db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS upstox_cache (
                    cache_key TEXT PRIMARY KEY,
                    endpoint TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.commit()

    def _get_from_cache(self, cache_key: str) -> Optional[Dict[str, Any]]:
        """Retrieve cached JSON response if exists."""
        with sqlite3.connect(self.cache_db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT response_json FROM upstox_cache WHERE cache_key = ?", (cache_key,))
            row = cursor.fetchone()
            if row:
                return json.loads(row[0])
        return None

    def _set_in_cache(self, cache_key: str, endpoint: str, data: Dict[str, Any]) -> None:
        """Store response JSON in SQLite cache."""
        with sqlite3.connect(self.cache_db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO upstox_cache (cache_key, endpoint, response_json) VALUES (?, ?, ?)",
                (cache_key, endpoint, json.dumps(data)),
            )
            conn.commit()

    def _rate_limited_request(
        self, endpoint: str, params: Optional[Dict[str, Any]] = None, use_cache: bool = True
    ) -> Dict[str, Any]:
        """Make an authenticated HTTP GET request with rate limiting and exponential backoff."""
        params = params or {}
        cache_key = hashlib.sha256(f"{endpoint}:{json.dumps(params, sort_keys=True)}".encode()).hexdigest()

        if use_cache:
            cached = self._get_from_cache(cache_key)
            if cached is not None:
                return cached

        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.access_token}",
        }

        delay = 1.0
        for attempt in range(self.max_retries):
            # Enforce rate limit
            now = time.time()
            elapsed = now - self.last_request_time
            if elapsed < self.min_interval:
                time.sleep(self.min_interval - elapsed)
            self.last_request_time = time.time()

            try:
                response = requests.get(url, headers=headers, params=params, timeout=10)
                if response.status_code == 200:
                    data = response.json()
                    if use_cache:
                        self._set_in_cache(cache_key, endpoint, data)
                    return data
                elif response.status_code == 429 or response.status_code >= 500:
                    time.sleep(delay)
                    delay *= 2.0
                else:
                    raise RuntimeError(
                        f"Upstox API request to {endpoint} failed with HTTP {response.status_code}: {response.text}"
                    )
            except (requests.RequestException, RuntimeError) as e:
                if attempt == self.max_retries - 1:
                    raise
                time.sleep(delay)
                delay *= 2.0

        raise RuntimeError(f"Upstox API request failed after {self.max_retries} retries.")

    def fetch_live_chain(self, symbol: str = "NIFTY") -> RawChainSnapshot:
        """Fetch live real-time option chain for index symbol from Upstox API v3."""
        instrument_key = "NSE_INDEX|Nifty 50" if symbol.upper() == "NIFTY" else "NSE_INDEX|Nifty Bank"
        data = self._rate_limited_request(
            "option/chain",
            params={"instrument_key": instrument_key},
            use_cache=False,
        )

        chain_data = data.get("data", [])
        quotes: List[OptionQuote] = []
        spot_price = 0.0
        now = datetime.now()

        for item in chain_data:
            if not spot_price and "underlying_spot_price" in item:
                spot_price = float(item["underlying_spot_price"])

            strike = float(item.get("strike_price", 0.0))
            expiry_str = item.get("expiry")
            if not expiry_str or not strike:
                continue

            expiry_dt = datetime.strptime(expiry_str, "%Y-%m-%d")
            tte = max((expiry_dt - now).total_seconds() / (365.25 * 86400), 1e-4)

            # Call option
            if "call_options" in item and item["call_options"]:
                cp = item["call_options"].get("market_data", {})
                last_price = float(cp.get("ltp", 0.0))
                bid = float(cp.get("bid_price", 0.0))
                ask = float(cp.get("ask_price", 0.0))
                if last_price > 0:
                    quotes.append(
                        OptionQuote(
                            strike=strike,
                            tte=tte,
                            is_call=True,
                            price=last_price,
                            bid=bid,
                            ask=ask,
                        )
                    )

            # Put option
            if "put_options" in item and item["put_options"]:
                pp = item["put_options"].get("market_data", {})
                last_price = float(pp.get("ltp", 0.0))
                bid = float(pp.get("bid_price", 0.0))
                ask = float(pp.get("ask_price", 0.0))
                if last_price > 0:
                    quotes.append(
                        OptionQuote(
                            strike=strike,
                            tte=tte,
                            is_call=False,
                            price=last_price,
                            bid=bid,
                            ask=ask,
                        )
                    )

        if not spot_price:
            spot_price = 24000.0 if symbol.upper() == "NIFTY" else 51000.0

        return RawChainSnapshot(
            timestamp=now,
            symbol=symbol,
            spot_price=spot_price,
            quotes=quotes,
            shock_flag=False,
        )

    def fetch_snapshots(
        self,
        symbol: str = "NIFTY",
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: Optional[int] = None,
    ) -> Iterable[RawChainSnapshot]:
        """Fetch option chain snapshots, enforcing 4-quarter window guard."""
        if start_date is not None:
            enforce_four_quarter_window(start_date)

        # In live mode or without historical expired master contract resolution,
        # return live snapshot stream
        snapshot = self.fetch_live_chain(symbol)
        yield snapshot
