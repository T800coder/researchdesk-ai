"""Yahoo Finance via yfinance: fetch raw files (native, needs network) and parse them (offline).

Yahoo data is for personal use; raw files stay under data/raw/ (git-ignored). Statements
carry their reporting currency, which is checked on every load: Phase 0 found Infosys
reported in USD.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

SOURCE = "yahoo"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch_to_files(tickers: list[str], out_dir: Path, period: str = "10y") -> dict[str, Any]:
    """Download prices (with corporate actions) and annual statements. Needs network."""
    import yfinance as yf

    out_dir.mkdir(parents=True, exist_ok=True)
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    manifest: dict[str, Any] = {"fetched_at": fetched_at, "period": period, "files": {},
                                "failed": {}}
    for t in tickers:
        tk = yf.Ticker(t)
        try:
            hist = tk.history(period=period, auto_adjust=False, actions=True)
        except Exception as e:  # noqa: BLE001 - recorded in the manifest, never hidden
            manifest["failed"][t] = f"{type(e).__name__}: {e}"
            continue
        if hist.empty:
            manifest["failed"][t] = "empty price history"
            continue
        safe = t.replace("^", "IDX_")
        p = out_dir / f"{safe}_prices.csv"
        hist.to_csv(p)
        info = tk.info or {}
        meta = {k: info.get(k) for k in ("currency", "financialCurrency", "sharesOutstanding",
                                          "marketCap", "longName")}
        stmts: dict[str, Any] = {"meta": meta}
        if not t.startswith("^"):
            for name, frame in (("income", tk.income_stmt), ("balance", tk.balance_sheet),
                                ("cashflow", tk.cashflow)):
                if frame is not None and not frame.empty:
                    stmts[name] = {str(c.date()): {str(k): (None if pd.isna(v) else float(v))
                                                   for k, v in frame[c].items()}
                                   for c in frame.columns}
        s = out_dir / f"{safe}_statements.json"
        s.write_text(json.dumps(stmts, indent=2), encoding="utf-8")
        manifest["files"][t] = {"prices": p.name, "prices_sha256": _sha(p), "rows": len(hist),
                                "statements": s.name, "statements_sha256": _sha(s),
                                "currency": meta.get("currency"),
                                "financial_currency": meta.get("financialCurrency")}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def load_prices(path: Path) -> pd.DataFrame:
    """Read a saved price file. Index: trading date (naive, exchange local)."""
    df = pd.read_csv(path, index_col=0)
    df.index = pd.to_datetime(df.index, utc=True).tz_convert("Asia/Kolkata").tz_localize(None)
    df.index = df.index.normalize()
    return df


def close_on_or_before(prices: pd.DataFrame, day: str) -> tuple[str, float] | None:
    """Unadjusted close on the last trading day on or before `day`."""
    sub = prices.loc[: pd.Timestamp(day), "Close"]
    if sub.empty:
        return None
    return str(sub.index[-1].date()), float(sub.iloc[-1])


def load_statements(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data
