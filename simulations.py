"""Market simulations: Monte Carlo, historical stress, custom scenarios, VaR."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

import numpy as np
import pandas as pd
from scipy import stats


# Historical crisis windows (drawdown periods commonly used for stress testing).
HISTORICAL_CRISES: Dict[str, tuple[str, str]] = {
    "Dot-com Crash (2000-2002)": ("2000-03-01", "2002-10-09"),
    "Global Financial Crisis (2008)": ("2007-10-09", "2009-03-09"),
    "Eurozone Crisis (2011)": ("2011-04-29", "2011-10-03"),
    "China/Oil Selloff (2015-2016)": ("2015-08-01", "2016-02-11"),
    "Covid-19 Crash (2020)": ("2020-02-19", "2020-03-23"),
    "2022 Bear Market": ("2022-01-03", "2022-10-12"),
}


@dataclass
class PortfolioSnapshot:
    weights: pd.Series          # weights summing to 1, indexed by symbol
    market_value: float         # total portfolio value
    prices: pd.DataFrame        # historical prices used for analytics


def build_snapshot(positions_df: pd.DataFrame, prices: pd.DataFrame) -> PortfolioSnapshot:
    if positions_df.empty or prices.empty:
        return PortfolioSnapshot(pd.Series(dtype=float), 0.0, prices)

    last = prices.ffill().iloc[-1]
    values = {}
    for _, row in positions_df.iterrows():
        sym = row["symbol"]
        if sym in last.index and not np.isnan(last[sym]):
            values[sym] = float(row["quantity"]) * float(last[sym])
    if not values:
        return PortfolioSnapshot(pd.Series(dtype=float), 0.0, prices)

    total = sum(values.values())
    weights = pd.Series({k: v / total for k, v in values.items()})
    return PortfolioSnapshot(weights, total, prices[list(values.keys())])


def portfolio_returns(snapshot: PortfolioSnapshot) -> pd.Series:
    if snapshot.weights.empty:
        return pd.Series(dtype=float)
    rets = snapshot.prices[snapshot.weights.index].pct_change().dropna(how="all")
    return rets.fillna(0.0).dot(snapshot.weights)


# --- Monte Carlo ----------------------------------------------------------------

def monte_carlo(
    snapshot: PortfolioSnapshot,
    horizon_days: int = 252,
    n_paths: int = 1000,
    method: str = "multivariate_normal",
    seed: int | None = 42,
) -> np.ndarray:
    """Return matrix of simulated portfolio values, shape (horizon_days+1, n_paths)."""
    if snapshot.weights.empty:
        return np.zeros((horizon_days + 1, n_paths))

    rng = np.random.default_rng(seed)
    rets = snapshot.prices[snapshot.weights.index].pct_change().dropna()
    mu = rets.mean().values
    cov = rets.cov().values
    w = snapshot.weights.values
    v0 = snapshot.market_value

    if method == "bootstrap":
        idx = rng.integers(0, len(rets), size=(horizon_days, n_paths))
        sampled = rets.values[idx]                              # (T, paths, assets)
        port_rets = sampled @ w                                 # (T, paths)
    else:
        L = np.linalg.cholesky(cov + 1e-12 * np.eye(len(cov)))
        z = rng.standard_normal((horizon_days, n_paths, len(w)))
        daily = mu + z @ L.T                                    # (T, paths, assets)
        port_rets = daily @ w

    paths = np.empty((horizon_days + 1, n_paths))
    paths[0] = v0
    paths[1:] = v0 * np.cumprod(1 + port_rets, axis=0)
    return paths


# --- Historical stress tests ----------------------------------------------------

def historical_stress(snapshot: PortfolioSnapshot, start: str, end: str) -> dict:
    if snapshot.weights.empty:
        return {"return": 0.0, "pnl": 0.0, "path": pd.Series(dtype=float)}

    prices = snapshot.prices[snapshot.weights.index]
    window = prices.loc[(prices.index >= start) & (prices.index <= end)]
    if window.empty or len(window) < 2:
        return {"return": float("nan"), "pnl": float("nan"), "path": pd.Series(dtype=float)}

    rets = window.pct_change().fillna(0.0)
    port_rets = rets.dot(snapshot.weights)
    cum = (1 + port_rets).cumprod()
    total_ret = float(cum.iloc[-1] - 1)
    return {
        "return": total_ret,
        "pnl": total_ret * snapshot.market_value,
        "path": cum * snapshot.market_value,
        "max_drawdown": float((cum / cum.cummax() - 1).min()),
    }


# --- Custom scenarios -----------------------------------------------------------

def custom_scenario(snapshot: PortfolioSnapshot, shocks: Dict[str, float]) -> dict:
    """shocks: mapping symbol or asset_class -> percentage shock (e.g. -0.20 for -20%).
    Symbols not in shocks default to 0.
    """
    if snapshot.weights.empty:
        return {"return": 0.0, "pnl": 0.0, "contribution": pd.Series(dtype=float)}

    shock_vec = pd.Series({s: shocks.get(s, 0.0) for s in snapshot.weights.index})
    contribution = snapshot.weights * shock_vec
    total = float(contribution.sum())
    return {
        "return": total,
        "pnl": total * snapshot.market_value,
        "contribution": contribution.sort_values(),
    }


# --- VaR / CVaR -----------------------------------------------------------------

def value_at_risk(
    snapshot: PortfolioSnapshot,
    confidence: float = 0.95,
    horizon_days: int = 1,
) -> dict:
    if snapshot.weights.empty:
        return {k: 0.0 for k in ("var_hist", "cvar_hist", "var_param", "cvar_param")}

    port_rets = portfolio_returns(snapshot)
    if port_rets.empty:
        return {k: 0.0 for k in ("var_hist", "cvar_hist", "var_param", "cvar_param")}

    scaled = port_rets * np.sqrt(horizon_days)
    alpha = 1 - confidence

    var_hist = float(-np.quantile(scaled, alpha))
    cvar_hist = float(-scaled[scaled <= np.quantile(scaled, alpha)].mean())

    mu, sigma = scaled.mean(), scaled.std()
    z = stats.norm.ppf(alpha)
    var_param = float(-(mu + sigma * z))
    cvar_param = float(-(mu - sigma * stats.norm.pdf(z) / alpha))

    mv = snapshot.market_value
    return {
        "var_hist": var_hist,
        "cvar_hist": cvar_hist,
        "var_param": var_param,
        "cvar_param": cvar_param,
        "var_hist_$": var_hist * mv,
        "cvar_hist_$": cvar_hist * mv,
        "var_param_$": var_param * mv,
        "cvar_param_$": cvar_param * mv,
        "returns": scaled,
    }
