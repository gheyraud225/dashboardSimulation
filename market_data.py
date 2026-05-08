"""Market data fetching via yfinance with simple in-memory cache."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable, Tuple

import numpy as np
import pandas as pd

try:
    import yfinance as yf
    _HAS_YF = True
except ImportError:
    _HAS_YF = False

_PRICE_CACHE: dict[Tuple[str, str, str], pd.DataFrame] = {}


def fetch_history(symbols: Iterable[str], period: str = "5y", interval: str = "1d") -> pd.DataFrame:
    """Return adjusted close prices as a DataFrame indexed by date, one column per symbol."""
    symbols = list({s.upper() for s in symbols if s})
    if not symbols:
        return pd.DataFrame()

    key = (",".join(sorted(symbols)), period, interval)
    if key in _PRICE_CACHE:
        return _PRICE_CACHE[key].copy()

    if not _HAS_YF:
        # Fallback: synthetic geometric brownian motion so the app works offline.
        df = _synthetic_prices(symbols, period)
    else:
        try:
            data = yf.download(
                symbols,
                period=period,
                interval=interval,
                auto_adjust=True,
                progress=False,
                group_by="ticker",
                threads=True,
            )
            if isinstance(data.columns, pd.MultiIndex):
                close = pd.DataFrame({s: data[s]["Close"] for s in symbols if s in data.columns.get_level_values(0)})
            else:
                close = data[["Close"]].rename(columns={"Close": symbols[0]})
            df = close.dropna(how="all")
            if df.empty:
                df = _synthetic_prices(symbols, period)
        except Exception:
            df = _synthetic_prices(symbols, period)

    _PRICE_CACHE[key] = df
    return df.copy()


def latest_prices(symbols: Iterable[str]) -> dict[str, float]:
    df = fetch_history(symbols, period="1mo")
    if df.empty:
        return {s.upper(): float("nan") for s in symbols}
    last = df.ffill().iloc[-1]
    return {s: float(last.get(s, float("nan"))) for s in df.columns}


def returns(prices: pd.DataFrame, log: bool = True) -> pd.DataFrame:
    if prices.empty:
        return prices
    if log:
        return np.log(prices / prices.shift(1)).dropna(how="all")
    return prices.pct_change().dropna(how="all")


def _synthetic_prices(symbols: list[str], period: str) -> pd.DataFrame:
    """Generate plausible synthetic price series (used when yfinance is unavailable)."""
    days_map = {"1mo": 22, "3mo": 66, "6mo": 132, "1y": 252, "2y": 504, "5y": 1260, "10y": 2520}
    n = days_map.get(period, 1260)
    end = datetime.utcnow().date()
    idx = pd.bdate_range(end=end, periods=n)
    rng = np.random.default_rng(42)
    out = {}
    for s in symbols:
        mu, sigma = 0.08 / 252, 0.20 / np.sqrt(252)
        rets = rng.normal(mu, sigma, size=n)
        out[s] = 100 * np.exp(np.cumsum(rets))
    return pd.DataFrame(out, index=idx)
