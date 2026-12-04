"""Phase 0 feasibility probe.

Answers concrete questions about every external dependency, from the machine it runs on:
  * How much price history does Yahoo return for an NSE ticker?
  * How many years of annual statements does yfinance return?
  * How many dated headlines does Google News RSS return?
  * Does the public Screener page respond, and how many annual columns does it show?
  * Which LLM models are available (Groq with a key, local Ollama)?

Each check is independent: a failure is recorded with its error and never stops the others.
Nothing here feeds a valuation. The output is evidence for docs/feasibility.md.
"""

from __future__ import annotations

import calendar
import json
import platform
import sys
import traceback
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from researchdesk import __version__
from researchdesk.config import Settings, load_settings

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) researchdesk-probe"}
TIMEOUT = 20


def _run(name: str, fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    started = datetime.now(timezone.utc)
    try:
        result = {"ok": True, **fn()}
    except Exception as exc:  # noqa: BLE001 - every failure is recorded, never raised
        result = {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "trace": traceback.format_exc(limit=3),
        }
    result["check"] = name
    result["seconds"] = round((datetime.now(timezone.utc) - started).total_seconds(), 2)
    return result


def check_yahoo_prices(ticker: str = "INFY.NS") -> dict[str, Any]:
    import yfinance as yf

    hist = yf.Ticker(ticker).history(period="max", auto_adjust=False, actions=True)
    if hist.empty:
        raise RuntimeError("empty price history")
    splits = hist[hist["Stock Splits"] > 0]["Stock Splits"]
    return {
        "ticker": ticker,
        "rows": int(len(hist)),
        "first_date": str(hist.index[0].date()),
        "last_date": str(hist.index[-1].date()),
        "last_close": float(hist["Close"].iloc[-1]),
        "splits": {str(k.date()): float(v) for k, v in splits.items()},
        "columns": list(map(str, hist.columns)),
    }


def check_yahoo_statements(ticker: str = "INFY.NS") -> dict[str, Any]:
    import yfinance as yf

    t = yf.Ticker(ticker)
    out: dict[str, Any] = {"ticker": ticker}
    for label, frame in {
        "income_annual": t.income_stmt,
        "balance_annual": t.balance_sheet,
        "cashflow_annual": t.cashflow,
    }.items():
        if frame is None or frame.empty:
            out[label] = {"years": 0}
            continue
        out[label] = {
            "years": int(frame.shape[1]),
            "periods": [str(c.date()) for c in frame.columns],
            "line_items": int(frame.shape[0]),
            "sample_items": [str(i) for i in list(frame.index)[:12]],
        }
    info = t.info or {}
    out["info_fields"] = {
        k: info.get(k)
        for k in ("currency", "financialCurrency", "sharesOutstanding", "marketCap", "sector")
    }
    return out


def check_google_news(query: str = "Infosys") -> dict[str, Any]:
    import feedparser

    url = f"https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"
    resp = requests.get(url, headers=UA, timeout=TIMEOUT)
    resp.raise_for_status()
    feed = feedparser.parse(resp.content)
    dates = sorted(
        datetime.fromtimestamp(calendar.timegm(e.published_parsed), tz=timezone.utc)
        .date()
        .isoformat()
        for e in feed.entries
        if getattr(e, "published_parsed", None)
    )
    return {
        "query": query,
        "items": len(feed.entries),
        "oldest": dates[0] if dates else None,
        "newest": dates[-1] if dates else None,
        "sample_titles": [e.title for e in feed.entries[:5]],
    }


def check_screener(symbol: str = "INFY") -> dict[str, Any]:
    from lxml import html

    robots = requests.get("https://www.screener.in/robots.txt", headers=UA, timeout=TIMEOUT)
    page = requests.get(
        f"https://www.screener.in/company/{symbol}/consolidated/", headers=UA, timeout=TIMEOUT
    )
    tree = html.fromstring(page.content)
    header = tree.xpath('//section[@id="profit-loss"]//table//thead//th/text()')
    columns = [h.strip() for h in header if h.strip()]
    return {
        "status": page.status_code,
        "robots_txt": robots.text[:800],
        "profit_loss_columns": columns,
        "annual_columns": len([c for c in columns if c[:3].isalpha() and c[-4:].isdigit()]),
    }


def check_groq(settings: Settings) -> dict[str, Any]:
    if not settings.groq_api_key:
        return {"skipped": "GROQ_API_KEY not set"}
    resp = requests.get(
        "https://api.groq.com/openai/v1/models",
        headers={"Authorization": f"Bearer {settings.groq_api_key}"},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    return {"models": sorted(m["id"] for m in resp.json().get("data", []))}


def check_ollama(settings: Settings) -> dict[str, Any]:
    resp = requests.get(f"{settings.ollama_base_url}/api/tags", timeout=5)
    resp.raise_for_status()
    models = resp.json().get("models", [])
    return {
        "models": [
            {"name": m.get("name"), "size_gb": round(m.get("size", 0) / 1e9, 2)} for m in models
        ]
    }


def run_probe(out_dir: Path | None = None) -> dict[str, Any]:
    settings = load_settings()
    report: dict[str, Any] = {
        "probe_version": __version__,
        "run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": sys.version.split()[0],
        "platform": f"{platform.system()} {platform.release()} {platform.machine()}",
        "checks": [
            _run("yahoo_prices", check_yahoo_prices),
            _run("yahoo_statements", check_yahoo_statements),
            _run("yahoo_prices_bank", lambda: check_yahoo_prices("HDFCBANK.NS")),
            _run("yahoo_statements_bank", lambda: check_yahoo_statements("HDFCBANK.NS")),
            _run("google_news", check_google_news),
            _run("screener", check_screener),
            _run("groq", lambda: check_groq(settings)),
            _run("ollama", lambda: check_ollama(settings)),
        ],
    }
    target = out_dir or (settings.runs_dir / "phase0")
    target.mkdir(parents=True, exist_ok=True)
    path = target / "probe_python.json"
    path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    report["written_to"] = str(path)
    return report


if __name__ == "__main__":
    result = run_probe()
    for c in result["checks"]:
        status = "OK  " if c["ok"] else "FAIL"
        print(f"{status} {c['check']:<22} {c['seconds']:>6}s  {c.get('error', '')}")
    print(f"written to {result['written_to']}")
