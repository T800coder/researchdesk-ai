"""One recorded valuation run for one company (P2).

Reads the store, prices and curated files, builds inputs, runs the playbook for the
company's business model, applies Gate 2 and writes:

    runs/p2/private/value_<TICKER>_<stamp>.json   full numbers (derived from licensed data,
                                                  so git-ignored)
    runs/p2/gate2_<TICKER>.json                   public: check statuses only, no numbers

Every run records a manifest: git commit, hashes of the files read, and the time.
"""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from researchdesk.analytics import bank, dcf, momentum, quality, relative, risk, tester
from researchdesk.analytics import inputs as I
from researchdesk.config import Settings
from researchdesk.data.checks import run_identity_checks
from researchdesk.data.curated import bank_metrics
from researchdesk.data.store import Store

SENS_WACC_STEPS = (-0.02, -0.01, 0.0, 0.01, 0.02)
SENS_G = (0.04, 0.045, 0.05, 0.055, 0.06, 0.065)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_commit(root: Path) -> str:
    out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
                         text=True)
    dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root,
                           capture_output=True, text=True).stdout.strip()
    return out.stdout.strip() + ("-dirty" if dirty else "")


def business_model(path: Path, ticker: str) -> str | None:
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            if row["ticker"] == ticker:
                return row["business_model"]
    return None


def latest_yahoo_dir(raw: Path) -> Path:
    dirs = sorted(p for p in (raw / "yahoo").iterdir() if p.is_dir())
    if not dirs:
        raise FileNotFoundError("no yahoo snapshot under data/raw/yahoo")
    return dirs[-1]


