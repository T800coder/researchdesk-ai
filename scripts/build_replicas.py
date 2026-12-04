"""Build the independent spreadsheet replicas behind the C (computation-verified) mark.

DESIGN.md section 4: "Our code matches an independent spreadsheet replica (built with cell
formulas, not Python) within 0.5%."

This script only PLACES inputs and writes spreadsheet FORMULAS as text. It never imports
the researchdesk analytics code and computes nothing itself. LibreOffice then recalculates
each workbook headlessly, and the computed outputs are read back from LibreOffice's file.

Inputs are the recorded regression figures (DESIGN.md 4) and synthetic numbers, so the
workbooks contain no licensed data and can be committed.

Usage:  python scripts/build_replicas.py   (needs openpyxl and soffice on PATH)
Writes: tests/golden/replicas/{replicas.xlsx, recalculated/replicas.xlsx, replica_values.json}
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import Workbook, load_workbook

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "golden" / "replicas"

# name -> (sheet, cell) of every input and output we read back
CELLS: dict[str, dict[str, tuple[str, str]]] = {}


def put(ws, cell: str, value, case: str | None = None, name: str | None = None) -> None:  # type: ignore[no-untyped-def]
    ws[cell] = value
    if case and name:
        CELLS.setdefault(case, {})[name] = (ws.title, cell)


# ------------------------------------------------------------------ 1. explicit path DCF
def explicit_sheet(wb: Workbook) -> None:
    ws = wb.create_sheet("Explicit")
    c = "explicit_regression"
    ws["A1"] = "Explicit-path DCF: Financial Modelling Infosys regression (DESIGN.md 4)"
    for row, (label, name, val) in enumerate([
            ("Base FCF (Rs Cr)", "base_cash_flow", 23009),
            ("Discount rate", "discount_rate", 0.13),
            ("Terminal growth", "terminal_growth", 0.055),
            ("Net cash (Rs Cr)", "net_cash", 10056),
            ("Shares (Cr)", "shares", 415.8)], start=2):
        ws[f"A{row}"] = label
        put(ws, f"B{row}", val, c, name)
    ws["A8"], ws["A9"], ws["A10"], ws["A11"], ws["A12"] = "Year", "Growth", "FCF", "DF", "PV"
    cols = "BCDEF"
    for i, (col, g) in enumerate(zip(cols, [0.10, 0.09, 0.08, 0.07, 0.065], strict=True), start=1):
        ws[f"{col}8"] = i
        put(ws, f"{col}9", g, c, f"growth_{i}")
        prev = "$B$2" if i == 1 else f"{cols[i - 2]}10"
        ws[f"{col}10"] = f"={prev}*(1+{col}9)"
        ws[f"{col}11"] = f"=1/(1+$B$3)^{col}8"
        ws[f"{col}12"] = f"={col}10*{col}11"
    rows = [("Terminal value", "terminal_value", "=F10*(1+B4)/(B3-B4)"),
            ("PV of terminal value", "pv_terminal_value", "=B14*F11"),
            ("Enterprise value", "enterprise_value", "=SUM(B12:F12)+B15"),
            ("Equity value", "equity_value", "=B16+B5"),
            ("Value per share", "value_per_share", "=B17/B6"),
            ("Terminal share of EV", "terminal_share_of_ev", "=B15/B16")]
    for r, (label, name, f) in enumerate(rows, start=14):
        ws[f"A{r}"] = label
        put(ws, f"B{r}", f, c, name)


# ------------------------------------------------------------------ 2. FCFF 10-year model
FCFF_INPUTS = ["revenue_0", "g_start", "g_terminal", "margin_0", "margin_target", "tax_0",
               "sales_to_capital", "roic_terminal", "wacc", "rf", "debt", "cash",
               "minority_interest", "diluted_shares", "years", "margin_converge_year",
               "tax_terminal"]

FCFF_CASES = {
    "fcff_synthetic_small": [1000, 0.12, 0.05, 0.20, 0.22, 0.24, 2.0, 0.15, 0.12, 0.07,
                             100, 300, 10, 50, 10, 5, 0.2517],
    # Infosys-scale magnitudes, synthetic values (not taken from any source)
    "fcff_synthetic_large": [160000, 0.09, 0.06, 0.21, 0.23, 0.27, 1.6, 0.20, 0.115,
                             0.0691, 8000, 40000, 400, 415, 10, 5, 0.2517],
}


def fcff_sheet(wb: Workbook, case: str, values: list[float]) -> None:
    ws = wb.create_sheet(case[:31])
    ws["A1"] = "10-year FCFF model (DESIGN.md 7.2)"
    ref: dict[str, str] = {}
    for r, (name, v) in enumerate(zip(FCFF_INPUTS, values, strict=True), start=2):
        ws[f"A{r}"] = name
        put(ws, f"B{r}", v, case, name)
        ref[name] = f"$B${r}"
    hdr = ["t", "growth", "revenue", "margin", "ebit", "tax_rate", "nopat", "reinvestment",
           "fcff", "discount_factor", "pv_fcff"]
    first = 22
    for j, h in enumerate(hdr):
        ws.cell(row=first - 1, column=j + 1, value=h)
    for t in range(1, 11):
        r = first + t - 1
        prev_rev = ref["revenue_0"] if t == 1 else f"C{r - 1}"
        ws[f"A{r}"] = t
        ws[f"B{r}"] = (f"={ref['g_start']}+({ref['g_terminal']}-{ref['g_start']})"
                       f"*(A{r}-1)/({ref['years']}-1)")
        ws[f"C{r}"] = f"={prev_rev}*(1+B{r})"
        ws[f"D{r}"] = (f"={ref['margin_0']}+({ref['margin_target']}-{ref['margin_0']})"
                       f"*MIN(A{r},{ref['margin_converge_year']})/{ref['margin_converge_year']}")
        ws[f"E{r}"] = f"=C{r}*D{r}"
        ws[f"F{r}"] = f"={ref['tax_0']}+({ref['tax_terminal']}-{ref['tax_0']})*A{r}/{ref['years']}"
        ws[f"G{r}"] = f"=E{r}*(1-F{r})"
        ws[f"H{r}"] = f"=(C{r}-{prev_rev})/{ref['sales_to_capital']}"
        ws[f"I{r}"] = f"=G{r}-H{r}"
        ws[f"J{r}"] = f"=1/(1+{ref['wacc']})^A{r}"
        ws[f"K{r}"] = f"=I{r}*J{r}"
        CELLS[case][f"fcff_{t}"] = (ws.title, f"I{r}")
    last = first + 9
    g, w = ref["g_terminal"], ref["wacc"]
    rows = [
        ("terminal_nopat", f"=C{last}*(1+{g})*D{last}*(1-{ref['tax_terminal']})"),
        ("terminal_fcff", f"=B34*(1-{g}/{ref['roic_terminal']})"),
        ("terminal_value", f"=B35/({w}-{g})"),
        ("pv_terminal_value", f"=B36*J{last}"),
        ("enterprise_value", f"=SUM(K{first}:K{last})+B37"),
        ("equity_value", f"=B38-{ref['debt']}+{ref['cash']}-{ref['minority_interest']}"),
        ("value_per_share", f"=B39/{ref['diluted_shares']}"),
        ("terminal_share_of_ev", "=B37/B38"),
    ]
    for r, (name, f) in enumerate(rows, start=34):
        ws[f"A{r}"] = name
        put(ws, f"B{r}", f, case, name)


# ------------------------------------------------------------------ 3. residual income
RI_INPUTS = ["book_value_0", "roe_0", "roe_long", "payout", "ke", "g_terminal", "shares",
             "years"]
RI_CASES = {
    "ri_synthetic_small": [1000, 0.17, 0.14, 0.25, 0.13, 0.05, 10, 10],
    "ri_synthetic_large": [500000, 0.145, 0.15, 0.20, 0.1359, 0.06, 765, 10],
}


def ri_sheet(wb: Workbook, case: str, values: list[float]) -> None:
    ws = wb.create_sheet(case[:31])
    ws["A1"] = "Residual income model (DESIGN.md 7.3)"
    ref: dict[str, str] = {}
    for r, (name, v) in enumerate(zip(RI_INPUTS, values, strict=True), start=2):
        ws[f"A{r}"] = name
        put(ws, f"B{r}", v, case, name)
        ref[name] = f"$B${r}"
    first = 14
    for j, h in enumerate(["t", "roe", "bv_open", "residual_income", "bv_close", "df", "pv_ri"]):
        ws.cell(row=first - 1, column=j + 1, value=h)
    for t in range(1, 11):
        r = first + t - 1
        ws[f"A{r}"] = t
        ws[f"B{r}"] = f"={ref['roe_0']}+({ref['roe_long']}-{ref['roe_0']})*A{r}/{ref['years']}"
        ws[f"C{r}"] = f"={ref['book_value_0']}" if t == 1 else f"=E{r - 1}"
        ws[f"D{r}"] = f"=(B{r}-{ref['ke']})*C{r}"
        ws[f"E{r}"] = f"=C{r}*(1+B{r}*(1-{ref['payout']}))"
        ws[f"F{r}"] = f"=1/(1+{ref['ke']})^A{r}"
        ws[f"G{r}"] = f"=D{r}*F{r}"
    last = first + 9
    rows = [
        ("terminal_ri", f"=({ref['roe_long']}-{ref['ke']})*E{last}"),
        ("terminal_value", f"=B26/({ref['ke']}-{ref['g_terminal']})"),
        ("pv_terminal_value", f"=B27*F{last}"),
        ("equity_value", f"={ref['book_value_0']}+SUM(G{first}:G{last})+B28"),
        ("value_per_share", f"=B29/{ref['shares']}"),
        ("justified_pb_at_roe_long",
         f"=({ref['roe_long']}-{ref['g_terminal']})/({ref['ke']}-{ref['g_terminal']})"),
    ]
    for r, (name, f) in enumerate(rows, start=26):
        ws[f"A{r}"] = name
        put(ws, f"B{r}", f, case, name)


# ------------------------------------------------------------------ 4. beta, Ke, Kd, WACC
def lcg_returns(seed: int, n: int) -> list[float]:
    """Deterministic pseudo-random weekly returns in about [-4%, +4%] (synthetic inputs)."""
    out, x = [], seed
    for _ in range(n):
        x = (1103515245 * x + 12345) % (2 ** 31)
        out.append((x / 2 ** 31 - 0.5) * 0.08)
    return out


def capm_sheet(wb: Workbook) -> None:
    case = "capm_wacc_synthetic"
    ws = wb.create_sheet("CAPM_WACC")
    ws["A1"] = "Weekly excess-return beta, Blume, Ke, Kd, WACC (DESIGN.md 7.1)"
    n = 261  # closes -> 260 weekly returns
    mkt = lcg_returns(7, n - 1)
    idio = lcg_returns(99, n - 1)
    idx, stk = [100.0], [100.0]
    for m, e in zip(mkt, idio, strict=True):
        idx.append(idx[-1] * (1 + m))
        stk.append(stk[-1] * (1 + 0.004 + 1.2 * m + 0.5 * e))
    params = [("rf", 0.0691), ("erp", 0.055), ("interest_expense", 450.0),
              ("debt_open", 5000.0), ("debt_close", 6000.0), ("market_equity", 60000.0),
              ("book_debt", 6000.0), ("tax_rate", 0.2517)]
    ref: dict[str, str] = {}
    for r, (name, v) in enumerate(params, start=2):
        ws[f"A{r}"] = name
        put(ws, f"B{r}", v, case, name)
        ref[name] = f"$B${r}"
    first = 21
    for j, h in enumerate(["week", "stock_close", "index_close", "rf_week", "stock_ret",
                           "index_ret", "stock_excess", "index_excess"]):
        ws.cell(row=first - 1, column=j + 1, value=h)
    for i in range(n):
        r = first + i
        ws[f"A{r}"] = i
        ws[f"B{r}"] = round(stk[i], 6)
        ws[f"C{r}"] = round(idx[i], 6)
        if i > 0:
            ws[f"D{r}"] = f"=(1+{ref['rf']})^(1/52)-1"
            ws[f"E{r}"] = f"=B{r}/B{r - 1}-1"
            ws[f"F{r}"] = f"=C{r}/C{r - 1}-1"
            ws[f"G{r}"] = f"=E{r}-D{r}"
            ws[f"H{r}"] = f"=F{r}-D{r}"
    CELLS[case]["closes_range"] = (ws.title, f"B{first}:C{first + n - 1}")
    a, b = first + 1, first + n - 1
    rows = [
        ("raw_beta", f"=SLOPE(G{a}:G{b},H{a}:H{b})"),
        ("r_squared", f"=RSQ(G{a}:G{b},H{a}:H{b})"),
        ("adjusted_beta", "=0.67*B11+0.33"),
        ("ke", f"={ref['rf']}+B13*{ref['erp']}"),
        ("kd", f"=MAX({ref['interest_expense']}/AVERAGE({ref['debt_open']},"
               f"{ref['debt_close']}),{ref['rf']})"),
        ("wacc", f"={ref['market_equity']}/({ref['market_equity']}+{ref['book_debt']})*B14"
                 f"+{ref['book_debt']}/({ref['market_equity']}+{ref['book_debt']})*B15*(1-{ref['tax_rate']})"),
    ]
    for r, (name, f) in enumerate(rows, start=11):
        ws[f"A{r}"] = name
        put(ws, f"B{r}", f, case, name)


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        print("soffice not found", file=sys.stderr)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)  # type: ignore[arg-type]
    explicit_sheet(wb)
    for case, vals in FCFF_CASES.items():
        fcff_sheet(wb, case, vals)
    for case, vals in RI_CASES.items():
        ri_sheet(wb, case, vals)
    capm_sheet(wb)
    src = OUT / "replicas.xlsx"
    wb.save(src)
    rec_dir = OUT / "recalculated"
    rec_dir.mkdir(exist_ok=True)
    proc = subprocess.run([soffice, "--headless", "--calc", "--convert-to", "xlsx",
                           "--outdir", str(rec_dir), str(src)],
                          capture_output=True, text=True, timeout=300)
    rec = rec_dir / "replicas.xlsx"
    if proc.returncode != 0 or not rec.exists():
        print(proc.stdout, proc.stderr, file=sys.stderr)
        return 1
    formulas = load_workbook(src)
    values = load_workbook(rec, data_only=True)
    out: dict[str, object] = {
        "built_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "calculator": subprocess.run([soffice, "--version"], capture_output=True,
                                     text=True).stdout.strip(),
        "formula_workbook_sha256": sha256(src),
        "recalculated_workbook_sha256": sha256(rec),
        "cases": {},
    }
    for case, cells in CELLS.items():
        entry: dict[str, object] = {}
        for name, (sheet, cell) in cells.items():
            if ":" in cell:
                rng = values[sheet][cell]
                entry[name] = [[c.value for c in row] for row in rng]
                continue
            v = values[sheet][cell].value
            f = formulas[sheet][cell].value
            if isinstance(f, str) and f.startswith("="):
                if not isinstance(v, (int, float)):
                    print(f"{case}.{name} not computed: {v!r}", file=sys.stderr)
                    return 1
                entry[name] = {"value": v, "formula": f, "cell": f"{sheet}!{cell}"}
            else:
                entry[name] = {"input": v, "cell": f"{sheet}!{cell}"}
        out["cases"][case] = entry  # type: ignore[index]
    (OUT / "replica_values.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"wrote {OUT / 'replica_values.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
