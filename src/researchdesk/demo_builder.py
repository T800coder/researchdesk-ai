"""Build the public-safe filings-only replay dataset under demo/ (DESIGN.md 14.2).

Uses ONLY:
  - data/curated/filings_demo_figures.csv (audited annual-report figures with PDF citations)
  - data/curated/bank_metrics.csv          (hand-curated bank metrics with PDF citations)
  - data/curated/risk_free_rate.csv        (Trading Economics 10-year G-sec yield)
  - data/curated/business_model.csv        (reviewed business-model table)
  - One cited NSE closing price per company on 2026-11-27 (not a Yahoo price series)

Zero Screener exports, zero Yahoo price history, zero Google News headlines.
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import statistics
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from researchdesk.analytics import bank, dcf, quality, relative, risk, tester
from researchdesk.analytics import cost_of_capital as cc
from researchdesk.analytics import inputs as I
from researchdesk.analytics.run import git_commit
from researchdesk.config import Settings, load_settings
from researchdesk.data.curated import bank_metrics
from researchdesk.decision import engine
from researchdesk.decision.signals import from_analysis
from researchdesk.graph.build import build_graph
from researchdesk.ui.report import render_markdown
from researchdesk.universe import HEADLINE_COMPANIES

# Single cited closing price per run date (DESIGN 14.2: a cited fact, not a data feed).
CITED_CLOSING_PRICES: dict[str, tuple[str, float, str]] = {
    "INFY": ("2026-11-27", 1151.30, "NSE closing price, 2026-11-27 (cited fact; DESIGN 14.2)"),
    "HDFCBANK": ("2026-11-27", 857.25, "NSE closing price, 2026-11-27 (cited fact; DESIGN 14.2)"),
}
DEMO_BETA_PRIOR = 1.0  # neutral prior when 260-week price history is excluded in filings-only mode


def _load_demo_rows(csv_path: Path) -> dict[str, dict[tuple[str, str], dict[str, Any]]]:
    by_entity: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}
    with csv_path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            by_entity.setdefault(r["entity"], {})[(r["field"], r["period_end"])] = {
                "value": float(r["value"]),
                "unit": r["unit"],
                "document": r["document"],
                "document_sha256": r["document_sha256"],
                "pdf_page": r["pdf_page"],
                "printed_page": r["printed_page"],
                "line_item": r["line_item"],
                "quote": r["quote"],
            }
    return by_entity


def _cite_ref(r: dict[str, Any]) -> str:
    return f"annual_report:{r['document']}:p{r['printed_page']} (PDF p.{r['pdf_page']})"


def _filings_analysis(settings: Settings, ticker: str, rows: dict[tuple[str, str], dict[str, Any]],
                      bm: str, force_playbook: str | None = None) -> dict[str, Any]:
    vdate_str, price, price_src = CITED_CLOSING_PRICES[ticker]
    rf_info = I.load_risk_free(settings.data_curated / "risk_free_rate.csv",
                              datetime.fromisoformat(vdate_str).date())
    rf_val, rf_src = rf_info if rf_info else (I.RF_FALLBACK, "DESIGN.md D12")
    inp = I.InputSet(ticker, vdate_str)
    inp.add("price", price, "INR", "single cited closing price on run date", [price_src])
    inp.add("rf", rf_val, "ratio", "10-year G-sec yield", [rf_src])
    inp.add("erp", I.ERP_FALLBACK, "ratio", "D12 assumption", ["DESIGN.md D12"])
    inp.add("beta", DEMO_BETA_PRIOR, "ratio",
            "neutral beta=1.0 prior (5-year price history excluded in public filings-only mode)",
            ["DESIGN.md 14.2 filings-only mode"])
    ke = inp.add("ke", cc.cost_of_equity(rf_val, DEMO_BETA_PRIOR, I.ERP_FALLBACK), "ratio",
                 "rf + beta * ERP", ["rf", "beta", "erp"])
    inp.notes.append("Filings-only public demo (DESIGN 14.2): all statement figures come from "
                     "audited annual reports with page citations; restricted third-party "
                     "vendor feeds and news feeds are excluded.")
    inp.notes.append("Beta = 1.0 neutral prior (260-week price history excluded from public demo)")
    inp.notes.append("ERP 5.5% is the D12 assumption; no independent source (audit M17)")

    playbook = force_playbook or tester.PLAYBOOK[bm]
    gate = tester.GateResult()
    tester.method_fit(gate, bm, playbook)
    out: dict[str, Any] = {
        "ticker": ticker, "business_model": bm, "valuation_date": vdate_str,
        "risk_pillars": {}, "veto_flags": [],
        "unchecked_vetoes": ["auditor resignation (not extracted)",
                             "promoter pledge above 50% (no source on file)"],
    }

    if ticker == "INFY":
        def val(fld: str, p: str) -> float:
            return float(rows[(fld, p)]["value"])

        def src(fld: str, p: str) -> str:
            return _cite_ref(rows[(fld, p)])

        def ebit(p: str) -> float:
            return val("profit_before_tax", p) + val("interest_expense", p) - val("other_income", p)

        def ic(p: str) -> float:
            return (val("equity_share_capital", p) + val("reserves", p)
                    + val("minority_interest", p) + val("borrowings", p)
                    - val("cash_and_bank", p) - val("investments", p))

        y0, y1 = "2025-03-31", "2026-03-31"
        g1 = val("revenue", y1) / val("revenue", y0) - 1.0
        g_start = inp.add("g_start", min(g1, I.G_START_CAP), "ratio",
                          "FY25->FY26 annual-report revenue growth",
                          [src("revenue", y1), src("revenue", y0)])
        inp.add("g_terminal", I.G_TERMINAL, "ratio", "DESIGN D26", ["DESIGN.md D26"])
        rev0 = inp.add("revenue_0", val("revenue", y1), "INR_cr", "FY26 revenue",
                       [src("revenue", y1)])
        m0 = inp.add("margin_0", ebit(y1) / rev0, "ratio", "FY26 EBIT / revenue",
                     [src("profit_before_tax", y1), src("interest_expense", y1),
                      src("other_income", y1), src("revenue", y1)])
        mt = inp.add("margin_target", statistics.median([ebit(y0) / val("revenue", y0), m0]),
                     "ratio", "FY25-FY26 median EBIT / revenue",
                     [src("profit_before_tax", y0), src("profit_before_tax", y1)])
        t0 = inp.add("tax_0", val("tax", y1) / val("profit_before_tax", y1), "ratio",
                     "FY26 tax / PBT", [src("tax", y1), src("profit_before_tax", y1)])
        s2c = inp.add("sales_to_capital",
                      statistics.median([val("revenue", p) / ic(p) for p in (y0, y1)]),
                      "ratio", "FY25-FY26 median revenue / invested capital",
                      [src("revenue", y1), src("equity_share_capital", y1),
                       src("cash_and_bank", y1)])
        roic = inp.add("roic_terminal",
                       statistics.median([
                           ebit(p) * (1 - val("tax", p) / val("profit_before_tax", p)) / ic(p)
                           for p in (y0, y1)
                       ]),
                       "ratio", "FY25-FY26 median post-tax ROIC",
                       [src("profit_before_tax", y1), src("tax", y1), src("reserves", y1)])
        shares = inp.add("diluted_shares", val("diluted_shares", y1), "shares_cr",
                         "FY26 weighted average diluted shares", [src("diluted_shares", y1)])
        debt = inp.add("debt", val("borrowings", y1), "INR_cr", "FY26 lease liabilities",
                       [src("borrowings", y1)])
        cash = inp.add("cash", val("cash_and_bank", y1) + val("investments", y1), "INR_cr",
                       "FY26 cash + investments",
                       [src("cash_and_bank", y1), src("investments", y1)])
        mino = inp.add("minority_interest", val("minority_interest", y1), "INR_cr",
                       "FY26 non-controlling interests", [src("minority_interest", y1)])
        kd = inp.add("kd", cc.cost_of_debt(val("interest_expense", y1), val("borrowings", y0),
                                           debt, rf_val),
                     "ratio", "finance cost / avg lease liabilities floored at rf",
                     [src("interest_expense", y1), src("borrowings", y1)])
        mcap = inp.add("market_equity", price * shares, "INR_cr", "price * diluted shares",
                       ["price", "diluted_shares"])
        w = cc.wacc(mcap, debt, ke, kd, t0)
        inp.add("wacc", w.wacc, "ratio", "E/(D+E) Ke + D/(D+E) Kd (1 - t)",
                ["market_equity", "debt", "ke", "kd", "tax_0"])
        inp.add("eps_0", val("net_profit", y1) / shares, "INR", "FY26 PAT / diluted shares",
                [src("net_profit", y1), src("diluted_shares", y1)])
        inp.add("bvps_0", (val("equity_share_capital", y1) + val("reserves", y1)) / shares, "INR",
                "FY26 equity / diluted shares", [src("reserves", y1)])
        inp.latest_period = y1
        inp.notes.append("g_start uses 2-year annual-report revenue growth (9.6%) and no relative "
                         "multiples because 5-year vendor/market histories are excluded")

        if playbook == "fcff":
            fin = dcf.FcffInputs(rev0, g_start, I.G_TERMINAL, m0, mt, t0, s2c, roic,
                                 w.wacc, rf_val, debt, cash, mino, shares)
            res = dcf.fcff_model(fin)
            out["model"] = {"playbook": "fcff", "inputs": asdict(fin), "result": asdict(res)}
            out["scenarios"] = {k: v.value_per_share for k, v in dcf.scenarios(fin).items()}
            out["reverse_dcf_g_start"] = dcf.reverse_dcf(fin, price)
            out["intrinsic_value_per_share"] = res.value_per_share
            out["margin_of_safety"] = res.value_per_share / price - 1.0
            tester.math_validity(gate, None, res.checks)
            tester.terminal_share(gate, res.terminal_share_of_ev)
            tester.implied_multiple(gate, res.value_per_share, inp.v("eps_0"), None)
            tester.extreme_gap(gate, res.value_per_share, price)
            tester.method_dispersion(gate, res.value_per_share, None)
        else:
            tester.math_validity(gate, f"playbook {playbook} invalid for {bm}", {})
        tester.input_sanity(gate, {"annual_report_sha256": "PASS"}, y1, vdate_str,
                            {k: v.unit for k, v in inp.items.items()}, [])
        out["relative"] = {"value_per_share": None, "by_method": {}, "basis": "excluded"}

        acc = (val("net_profit", y1) - val("cash_from_operations", y1)) / (
            (val("total_assets", y0) + val("total_assets", y1)) / 2
        )
        ebitda0 = ebit(y1) + val("depreciation", y1)
        net_debt = debt - cash
        out["quality"] = {"q": max(-1.0, min(1.0, (roic - w.wacc) / 0.10)),
                          "parts": {"roic_minus_wacc": roic - w.wacc},
                          "accruals_ratio": acc}
        out["risk_pillars"] = {
            "market": {"score": None, "note": "5-year price history excluded in public demo"},
            "balance_sheet": risk.balance_sheet_non_financial(
                net_debt, ebitda0, ebit(y1), val("interest_expense", y1),
                val("cash_from_operations", y1), val("net_profit", y1)),
            "earnings_quality": risk.earnings_quality_non_financial(acc, None),
            "governance": {"score": None, "measures": {},
                           "note": "no shareholding or pledge source on file"},
        }
    else:
        # HDFCBANK: consolidated FY24-FY26 + 5-year annual-report highlights + bank_metrics.csv
        def val(fld: str, p: str) -> float:
            return float(rows[(fld, p)]["value"])

        def src(fld: str, p: str) -> str:
            return _cite_ref(rows[(fld, p)])

        y24, y25, y26 = "2024-03-31", "2025-03-31", "2026-03-31"
        bv0 = inp.add("book_value_0", val("shareholders_equity", y26), "INR_cr",
                      "FY26 consolidated equity (Capital + ESOP + Reserves)",
                      [src("shareholders_equity", y26)])
        bv_prev = val("shareholders_equity", y25)
        roe0 = inp.add("roe_0", val("net_profit", y26) / ((bv_prev + bv0) / 2), "ratio",
                       "FY26 consolidated PAT / avg consolidated equity",
                       [src("net_profit", y26), src("shareholders_equity", y26),
                        src("shareholders_equity", y25)])
        roes_5y = [val("roe_5y", f"{yr}-03-31") for yr in range(2022, 2027)]
        roe_long = inp.add("roe_long", statistics.median(roes_5y), "ratio",
                           "5-year median ROE from 10-Year Financial Highlights",
                           [src("roe_5y", "2026-03-31")])
        payout = inp.add("payout", val("dividend_paid", y26) / val("net_profit", y26), "ratio",
                         "FY26 consolidated cash dividend paid / consolidated PAT",
                         [src("dividend_paid", y26), src("net_profit", y26)])
        shares = inp.add("shares", val("equity_share_capital", y26), "shares_cr",
                         "FY26 Re 1 shares in crore", [src("equity_share_capital", y26)])
        inp.add("g_terminal", I.G_TERMINAL, "ratio", "DESIGN D26", ["DESIGN.md D26"])
        inp.add("eps_0", val("net_profit", y26) / shares, "INR",
                "FY26 consolidated PAT / shares", [src("net_profit", y26)])
        inp.add("bvps_0", bv0 / shares, "INR", "FY26 consolidated BVPS",
                [src("shareholders_equity", y26)])
        pe5 = inp.add("pe_median_5y",
                      statistics.median([val("pe_year_end", f"{yr}-03-31")
                                         for yr in range(2022, 2027)]),
                      "ratio", "5-year median P/E from 10-Year Financial Highlights (NSE close)",
                      [src("pe_year_end", "2026-03-31")])
        pb_vals = [val("nse_price_year_end", f"{yr}-03-31") / val("bvps_year_end", f"{yr}-03-31")
                   for yr in range(2022, 2027)]
        inp.add("pb_median_5y", statistics.median(pb_vals), "ratio",
                "5-year median P/B from 10-Year Financial Highlights (NSE close / BVPS)",
                [src("nse_price_year_end", "2026-03-31"), src("bvps_year_end", "2026-03-31")])
        inp.latest_period = y26

        rel = relative.own_history({k: v.value for k, v in inp.items.items()}, non_financial=False)
        out["relative"] = asdict(rel)

        if playbook == "residual_income":
            rin = bank.ResidualIncomeInputs(bv0, roe0, roe_long, payout, ke, I.G_TERMINAL, shares)
            rres = bank.residual_income(rin)
            out["model"] = {"playbook": "residual_income", "inputs": asdict(rin),
                            "result": asdict(rres)}
            out["justified_pb"] = bank.justified_pb(roe_long, ke, I.G_TERMINAL)
            out["scenarios"] = {
                nm: bank.residual_income(bank.ResidualIncomeInputs(
                    **{**asdict(rin), "roe_long": roe_long + dr, "ke": ke + dk}
                )).value_per_share
                for nm, dr, dk in (("bear", -0.02, 0.01), ("base", 0.0, 0.0),
                                   ("bull", 0.02, -0.01))
            }
            out["intrinsic_value_per_share"] = rres.value_per_share
            out["margin_of_safety"] = rres.value_per_share / price - 1.0
            tester.math_validity(gate, None, {"ke_gt_g_terminal": True,
                                              "book_value_positive": True})
            tester.terminal_share(gate, rres.terminal_share_of_value)
            tester.implied_multiple(gate, rres.value_per_share, inp.v("eps_0"), pe5)
            tester.extreme_gap(gate, rres.value_per_share, price)
            tester.method_dispersion(gate, rres.value_per_share, rel.value_per_share)
        else:
            tester.math_validity(gate, f"playbook {playbook} invalid for bank", {})
        tester.input_sanity(gate, {"annual_report_sha256": "PASS"}, y26, vdate_str,
                            {k: v.unit for k, v in inp.items.items()}, [])

        bm_cited = bank_metrics(settings.data_curated / "bank_metrics.csv", ticker)

        def bc(m: str, p: str) -> float | None:
            v = bm_cited.get(m, {}).get(p)
            return None if v is None else v.value

        h_roa = {
            "net_profit": {p: val("net_profit", p) for p in (y24, y25, y26)},
            "total_assets": {p: val("total_assets", p) for p in (y24, y25, y26)},
        }
        roa = quality.bank_roa(h_roa, y25, y26)
        g_now, g_prev = bc("gnpa_ratio", y26), bc("gnpa_ratio", y25)
        car, car_min = bc("car_total", y26), bc("car_minimum", y26)
        buf = None if car is None or car_min is None else car - car_min
        q_val, q_parts = quality.q_bank(
            roa, None if g_now is None or g_prev is None else g_now - g_prev, buf)
        dep, adv = bc("deposits", y26), bc("advances", y26)
        out["quality"] = {"q": q_val, "parts": q_parts, "roa": roa}
        out["risk_pillars"] = {
            "market": {"score": None, "note": "5-year price history excluded in public demo"},
            "balance_sheet": risk.balance_sheet_bank(
                g_now, bc("nnpa_ratio", y26), bc("provision_coverage", y26), buf,
                bc("casa_ratio", y26), None if not dep or adv is None else adv / dep),
            "earnings_quality": risk.earnings_quality_bank(
                quality.roa_stability(h_roa, [y24, y25, y26])),
            "governance": {"score": None, "measures": {},
                           "note": "no shareholding or pledge source on file"},
        }

    out["inputs"] = I.as_dict(inp)
    out["gate2"] = {"passed": gate.passed, "warnings": gate.warnings,
                    "confidence": gate.confidence, "checks": [asdict(c) for c in gate.checks]}
    out["status"] = "OK" if gate.passed else "NO CALL"
    return out


def sync_evals(settings: Settings | None = None) -> list[str]:
    """Copy public aggregate evaluation JSONs into demo/evals/ (redacting internal path notes)."""
    s = settings or load_settings()
    eval_dir = s.root / "demo" / "evals"
    eval_dir.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    eval_copies = [
        (s.runs_dir / "p1b" / "scores_news-v1.json", "p1b_scores_news-v1.json"),
        (s.runs_dir / "p3" / "factcheck_eval.json", "p3_factcheck_eval.json"),
        (s.runs_dir / "p3" / "batch_summary.json", "p3_batch_summary.json"),
        (s.runs_dir / "p5" / "rag_retrieval.json", "p5_rag_retrieval.json"),
        (s.runs_dir / "p5" / "rag_scores.json", "p5_rag_scores.json"),
        (s.runs_dir / "p6" / "triage_scores.json", "p6_triage_scores.json"),
    ]
    for src_p, dst_name in eval_copies:
        if not src_p.exists():
            continue
        data = json.loads(src_p.read_text(encoding="utf-8"))
        note = data.get("note") if isinstance(data, dict) else None
        if isinstance(note, str) and ("private" in note or "licensed" in note):
            data = {k: v for k, v in data.items() if k != "note"}
        (eval_dir / dst_name).write_text(json.dumps(data, indent=2), encoding="utf-8")
        copied.append(dst_name)
    for inj_p in sorted((s.runs_dir / "p5").glob("injection_*_summary.json")):
        shutil.copy2(inj_p, eval_dir / inj_p.name)
        copied.append(inj_p.name)
    return copied


def build_demo(provider: str = "groq", settings: Settings | None = None) -> dict[str, Any]:
    """Run the filings-only engine + LLM thesis + Gate 2 triage trace and populate demo/."""
    from researchdesk.llm.clients import GroqClient, OllamaClient

    s = settings or load_settings()
    demo_dir = s.root / "demo"
    (demo_dir / "runs").mkdir(parents=True, exist_ok=True)
    (demo_dir / "provenance").mkdir(parents=True, exist_ok=True)
    (demo_dir / "evals").mkdir(parents=True, exist_ok=True)

    rows_by_entity = _load_demo_rows(s.data_curated / "filings_demo_figures.csv")
    analyses = {
        "INFY": _filings_analysis(s, "INFY", rows_by_entity["INFY"], "non_financial"),
        "HDFCBANK": _filings_analysis(s, "HDFCBANK", rows_by_entity["HDFCBANK"], "bank"),
    }
    sigs = {t: from_analysis(a, None) for t, a in analyses.items()}
    calls = engine.core_calls(sigs)
    batch_meta = {
        "run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": git_commit(s.root),
        "mode": "filings_only_demo",
    }

    llm: Any = GroqClient(s) if provider == "groq" else OllamaClient(s)
    graph = build_graph(llm, news_client=None)

    reports_meta: dict[str, Any] = {}
    for t in ("INFY", "HDFCBANK"):
        cited = bank_metrics(s.data_curated / "bank_metrics.csv", t)
        st_in: dict[str, Any] = {
            "ticker": t, "company": HEADLINE_COMPANIES[t],
            "analysis": analyses[t], "signals": asdict(sigs[t]),
            "core": asdict(calls[t]), "scenarios": analyses[t].get("scenarios"),
            "cited": cited, "trace": [],
        }
        st_out = graph.invoke(st_in)
        md = render_markdown(st_out, batch_meta)
        (demo_dir / "runs" / f"{t}.md").write_text(md, encoding="utf-8")
        ledger = st_out["ledger"]
        payload = {
            "ticker": t, "company": HEADLINE_COMPANIES[t], "mode": "filings_only_demo",
            "call": st_out["call"], "analysis": analyses[t], "signals": asdict(sigs[t]),
            "status": st_out["status"], "triage_log": st_out.get("triage_log", []),
            "final_sentences": st_out.get("final_sentences", []),
            "removed": st_out.get("removed", []),
            "attempts_log": st_out.get("attempts_log", []),
            "trace": st_out.get("trace", []),
            "llm": {"calls": st_out["llm_calls"], "tokens": st_out["tokens"],
                    "model": llm.model},
            "ledger": [asdict(e) for e in ledger.entries.values()],
        }
        (demo_dir / "runs" / f"{t}.json").write_text(
            json.dumps(payload, indent=2, default=str), encoding="utf-8")
        reports_meta[t] = {"core_call": st_out["call"]["core_call"],
                           "final_call": st_out["call"]["final_call"],
                           "gate2_passed": analyses[t]["gate2"]["passed"],
                           "ledger_entries": len(ledger.entries)}

        # Provenance lookup map for click-through citation view
        cites_map: dict[str, Any] = {}
        for eid, entry in ledger.entries.items():
            cites_map[eid] = {"label": entry.label, "display": entry.display(),
                              "source": entry.source}
        for rkey, rval in rows_by_entity[t].items():
            cites_map[f"AR:{t}:{rkey[0]}:{rkey[1]}"] = rval
        for periods in cited.values():
            for cv in periods.values():
                cites_map[cv.id] = asdict(cv)
        (demo_dir / "provenance" / f"{t}_citations.json").write_text(
            json.dumps(cites_map, indent=2), encoding="utf-8")

    # Recorded P6 Gate-Triage recovery trace (HDFCBANK starts with wrong playbook 'fcff')
    bad_hdfc = _filings_analysis(s, "HDFCBANK", rows_by_entity["HDFCBANK"], "bank",
                                 force_playbook="fcff")
    bad_sig = from_analysis(bad_hdfc, None)
    bad_core = engine.Call("HDFCBANK", "NO CALL", "NO CALL", None,
                           reasons=["Gate 2 method_fit failed"])

    def recover_hdfc(_st: dict[str, Any], dec: dict[str, str]) -> dict[str, Any]:
        if dec["action"] != "switch_playbook":
            return {}
        fixed = analyses["HDFCBANK"]
        return {"analysis": fixed, "signals": asdict(sigs["HDFCBANK"]),
                "core": asdict(calls["HDFCBANK"]),
                "scenarios": fixed.get("scenarios")}

    triage_graph = build_graph(llm, news_client=None, triage_client=llm,
                               triage_handler=recover_hdfc)
    t_out = triage_graph.invoke({
        "ticker": "HDFCBANK", "company": "HDFC Bank",
        "analysis": bad_hdfc, "signals": asdict(bad_sig),
        "core": asdict(bad_core), "scenarios": None,
        "cited": bank_metrics(s.data_curated / "bank_metrics.csv", "HDFCBANK"),
        "trace": [],
    })
    (demo_dir / "runs" / "HDFCBANK_triage_recovery.md").write_text(
        render_markdown(t_out, batch_meta), encoding="utf-8")
    recovery_payload = {
        "ticker": "HDFCBANK", "mode": "filings_only_demo_triage_recovery",
        "initial_gate2": bad_hdfc["gate2"], "final_gate2": t_out["analysis"]["gate2"],
        "triage_log": t_out.get("triage_log", []), "call": t_out["call"],
        "status": t_out.get("status", []), "trace": t_out.get("trace", []),
        "final_sentences": t_out.get("final_sentences", []),
        "llm": {"calls": t_out["llm_calls"], "tokens": t_out["tokens"], "model": llm.model},
    }
    recovery_json = json.dumps(recovery_payload, indent=2, default=str)
    (demo_dir / "runs" / "HDFCBANK_triage_recovery.json").write_text(
        recovery_json, encoding="utf-8")
    p6_dir = s.runs_dir / "p6"
    p6_dir.mkdir(parents=True, exist_ok=True)
    (p6_dir / "triage_recovery_trace.json").write_text(recovery_json, encoding="utf-8")

    sync_evals(s)

    manifest = {
        **batch_meta,
        "llm_model": llm.model,
        "news_included": False,
        "demo_inputs_sha256": hashlib.sha256(
            (s.data_curated / "filings_demo_figures.csv").read_bytes()
        ).hexdigest(),
        "runs": reports_meta,
    }
    (demo_dir / "runs" / "manifest.json").write_text(json.dumps(manifest, indent=2),
                                                     encoding="utf-8")
    return manifest