def value_company(settings: Settings, ticker: str, valuation_date: date | None = None
                  ) -> dict[str, Any]:
    root = settings.root
    store = Store(settings.db_path)
    ydir = latest_yahoo_dir(settings.data_raw)
    stock_csv, index_csv = ydir / f"{ticker}.NS_prices.csv", ydir / "IDX_NSEI_prices.csv"
    fetched_at = json.loads((ydir / "manifest.json").read_text())["fetched_at"]
    stock = I.complete_sessions(I.load_closes(stock_csv), fetched_at)
    index = I.complete_sessions(I.load_closes(index_csv), fetched_at)
    vdate = valuation_date or stock[-1][0]
    rf_path = settings.data_curated / "risk_free_rate.csv"
    bm_path = settings.data_curated / "business_model.csv"
    ctx = I.MarketContext(vdate, stock, index, f"yahoo:{ticker}.NS Close", rf_path)
    bm = business_model(bm_path, ticker)
    gate = tester.GateResult()
    out: dict[str, Any] = {"ticker": ticker, "business_model": bm,
                           "valuation_date": vdate.isoformat()}
    playbook = tester.PLAYBOOK.get(bm or "", "none")
    tester.method_fit(gate, bm, playbook)

    intrinsic: float | None = None
    model_error: str | None = None
    constraint_checks: dict[str, bool] = {}
    inp: I.InputSet
    if playbook == "fcff":
        fin, inp = I.fcff_inputs(store, ticker, ctx)
        if fin is not None:
            try:
                res = dcf.fcff_model(fin)
                constraint_checks = res.checks
                intrinsic = res.value_per_share
                out["model"] = {"playbook": "fcff", "inputs": asdict(fin),
                                "result": asdict(res)}
                out["scenarios"] = {k: v.value_per_share
                                    for k, v in dcf.scenarios(fin).items()}
                waccs = [fin.wacc + s for s in SENS_WACC_STEPS]
                out["sensitivity"] = {"wacc": waccs, "g_terminal": list(SENS_G),
                                      "value_per_share": dcf.sensitivity(fin, waccs, SENS_G)}
                try:
                    out["reverse_dcf_g_start"] = dcf.reverse_dcf(fin, inp.v("price"))
                except dcf.ConstraintError as e:
                    out["reverse_dcf_g_start"] = f"not solvable: {e}"
                tester.terminal_share(gate, res.terminal_share_of_ev)
            except dcf.ConstraintError as e:
                model_error = str(e)
    elif playbook == "residual_income":
        rin, inp = I.bank_inputs(store, ticker, ctx)
        if rin is not None:
            try:
                rres = bank.residual_income(rin)
                intrinsic = rres.value_per_share
                constraint_checks = {"ke_gt_g_terminal": True, "book_value_positive": True}
                out["model"] = {"playbook": "residual_income", "inputs": asdict(rin),
                                "result": asdict(rres)}
                out["justified_pb"] = bank.justified_pb(rin.roe_long, rin.ke, rin.g_terminal)
                out["scenarios"] = {
                    name: bank.residual_income(bank.ResidualIncomeInputs(
                        **{**asdict(rin), "roe_long": rin.roe_long + d_roe,
                           "ke": rin.ke + d_ke})).value_per_share
                    for name, d_roe, d_ke in (("bear", -0.02, 0.01), ("base", 0.0, 0.0),
                                              ("bull", 0.02, -0.01))}
                tester.terminal_share(gate, rres.terminal_share_of_value)
            except dcf.ConstraintError as e:
                model_error = str(e)
    else:
        inp = I.InputSet(ticker, vdate.isoformat())
    if intrinsic is None and model_error is None:
        model_error = "model not run: " + ("; ".join(inp.missing) or "no playbook")
    tester.math_validity(gate, model_error, constraint_checks)

    latest = inp.latest_period
    idc = [c for c in run_identity_checks(store, ticker, I.SOURCE) if c.period == latest]
    statuses = {f"{c.check}:{c.period}": c.status for c in idc}
    required_missing = [m for m in inp.missing if not m.startswith("minority_interest")]
    tester.input_sanity(gate, statuses, latest or vdate.isoformat(), vdate.isoformat(),
                        {k: v.unit for k, v in inp.items.items()}, required_missing)

    items = {k: v.value for k, v in inp.items.items()}
    rel = relative.own_history(items, playbook == "fcff")
    peers_path = settings.data_curated / "peers.csv"
    peers = I.peer_group(peers_path, ticker)
    if peers and latest:
        mults, peer_notes = I.peer_multiples(store, peers, latest, playbook == "fcff")
        have = [t for t, m in mults.items() if m]
        if have:
            med = I.peer_medians(mults)
            rel = relative.with_peers(rel, items, med, playbook == "fcff", have)
            out["peers"] = {"period": latest, "multiples": mults, "medians": med,
                            "notes": peer_notes}
    out["relative"] = asdict(rel)
    if intrinsic is not None:
        tester.implied_multiple(gate, intrinsic, items.get("eps_0", 0.0),
                                items.get("pe_median_5y"))
        if tester.extreme_gap(gate, intrinsic, items["price"]):
            shares = {p: v for p, v in I.series(store, ticker, "adjusted_shares").items()
                      if p <= vdate.isoformat()}
            bonus = {p for p, v in I.series(store, ticker, "new_bonus_shares").items() if v}
            price_date = inp.items["price"].sources[0].rsplit(":", 1)[-1]
            tester.input_audit(gate, shares, bonus, price_date, vdate.isoformat(),
                               {k: v.unit for k, v in inp.items.items()})
        tester.method_dispersion(gate, intrinsic, rel.value_per_share)
        out["intrinsic_value_per_share"] = intrinsic
        out["margin_of_safety"] = intrinsic / items["price"] - 1.0
    if inp.missing:
        gate.confidence = "low" if gate.confidence == "low" else "medium"
    try:
        out["market_risk"] = asdict(risk.market_risk(stock, vdate, items.get("beta")))
    except Exception as e:  # noqa: BLE001 - recorded, never hidden
        out["market_risk"] = f"not computed: {e}"
    mr = out["market_risk"] if isinstance(out["market_risk"], dict) else None
    out.update(quality_and_risk(settings, store, ticker, playbook, inp, mr))
    try:
        out["momentum_raw"] = momentum.raw_momentum(stock, vdate)
    except Exception as e:  # noqa: BLE001 - recorded, never hidden
        out["momentum_raw"] = None
        inp.notes.append(f"momentum not computed: {e}")
    out["inputs"] = I.as_dict(inp)
    out["gate2"] = {"passed": gate.passed, "warnings": gate.warnings,
                    "confidence": gate.confidence, "checks": [asdict(c) for c in gate.checks]}
    out["status"] = ("DEGRADED" if inp.missing else "OK") if gate.passed else "NO CALL"
    out["manifest"] = {
        "run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": git_commit(root),
        "files": {str(p.relative_to(root)): sha256(p)
                  for p in (settings.db_path, stock_csv, index_csv, rf_path, bm_path, peers_path)
                  if p.exists()},
    }
    store.close()
    return out


