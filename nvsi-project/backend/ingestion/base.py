"""Abstract Base Class for option data ingestion providers."""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Iterable, Optional

from iv_surface.builder import RawChainSnapshot


class DataProvider(ABC):
    """Abstract base provider for option chain data ingestion."""

    @abstractmethod
    def fetch_snapshots(
        self,
        symbol: str,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: Optional[int] = None,
    ) -> Iterable[RawChainSnapshot]:
        """Fetch or generate a sequence of option chain snapshots.

        Parameters
        ----------
        symbol : str
            Underlying symbol (e.g., 'NIFTY', 'BANKNIFTY').
        start_date : Optional[datetime]
            Starting timestamp.
        end_date : Optional[datetime]
            Ending timestamp.
        limit : Optional[int]
            Maximum number of snapshots to retrieve.

        Returns
        -------
        Iterable[RawChainSnapshot]
            Stream or list of option chain snapshots.
        """
        pass
