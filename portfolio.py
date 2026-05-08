"""Portfolio management: manual entry, CSV import, and IBKR stub."""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Optional

import pandas as pd

PORTFOLIO_FILE = Path(__file__).parent / "data" / "portfolio.json"


@dataclass
class Position:
    symbol: str
    quantity: float
    avg_cost: float
    asset_class: str = "Equity"
    currency: str = "USD"

    def to_dict(self) -> dict:
        return asdict(self)


def load_portfolio() -> List[Position]:
    if not PORTFOLIO_FILE.exists():
        return []
    try:
        raw = json.loads(PORTFOLIO_FILE.read_text())
        return [Position(**p) for p in raw]
    except (json.JSONDecodeError, TypeError):
        return []


def save_portfolio(positions: List[Position]) -> None:
    PORTFOLIO_FILE.parent.mkdir(parents=True, exist_ok=True)
    PORTFOLIO_FILE.write_text(json.dumps([p.to_dict() for p in positions], indent=2))


def positions_to_df(positions: List[Position]) -> pd.DataFrame:
    if not positions:
        return pd.DataFrame(columns=["symbol", "quantity", "avg_cost", "asset_class", "currency"])
    return pd.DataFrame([p.to_dict() for p in positions])


def df_to_positions(df: pd.DataFrame) -> List[Position]:
    out: List[Position] = []
    for _, row in df.iterrows():
        symbol = str(row.get("symbol", "")).strip().upper()
        if not symbol:
            continue
        try:
            qty = float(row.get("quantity", 0) or 0)
            cost = float(row.get("avg_cost", 0) or 0)
        except (TypeError, ValueError):
            continue
        if qty == 0:
            continue
        out.append(
            Position(
                symbol=symbol,
                quantity=qty,
                avg_cost=cost,
                asset_class=str(row.get("asset_class", "Equity") or "Equity"),
                currency=str(row.get("currency", "USD") or "USD"),
            )
        )
    return out


def import_csv(file) -> List[Position]:
    df = pd.read_csv(file)
    df.columns = [c.lower().strip() for c in df.columns]
    return df_to_positions(df)


def fetch_from_ibkr(host: str = "127.0.0.1", port: int = 4002, client_id: int = 1) -> List[Position]:
    """Fetch positions from IBKR via ib_insync. Requires IB Gateway / TWS running."""
    try:
        from ib_insync import IB
    except ImportError as e:
        raise RuntimeError("ib_insync not installed") from e

    ib = IB()
    try:
        ib.connect(host, port, clientId=client_id, timeout=10)
        ib_positions = ib.positions()
        out: List[Position] = []
        for p in ib_positions:
            contract = p.contract
            out.append(
                Position(
                    symbol=contract.symbol,
                    quantity=float(p.position),
                    avg_cost=float(p.avgCost),
                    asset_class=contract.secType or "Equity",
                    currency=contract.currency or "USD",
                )
            )
        return out
    finally:
        if ib.isConnected():
            ib.disconnect()