def quality_and_risk(settings: Settings, store: Store, ticker: str, playbook: str,
                     inp: I.InputSet, mr: dict[str, Any] | None) -> dict[str, Any]:
    """Q signal parts, risk pillars 1 to 3, and veto flags (DESIGN 7.4, 8.1)."""
    years = I.fiscal_years(store, ticker, inp.valuation_date)
    out: dict[str, Any] = {}
    if len(years) < 3:
        return {"quality": None, "risk_pillars": {}, "veto_flags": [],
                "unchecked_vetoes": ["insufficient history"]}
    h = I.history(store, ticker, years)
    for extra in ("total_assets", "cash_from_operations"):
        h[extra] = {p: v for p, v in I.series(store, ticker, extra).items() if p in years}
    prev2, prev, cur = years[-3], years[-2], years[-1]
    items = {k: v.value for k, v in inp.items.items()}
    pillars: dict[str, dict[str, Any]] = {}
    vetoes: list[str] = []
    unchecked = ["auditor resignation (no source on file)", "promoter pledge above 50% "
                 "(no source on file)"]
    equity = h["equity_share_capital"].get(cur, 0.0) + h["reserves"].get(cur, 0.0)
    if equity <= 0:
        vetoes.append("negative equity")
    if mr is not None:
        pillars["market"] = risk.market_pillar(risk.MarketRisk(**mr))
    if playbook == "fcff":
        f = quality.piotroski(h, prev2, prev, cur)
        acc = quality.accruals_ratio(h, prev, cur)
        q, parts = quality.q_non_financial(f, items.get("roic_terminal"), items.get("wacc"))
        out["quality"] = {"q": q, "parts": parts, "f_score_tests": f.tests,
                          "f_score_scaled": f.scaled, "accruals_ratio": acc}
        ebit = (h["profit_before_tax"][cur] + h["interest_expense"][cur]
                - h["other_income"][cur])
        net_debt = (h["borrowings"][cur] - h["cash_and_bank"][cur]
                    - h["investments"][cur])
        pillars["balance_sheet"] = risk.balance_sheet_non_financial(
            net_debt, items.get("ebitda_0"), ebit, h["interest_expense"][cur],
            h["cash_from_operations"].get(cur), h["net_profit"].get(cur))
        pillars["earnings_quality"] = risk.earnings_quality_non_financial(acc, f.scaled)
    elif playbook == "residual_income":
        bm = bank_metrics(settings.data_curated / "bank_metrics.csv", ticker)

        def cited(metric: str, period: str) -> float | None:
            v = bm.get(metric, {}).get(period)
            return None if v is None else v.value

        roa = quality.bank_roa(h, prev, cur)
        g_now, g_prev = cited("gnpa_ratio", cur), cited("gnpa_ratio", prev)
        car, car_min = cited("car_total", cur), cited("car_minimum", cur)
        buffer = None if car is None or car_min is None else car - car_min
        q, parts = quality.q_bank(roa, None if g_now is None or g_prev is None
                                  else g_now - g_prev, buffer)
        dep, adv = cited("deposits", cur), cited("advances", cur)
        out["quality"] = {"q": q, "parts": parts, "roa": roa,
                          "cited_metrics": {m: {p: v.id for p, v in d.items()}
                                            for m, d in bm.items()}}
        pillars["balance_sheet"] = risk.balance_sheet_bank(
            g_now, cited("nnpa_ratio", cur), cited("provision_coverage", cur), buffer,
            cited("casa_ratio", cur), None if not dep or adv is None else adv / dep)
        pillars["earnings_quality"] = risk.earnings_quality_bank(
            quality.roa_stability(h, years[-6:]))
        if car is not None and car_min is not None and car < car_min:
            vetoes.append("capital ratio below the regulatory minimum")
        if not bm:
            inp.notes.append("no cited bank metrics on file: balance-sheet pillar uses "
                             "nothing; Q uses ROA only")
    else:
        out["quality"] = None
    pillars["governance"] = {"score": None, "measures": {},
                             "note": "no shareholding or pledge source on file"}
    out["risk_pillars"] = pillars
    out["veto_flags"] = vetoes
    out["unchecked_vetoes"] = unchecked
    return out


def write_run(settings: Settings, result: dict[str, Any]) -> tuple[Path, Path]:
    stamp = result["manifest"]["run_at_utc"].replace(":", "").replace("-", "")[:15]
    priv = settings.runs_dir / "p2" / "private"
    priv.mkdir(parents=True, exist_ok=True)
    full = priv / f"value_{result['ticker']}_{stamp}.json"
    full.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    public = settings.runs_dir / "p2" / f"gate2_{result['ticker']}.json"
    public.write_text(json.dumps({
        "ticker": result["ticker"], "business_model": result["business_model"],
        "valuation_date": result["valuation_date"], "status": result["status"],
        "gate2": {"passed": result["gate2"]["passed"],
                  "confidence": result["gate2"]["confidence"],
                  "checks": [{"check": c["check"], "status": c["status"]}
                             for c in result["gate2"]["checks"]]},
        "missing_inputs": result["inputs"]["missing"],
        "manifest": {"run_at_utc": result["manifest"]["run_at_utc"],
                     "git_commit": result["manifest"]["git_commit"]},
        "note": "Numbers are in runs/p2/private (derived from licensed data, not committed)",
    }, indent=1), encoding="utf-8")
    return full, public
