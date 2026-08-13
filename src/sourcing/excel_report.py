"""Excel workbook export — 12 tabs, live formulas, openpyxl.

Every derived number (percentile ranks, quadrant assignment, savings,
reconciliation) is a real Excel formula referencing an input data block, not
a value pasted in by pandas. Only Excel-2007-era functions are used anywhere
in this workbook: no XLOOKUP / FILTER / SORT / UNIQUE / SEQUENCE. Filtering
against a "(All)" dropdown option uses a SUMPRODUCT mask,
`(($sel="(All)") + (range=$sel) > 0)`, because SUMIFS cannot express
"match this value OR match everything" in one criterion.

Colour convention (financial-model standard):
  blue = input, black = formula, green = cross-sheet link, yellow = key assumption.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, PieChart, Reference, ScatterChart, Series
from openpyxl.chart.marker import Marker
from openpyxl.chart.series import SeriesLabel
from openpyxl.comments import Comment
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Border, Font, NamedStyle, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

from src.shared.theme import EXCEL_CONVENTION

# ---------------------------------------------------------------------------
# Styling
# ---------------------------------------------------------------------------
FONT_INPUT = Font(color=EXCEL_CONVENTION["input"])
FONT_FORMULA = Font(color=EXCEL_CONVENTION["formula"])
FONT_LINK = Font(color=EXCEL_CONVENTION["cross_sheet_link"])
FONT_ASSUMPTION = Font(color=EXCEL_CONVENTION["key_assumption"], bold=True)
FILL_ASSUMPTION = PatternFill("solid", fgColor="FFF9E5")
FILL_HEADER = PatternFill("solid", fgColor="0B3D5C")
FONT_HEADER = Font(color="FFFFFF", bold=True)
FILL_TITLE = PatternFill("solid", fgColor="0B3D5C")
FONT_TITLE = Font(color="FFFFFF", bold=True, size=16)
THIN = Side(style="thin", color="D9D9D9")
BORDER_ALL = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def _title(ws: Worksheet, text: str, row: int = 1, span: int = 8) -> None:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=span)
    cell = ws.cell(row=row, column=1, value=text)
    cell.font = FONT_TITLE
    cell.fill = FILL_TITLE
    cell.alignment = Alignment(vertical="center", indent=1)
    ws.row_dimensions[row].height = 28


def _header_row(ws: Worksheet, row: int, col_start: int, headers: list[str]) -> None:
    for i, h in enumerate(headers):
        c = ws.cell(row=row, column=col_start + i, value=h)
        c.font = FONT_HEADER
        c.fill = FILL_HEADER
        c.border = BORDER_ALL
        c.alignment = Alignment(horizontal="center")


def _write_table(ws: Worksheet, df: pd.DataFrame, start_row: int, start_col: int = 1) -> dict[str, int]:
    """Write a DataFrame as an input data block with a header row. Returns
    a {column_name: excel_column_index} map for building formulas against it."""
    _header_row(ws, start_row, start_col, list(df.columns))
    col_map = {col: start_col + i for i, col in enumerate(df.columns)}
    for r, (_, row) in enumerate(df.iterrows(), start=start_row + 1):
        for c, col in enumerate(df.columns, start=start_col):
            val = row[col]
            if isinstance(val, (pd.Timestamp,)):
                val = val.to_pydatetime()
            if hasattr(val, "item"):
                val = val.item()
            cell = ws.cell(row=r, column=c, value=val)
            cell.font = FONT_INPUT
            cell.border = BORDER_ALL
    for col_name, col_idx in col_map.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = max(12, len(col_name) + 2)
    return {"col_map": col_map, "first_data_row": start_row + 1, "last_data_row": start_row + len(df)}


def _assumption_cell(ws: Worksheet, row: int, col: int, label: str, value, comment: str = "") -> str:
    lbl = ws.cell(row=row, column=col, value=label)
    lbl.font = Font(bold=True)
    vcell = ws.cell(row=row, column=col + 1, value=value)
    vcell.font = FONT_ASSUMPTION
    vcell.fill = FILL_ASSUMPTION
    vcell.border = BORDER_ALL
    if comment:
        vcell.comment = Comment(comment, "Sourcing Intelligence Engine")
    return f"'{ws.title}'!${get_column_letter(col + 1)}${row}"


def _pct_rank_formula(cell_ref: str, rng: str) -> str:
    """Ascending percentile rank, ties AVERAGED, as an Excel-2007 formula.

    Matches pandas' `Series.rank(pct=True)` exactly, including tie handling —
    plain RANK() alone gives every tied value the same (lowest) rank, which
    silently diverges from pandas whenever a driver has repeated values (e.g.
    the 1-5 integer engineering scores here, where ties are the norm, not the
    exception). RANK(...) + (COUNTIF(...)-1)/2 is the standard correction:
    it spreads the tied group across the ranks it collectively occupies,
    exactly like averaging.
    """
    return f"(RANK({cell_ref},{rng},1)+(COUNTIF({rng},{cell_ref})-1)/2)/COUNT({rng})"


def _print_setup(ws: Worksheet, area: str) -> None:
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_area = area


# ---------------------------------------------------------------------------
# Tab 1: Read Me & Assumptions
# ---------------------------------------------------------------------------
def build_readme_sheet(wb: Workbook, results: dict) -> None:
    ws = wb.create_sheet("Read Me & Assumptions")
    _title(ws, "Strategic Sourcing Intelligence Engine — Read Me", span=6)
    cfg = results["cfg"]
    lines = [
        "", "ALL DATA IN THIS WORKBOOK IS SYNTHETIC.",
        f"{cfg['meta']['company_name']} is a fictitious company invented for this portfolio project.",
        "No real supplier, buyer, contract, or transaction is represented anywhere in this file.",
        "",
        "Colour convention (financial-model standard):",
        "  Blue text      = input (a fact loaded from the analysis)",
        "  Black text     = formula (computed live in this workbook)",
        "  Green text     = cross-sheet link",
        "  Yellow highlight = key assumption you can change",
        "",
        "Tabs:",
        "  1. Read Me & Assumptions   7. Contract Pipeline",
        "  2. Executive Summary       8. Award Optimisation",
        "  3. Savings Model           9. Compliance",
        "  4. Category Intelligence  10. Price-Volume-Mix",
        "  5. Kraljic                11. Data Dictionary",
        "  6. Supplier Leverage      12. Dashboard",
        "",
        f"As-of date: {cfg['contracts']['as_of_date']}",
        f"Reporting currency: {cfg['meta']['reporting_unit']}",
        f"Validation status at build time: {results['register'].summary()['status']} "
        f"({results['register'].summary()['n_errors']} errors, {results['register'].summary()['n_warnings']} warnings)",
        "",
        "Known limitations are documented in full on docs/ASSUMPTIONS.md and repeated briefly here:",
        "  - Contract benchmark is an INTERNAL 1st-quartile of our own paid prices, not an external",
        "    market price — auditable and reproducible, but conservative.",
        "  - Kraljic Profit Impact / Supply Risk drivers include 1-5 engineering ratings that are",
        "    scenario inputs, not independently observed market data.",
        "  - Award optimiser prices are trailing averages, not live supplier quotes.",
    ]
    for i, line in enumerate(lines, start=3):
        ws.cell(row=i, column=1, value=line)
    ws.column_dimensions["A"].width = 100
    ws.sheet_view.showGridLines = False
    _print_setup(ws, "A1:F40")


# ---------------------------------------------------------------------------
# Tab 4: Category Intelligence (built before Kraljic/Exec Summary since they link to it)
# ---------------------------------------------------------------------------
def build_category_intelligence_sheet(wb: Workbook, results: dict) -> dict:
    ws = wb.create_sheet("Category Intelligence")
    _title(ws, "Category Intelligence", span=10)

    hhi = results["hhi"]
    cats = results["data"].categories
    df = cats.merge(hhi[["category_id", "hhi", "high_supply_risk", "annual_spend_inr_cr", "n_suppliers"]], on="category_id")
    df = df[["category_id", "category_name", "l1_family", "annual_spend_inr_cr", "hhi", "n_suppliers",
              "criticality_score", "substitution_difficulty_score", "lead_time_days",
              "geographic_concentration_score", "tooled_part_flag"]].sort_values("annual_spend_inr_cr", ascending=False)

    meta = _write_table(ws, df, start_row=3)
    cm, first, last = meta["col_map"], meta["first_data_row"], meta["last_data_row"]
    # explicit category_id -> row lookup: other tabs must NOT assume identical row order across
    # sheets (this one is spend-sorted; other tabs sort differently), or their formulas would
    # silently reference a different category's data at the same row position.
    category_row = {cat_id: first + i for i, cat_id in enumerate(df["category_id"])}

    # live formula columns: rank, cumulative spend share (Pareto), and inverse supplier count
    # (as its own column, not a rank inversion trick — RANK(1/n) is NOT exactly 1-RANK(n)/COUNT,
    # they differ by a constant 1/n, so the Kraljic tab's percentile rank needs the real reciprocal).
    rank_col = cm["tooled_part_flag"] + 1
    ws.cell(row=3, column=rank_col, value="spend_rank").font = FONT_HEADER
    ws.cell(row=3, column=rank_col).fill = FILL_HEADER
    cum_col = rank_col + 1
    ws.cell(row=3, column=cum_col, value="cumulative_spend_share").font = FONT_HEADER
    ws.cell(row=3, column=cum_col).fill = FILL_HEADER
    inv_supplier_col = cum_col + 1
    ws.cell(row=3, column=inv_supplier_col, value="inverse_supplier_count").font = FONT_HEADER
    ws.cell(row=3, column=inv_supplier_col).fill = FILL_HEADER

    spend_letter = get_column_letter(cm["annual_spend_inr_cr"])
    n_supplier_letter = get_column_letter(cm["n_suppliers"])
    total_ref = f"SUM(${spend_letter}${first}:${spend_letter}${last})"
    for r in range(first, last + 1):
        rc = ws.cell(row=r, column=rank_col, value=f"=RANK({spend_letter}{r},${spend_letter}${first}:${spend_letter}${last})")
        rc.font = FONT_FORMULA
        cc = ws.cell(row=r, column=cum_col,
                      value=f"=SUMIF(${spend_letter}${first}:${spend_letter}${last},\">=\"&{spend_letter}{r},"
                            f"${spend_letter}${first}:${spend_letter}${last})/{total_ref}")
        cc.font = FONT_FORMULA
        cc.number_format = "0.0%"
        ic = ws.cell(row=r, column=inv_supplier_col, value=f"=1/{n_supplier_letter}{r}")
        ic.font = FONT_FORMULA

    ws.freeze_panes = "A4"
    _print_setup(ws, f"A1:{get_column_letter(inv_supplier_col)}{last}")
    return {"col_map": cm, "first": first, "last": last, "rank_col": rank_col, "cum_col": cum_col,
            "inv_supplier_col": inv_supplier_col, "sheet": ws.title, "category_row": category_row}


# ---------------------------------------------------------------------------
# Tab 5: Kraljic — live percentile-rank + weighted composite + quadrant
# ---------------------------------------------------------------------------
def build_kraljic_sheet(wb: Workbook, results: dict, cat_ref: dict) -> dict:
    ws = wb.create_sheet("Kraljic")
    _title(ws, "Kraljic Matrix — Live Recomputation", span=10)

    cfg = results["cfg"]
    kdf = results["kraljic"]["classified"]
    cm_cat, first_cat, last_cat, cat_sheet = cat_ref["col_map"], cat_ref["first"], cat_ref["last"], cat_ref["sheet"]
    category_row = cat_ref["category_row"]

    # assumptions block: weights + split + borderline margin (yellow, editable)
    r = 3
    ws.cell(row=r, column=1, value="Assumptions").font = Font(bold=True, size=12); r += 1
    pi_weight_refs, sr_weight_refs = {}, {}
    for driver, weight in cfg["kraljic"]["profit_impact"]["drivers"].items():
        pi_weight_refs[driver] = _assumption_cell(ws, r, 1, f"PI weight: {driver}", weight); r += 1
    for driver, weight in cfg["kraljic"]["supply_risk"]["drivers"].items():
        sr_weight_refs[driver] = _assumption_cell(ws, r, 1, f"SR weight: {driver}", weight); r += 1
    split_ref = _assumption_cell(ws, r, 1, "Quadrant split (0-100)", cfg["kraljic"]["quadrant_split"]); r += 1
    margin_ref = _assumption_cell(ws, r, 1, "Borderline margin (points)", cfg["kraljic"]["borderline_margin_points"]); r += 2

    table_start = r
    df = kdf[["category_id", "category_name", "quadrant", "profit_impact", "supply_risk", "is_borderline"]].copy()
    df = df.rename(columns={"quadrant": "quadrant_python", "profit_impact": "profit_impact_python", "supply_risk": "supply_risk_python"})
    meta = _write_table(ws, df, start_row=table_start)
    cm, first, last = meta["col_map"], meta["first_data_row"], meta["last_data_row"]

    # live PI / SR composite via RANK/COUNT percentile ranks (Excel-2007 functions) per driver.
    # inverse_supplier_count reads the CATEGORY sheet's own inverse_supplier_count formula column
    # (1/n_suppliers), not a rank-inversion trick on n_suppliers — RANK(1/x) != 1-RANK(x)/COUNT,
    # they differ by a constant 1/n.
    driver_to_catcol = {
        "annual_spend_inr_cr": "annual_spend_inr_cr", "criticality_score": "criticality_score",
        "substitution_difficulty_score": "substitution_difficulty_score",
        "inverse_supplier_count": "inverse_supplier_count",
        "hhi": "hhi", "lead_time_days": "lead_time_days",
        "geographic_concentration_score": "geographic_concentration_score",
    }
    cm_cat = dict(cm_cat)
    cm_cat["inverse_supplier_count"] = cat_ref["inv_supplier_col"]

    pi_col = cm["is_borderline"] + 1
    sr_col = pi_col + 1
    quad_col = sr_col + 1
    border_col = quad_col + 1
    for col, name in [(pi_col, "profit_impact_live"), (sr_col, "supply_risk_live"), (quad_col, "quadrant_live"), (border_col, "is_borderline_live")]:
        c = ws.cell(row=table_start, column=col, value=name); c.font = FONT_HEADER; c.fill = FILL_HEADER

    for i, r_idx in enumerate(range(first, last + 1)):
        cat_row = category_row[df.iloc[i]["category_id"]]
        pi_terms = []
        for driver, weight_ref in pi_weight_refs.items():
            cat_col_letter = get_column_letter(cm_cat[driver_to_catcol[driver]])
            rng = f"'{cat_sheet}'!${cat_col_letter}${first_cat}:${cat_col_letter}${last_cat}"
            cell_ref = f"'{cat_sheet}'!${cat_col_letter}${cat_row}"
            pi_terms.append(f"{weight_ref}*{_pct_rank_formula(cell_ref, rng)}*100")
        ws.cell(row=r_idx, column=pi_col, value="=" + "+".join(pi_terms)).font = FONT_FORMULA

        sr_terms = []
        for driver, weight_ref in sr_weight_refs.items():
            cat_col_letter = get_column_letter(cm_cat[driver_to_catcol[driver]])
            rng = f"'{cat_sheet}'!${cat_col_letter}${first_cat}:${cat_col_letter}${last_cat}"
            cell_ref = f"'{cat_sheet}'!${cat_col_letter}${cat_row}"
            sr_terms.append(f"{weight_ref}*{_pct_rank_formula(cell_ref, rng)}*100")
        ws.cell(row=r_idx, column=sr_col, value="=" + "+".join(sr_terms)).font = FONT_FORMULA

        pi_cell = f"{get_column_letter(pi_col)}{r_idx}"
        sr_cell = f"{get_column_letter(sr_col)}{r_idx}"
        quad_formula = (
            f'=IF(AND({pi_cell}>{split_ref},{sr_cell}>{split_ref}),"Strategic",'
            f'IF(AND({pi_cell}>{split_ref},{sr_cell}<={split_ref}),"Leverage",'
            f'IF(AND({pi_cell}<={split_ref},{sr_cell}>{split_ref}),"Bottleneck","Non-critical")))'
        )
        ws.cell(row=r_idx, column=quad_col, value=quad_formula).font = FONT_FORMULA
        border_formula = f"=OR(ABS({pi_cell}-{split_ref})<={margin_ref},ABS({sr_cell}-{split_ref})<={margin_ref})"
        ws.cell(row=r_idx, column=border_col, value=border_formula).font = FONT_FORMULA

    ws.freeze_panes = f"A{table_start + 1}"
    _print_setup(ws, f"A1:{get_column_letter(border_col)}{last}")
    return {"col_map": cm, "first": first, "last": last, "pi_col": pi_col, "sr_col": sr_col,
            "quad_col": quad_col, "border_col": border_col, "sheet": ws.title, "split_ref": split_ref}


# ---------------------------------------------------------------------------
# Tab 10: Price-Volume-Mix (with a reconciliation cell that must read zero)
# ---------------------------------------------------------------------------
def build_pvm_sheet(wb: Workbook, results: dict) -> None:
    ws = wb.create_sheet("Price-Volume-Mix")
    _title(ws, "Price / Volume / Mix Decomposition", span=8)

    df = results["pvm"][["category_id", "spend_period0_inr_cr", "spend_period1_inr_cr", "delta_spend_inr_cr",
                          "volume_effect_inr_cr", "mix_effect_inr_cr", "price_effect_inr_cr"]].copy()
    meta = _write_table(ws, df, start_row=3)
    cm, first, last = meta["col_map"], meta["first_data_row"], meta["last_data_row"]

    recon_col = cm["price_effect_inr_cr"] + 1
    ws.cell(row=3, column=recon_col, value="reconciliation_residual").font = FONT_HEADER
    ws.cell(row=3, column=recon_col).fill = FILL_HEADER
    for r in range(first, last + 1):
        v_c = f"{get_column_letter(cm['volume_effect_inr_cr'])}{r}"
        m_c = f"{get_column_letter(cm['mix_effect_inr_cr'])}{r}"
        p_c = f"{get_column_letter(cm['price_effect_inr_cr'])}{r}"
        d_c = f"{get_column_letter(cm['delta_spend_inr_cr'])}{r}"
        cell = ws.cell(row=r, column=recon_col, value=f"=ROUND(({v_c}+{m_c}+{p_c})-{d_c},6)")
        cell.font = FONT_FORMULA
        cell.number_format = "0.000000"

    total_row = last + 2
    ws.cell(row=total_row, column=1, value="TOTAL / reconciliation check (must read 0)").font = Font(bold=True)
    total_recon_col_letter = get_column_letter(recon_col)
    total_cell = ws.cell(row=total_row, column=recon_col,
                          value=f"=ROUND(SUM({total_recon_col_letter}{first}:{total_recon_col_letter}{last}),6)")
    total_cell.font = Font(bold=True, color=EXCEL_CONVENTION["formula"])
    total_cell.fill = PatternFill("solid", fgColor="E8F5E9")

    ws.freeze_panes = "A4"
    _print_setup(ws, f"A1:{get_column_letter(recon_col)}{total_row}")


# ---------------------------------------------------------------------------
# Tab 9: Compliance
# ---------------------------------------------------------------------------
def build_compliance_sheet(wb: Workbook, results: dict) -> None:
    ws = wb.create_sheet("Compliance")
    _title(ws, "Compliance Engine — 5 Rules", span=6)

    rules_df = results["compliance"]["rule_summary"]
    meta = _write_table(ws, rules_df, start_row=3)
    cm, first, last = meta["col_map"], meta["first_data_row"], meta["last_data_row"]

    total_row = last + 2
    ws.cell(row=total_row, column=1, value="Total flagged spend (Cr)").font = Font(bold=True)
    lines_letter = get_column_letter(cm["flagged_spend_inr_cr"])
    ws.cell(row=total_row, column=2, value=f"=SUM({lines_letter}{first}:{lines_letter}{last})").font = FONT_FORMULA

    ws.cell(row=total_row + 1, column=1, value="Coverage %").font = Font(bold=True)
    total_addr_ref = _assumption_cell(ws, total_row + 1, 2, "", results["compliance"]["coverage_pct"])
    ws[f"B{total_row+1}"].number_format = "0.0%"

    scorecard_df = results["compliance"]["buyer_scorecard"][["buyer_id", "total_spend", "flagged_spend", "compliance_rate"]]
    sc_start = total_row + 4
    ws.cell(row=sc_start - 1, column=1, value="Buyer Compliance Scorecard").font = Font(bold=True, size=12)
    sc_meta = _write_table(ws, scorecard_df, start_row=sc_start)

    chart = BarChart()
    chart.title = "Flagged Spend by Rule (INR Cr)"
    chart.type = "col"
    data = Reference(ws, min_col=cm["flagged_spend_inr_cr"], min_row=3, max_row=last)
    cats = Reference(ws, min_col=cm["rule_id"], min_row=first, max_row=last)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(cats)
    chart.visible_cells_only = False
    ws.add_chart(chart, f"{get_column_letter(cm['flagged_spend_pct_of_total'] + 2)}3")

    ws.freeze_panes = "A4"
    _print_setup(ws, f"A1:H{sc_meta['last_data_row']}")


# ---------------------------------------------------------------------------
# Tab 6: Supplier Leverage
# ---------------------------------------------------------------------------
def build_leverage_sheet(wb: Workbook, results: dict) -> None:
    ws = wb.create_sheet("Supplier Leverage")
    _title(ws, "Negotiation Leverage", span=10)

    df = results["negotiation"][["category_id", "supplier_id", "buyer_leverage", "supplier_leverage",
                                  "leverage_diff", "leverage_band", "quadrant", "qualified_alternates",
                                  "tactic", "aggressive"]].sort_values("leverage_diff", ascending=False)
    meta = _write_table(ws, df, start_row=3)
    cm, first, last = meta["col_map"], meta["first_data_row"], meta["last_data_row"]

    chart = ScatterChart()
    chart.title = "Buyer vs Supplier Leverage"
    chart.x_axis.title = "Supplier Leverage"
    chart.y_axis.title = "Buyer Leverage"
    xvalues = Reference(ws, min_col=cm["supplier_leverage"], min_row=first, max_row=last)
    yvalues = Reference(ws, min_col=cm["buyer_leverage"], min_row=first, max_row=last)
    series = Series(yvalues, xvalues, title="Categories")
    series.marker = Marker(symbol="circle", size=6)
    series.marker.graphicalProperties.solidFill = "1B7F9E"
    series.graphicalProperties.line.noFill = True
    chart.series.append(series)
    chart.visible_cells_only = False
    ws.add_chart(chart, f"{get_column_letter(cm['aggressive'] + 2)}3")

    ws.freeze_panes = "A4"
    _print_setup(ws, f"A1:{get_column_letter(cm['aggressive'])}{last}")


# ---------------------------------------------------------------------------
# Tab 7: Contract Pipeline
# ---------------------------------------------------------------------------
def build_contract_pipeline_sheet(wb: Workbook, results: dict) -> dict:
    ws = wb.create_sheet("Contract Pipeline")
    _title(ws, "Contract Pipeline", span=10)

    df = results["contracts"]["pipeline"][[
        "contract_id", "category_id", "supplier_id", "quadrant", "benchmark_price_inr",
        "current_avg_unit_price_inr", "addressed_spend_inr_cr", "price_gap_pct",
        "gross_savings_potential_inr_cr", "realisation_factor", "leverage_modifier",
        "realisation_pct", "expected_savings_inr_cr", "usable_days", "urgency",
        "execution_wave", "auto_renew", "silent_renewal_risk",
    ]].sort_values("usable_days")
    meta = _write_table(ws, df, start_row=3)
    cm, first, last = meta["col_map"], meta["first_data_row"], meta["last_data_row"]

    total_row = last + 2
    for label, col in [("Total addressed spend (Cr)", "addressed_spend_inr_cr"),
                        ("Total expected savings (Cr)", "expected_savings_inr_cr")]:
        letter = get_column_letter(cm[col])
        ws.cell(row=total_row, column=1, value=label).font = Font(bold=True)
        ws.cell(row=total_row, column=2, value=f"=SUM({letter}{first}:{letter}{last})").font = FONT_FORMULA
        total_row += 1

    ws.freeze_panes = "A4"
    _print_setup(ws, f"A1:{get_column_letter(cm['silent_renewal_risk'])}{last}")
    return {"col_map": cm, "first": first, "last": last, "sheet": ws.title}


# ---------------------------------------------------------------------------
# Tab 8: Award Optimisation
# ---------------------------------------------------------------------------
def build_award_optimisation_sheet(wb: Workbook, results: dict) -> None:
    ws = wb.create_sheet("Award Optimisation")
    _title(ws, "Award Optimiser Results", span=8)

    baseline = results["award"]["baseline"]
    feas = results["award"]["feasibility"][["category_id", "is_feasible", "current_cost_inr_cr",
                                             "optimal_cost_inr_cr", "saving_inr_cr", "is_cost_of_compliance"]]
    df = baseline.merge(feas, on="category_id")
    meta = _write_table(ws, df, start_row=3)
    cm, first, last = meta["col_map"], meta["first_data_row"], meta["last_data_row"]

    total_row = last + 2
    letter = get_column_letter(cm["saving_inr_cr"])
    ws.cell(row=total_row, column=1, value="Total saving (Cr)").font = Font(bold=True)
    ws.cell(row=total_row, column=2, value=f"=SUM({letter}{first}:{letter}{last})").font = FONT_FORMULA

    frontier = results["award"]["portfolio_frontier"]
    f_start = total_row + 3
    ws.cell(row=f_start - 1, column=1, value="Cost-of-De-Risking Frontier (feasible categories only)").font = Font(bold=True, size=12)
    f_meta = _write_table(ws, frontier, start_row=f_start)

    chart = LineChart()
    chart.title = "Cost-of-De-Risking Frontier"
    data = Reference(ws, min_col=f_meta["col_map"]["cost_inr_cr"], min_row=f_start, max_row=f_meta["last_data_row"])
    cats = Reference(ws, min_col=f_meta["col_map"]["cap"], min_row=f_meta["first_data_row"], max_row=f_meta["last_data_row"])
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(cats)
    chart.visible_cells_only = False
    ws.add_chart(chart, f"E{f_start - 1}")

    ws.freeze_panes = "A4"
    _print_setup(ws, f"A1:H{f_meta['last_data_row']}")


# ---------------------------------------------------------------------------
# Tab 2: Executive Summary
# ---------------------------------------------------------------------------
def build_executive_summary_sheet(wb: Workbook, results: dict, cat_ref: dict, kraljic_ref: dict) -> None:
    ws = wb.create_sheet("Executive Summary", 1)
    _title(ws, "Executive Summary", span=6)

    cfg = results["cfg"]
    hhi = results["hhi"]
    r = 3
    ws.cell(row=r, column=1, value=f"{cfg['meta']['company_name']} (fictitious) — as of {cfg['contracts']['as_of_date']}").font = Font(italic=True)
    r += 2

    kpis = [
        ("Annualised addressable spend (Cr)", f"=SUM('Category Intelligence'!{get_column_letter(cat_ref['col_map']['annual_spend_inr_cr'])}{cat_ref['first']}:{get_column_letter(cat_ref['col_map']['annual_spend_inr_cr'])}{cat_ref['last']})"),
        ("Categories over HHI risk threshold", f"=COUNTIF('Category Intelligence'!{get_column_letter(cat_ref['col_map']['hhi'])}{cat_ref['first']}:{get_column_letter(cat_ref['col_map']['hhi'])}{cat_ref['last']},\">\"&{cfg['spend_cube']['hhi']['high_risk_threshold']})"),
        ("Compliant spend coverage %", None),
        ("Contract pipeline expected savings (Cr)", None),
        ("Award optimiser saving (Cr)", None),
        ("Silent renewal risk contracts", None),
    ]
    values_direct = {
        2: results["compliance"]["coverage_pct"],
        3: results["contracts"]["total_expected_savings_inr_cr"],
        4: results["award"]["total_saving_inr_cr"],
        5: results["contracts"]["n_silent_renewal_risk"],
    }
    for i, (label, formula) in enumerate(kpis):
        ws.cell(row=r, column=1, value=label).font = Font(bold=True)
        if formula:
            c = ws.cell(row=r, column=2, value=formula)
            c.font = FONT_LINK
        else:
            c = ws.cell(row=r, column=2, value=values_direct[i])
            c.font = FONT_INPUT
        if "%" in label:
            c.number_format = "0.0%"
        r += 1

    r += 1
    ws.cell(row=r, column=1, value="Quadrant mix (live link to Kraljic tab)").font = Font(bold=True, size=12)
    r += 1
    quad_col_letter = get_column_letter(kraljic_ref["quad_col"])
    for quadrant in ["Strategic", "Leverage", "Bottleneck", "Non-critical"]:
        ws.cell(row=r, column=1, value=quadrant)
        formula = f"=COUNTIF('Kraljic'!{quad_col_letter}{kraljic_ref['first']}:{quad_col_letter}{kraljic_ref['last']},\"{quadrant}\")"
        ws.cell(row=r, column=2, value=formula).font = FONT_LINK
        r += 1

    ws.column_dimensions["A"].width = 42
    ws.column_dimensions["B"].width = 18
    _print_setup(ws, f"A1:B{r+2}")


# ---------------------------------------------------------------------------
# Tab 3: Savings Model — live scenario levers + colour-scaled sensitivity grid
# ---------------------------------------------------------------------------
def build_savings_model_sheet(wb: Workbook, results: dict, contract_ref: dict) -> None:
    ws = wb.create_sheet("Savings Model", 2)
    _title(ws, "Savings Model — Scenario Levers", span=8)

    r = 3
    ws.cell(row=r, column=1, value="Scenario levers").font = Font(bold=True, size=12); r += 1
    realisation_mult_ref = _assumption_cell(ws, r, 1, "Realisation multiplier (x baseline)", 1.0,
                                             "Scales every contract's realisation_pct. 1.0 = model baseline."); r += 1
    adoption_ref = _assumption_cell(ws, r, 1, "Adoption rate (% of addressed spend actioned)", 1.0); r += 2

    cm, first, last = contract_ref["col_map"], contract_ref["first"], contract_ref["last"]
    gross_letter = get_column_letter(cm["gross_savings_potential_inr_cr"])
    real_letter = get_column_letter(cm["realisation_pct"])

    ws.cell(row=r, column=1, value="Scenario expected savings (Cr)").font = Font(bold=True)
    formula = (
        f"=SUMPRODUCT('Contract Pipeline'!{gross_letter}{first}:{gross_letter}{last},"
        f"'Contract Pipeline'!{real_letter}{first}:{real_letter}{last})*{realisation_mult_ref}*{adoption_ref}"
    )
    scenario_cell = ws.cell(row=r, column=2, value=formula)
    scenario_cell.font = FONT_LINK
    scenario_total_ref = f"'Savings Model'!$B${r}"
    r += 3

    ws.cell(row=r, column=1, value="Sensitivity grid — Scenario savings (Cr) by realisation multiplier x adoption rate").font = Font(bold=True, size=12)
    r += 1
    grid_start = r + 1
    realisation_steps = [0.7, 0.85, 1.0, 1.15, 1.3]
    adoption_steps = [0.6, 0.75, 0.9, 1.0, 1.1]

    ws.cell(row=grid_start - 1, column=1, value="realisation \\ adoption →")
    for j, adopt in enumerate(adoption_steps):
        ws.cell(row=grid_start - 1, column=2 + j, value=adopt).font = FONT_INPUT
    for i, real_mult in enumerate(realisation_steps):
        row_idx = grid_start + i
        ws.cell(row=row_idx, column=1, value=real_mult).font = FONT_INPUT
        for j, adopt in enumerate(adoption_steps):
            col_idx = 2 + j
            f = (f"=SUMPRODUCT('Contract Pipeline'!{gross_letter}{first}:{gross_letter}{last},"
                 f"'Contract Pipeline'!{real_letter}{first}:{real_letter}{last})*{real_mult}*{adopt}")
            ws.cell(row=row_idx, column=col_idx, value=f).font = FONT_FORMULA

    grid_end_row = grid_start + len(realisation_steps) - 1
    grid_end_col = 1 + len(adoption_steps)
    color_rule = ColorScaleRule(
        start_type="min", start_color="F8696B", mid_type="percentile", mid_value=50, mid_color="FFEB84",
        end_type="max", end_color="63BE7B",
    )
    grid_range = f"{get_column_letter(2)}{grid_start}:{get_column_letter(grid_end_col)}{grid_end_row}"
    ws.conditional_formatting.add(grid_range, color_rule)

    ws.column_dimensions["A"].width = 34
    _print_setup(ws, f"A1:{get_column_letter(grid_end_col)}{grid_end_row + 2}")


# ---------------------------------------------------------------------------
# Tab 11: Data Dictionary
# ---------------------------------------------------------------------------
def build_data_dictionary_sheet(wb: Workbook) -> None:
    ws = wb.create_sheet("Data Dictionary")
    _title(ws, "Data Dictionary", span=4)
    rows = [
        ("hhi", "Category Intelligence", "Herfindahl-Hirschman Index of supplier spend shares within a category (0-1). High = concentrated = OUR supply risk."),
        ("profit_impact / supply_risk", "Kraljic", "0-100 weighted composite of percentile-ranked drivers (see METHODOLOGY.md)."),
        ("buyer_leverage / supplier_leverage", "Supplier Leverage", "Independent 1-10 scores from observable drivers via monotone anchor pairs."),
        ("benchmark_price_inr", "Contract Pipeline", "1st-quartile of price actually paid in the category, index-adjusted to the as-of date."),
        ("realisation_pct", "Contract Pipeline", "quadrant realisation factor x leverage modifier (centred on 1.0) — a single composition, not a second discount."),
        ("cap", "Award Optimisation", "Concentration cap swept 40-100% to build the cost-of-de-risking frontier."),
        ("reconciliation_residual", "Price-Volume-Mix", "Volume+Mix+Price effects minus the actual spend change. Must equal 0 (to float tolerance)."),
    ]
    _header_row(ws, 3, 1, ["Field", "Tab", "Definition"])
    for i, row in enumerate(rows, start=4):
        for c, val in enumerate(row, start=1):
            ws.cell(row=i, column=c, value=val).border = BORDER_ALL
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 20
    ws.column_dimensions["C"].width = 90
    _print_setup(ws, f"A1:C{len(rows)+4}")


# ---------------------------------------------------------------------------
# Tab 12: Dashboard — dropdowns, KPI tiles, top-10 table, matrix, alerts, 6 charts
# ---------------------------------------------------------------------------
def build_dashboard_sheet(wb: Workbook, results: dict, cat_ref: dict, kraljic_ref: dict, contract_ref: dict) -> None:
    ws = wb.create_sheet("Dashboard")
    _title(ws, "Dashboard", span=12)

    # --- 4 data-validation dropdowns ---
    ws.cell(row=3, column=1, value="Scenario").font = Font(bold=True)
    ws.cell(row=3, column=2, value="Base").font = FONT_INPUT
    ws.cell(row=4, column=1, value="Quadrant").font = Font(bold=True)
    ws.cell(row=4, column=2, value="(All)").font = FONT_INPUT
    ws.cell(row=5, column=1, value="L1 Family").font = Font(bold=True)
    ws.cell(row=5, column=2, value="(All)").font = FONT_INPUT
    ws.cell(row=6, column=1, value="Urgency").font = Font(bold=True)
    ws.cell(row=6, column=2, value="(All)").font = FONT_INPUT

    dv_scenario = DataValidation(type="list", formula1='"Base,Optimistic,Conservative"', allow_blank=False)
    dv_quadrant = DataValidation(type="list", formula1='"(All),Strategic,Leverage,Bottleneck,Non-critical"', allow_blank=False)
    families = sorted(results["data"].categories["l1_family"].unique())
    dv_family = DataValidation(type="list", formula1=f'"(All),{",".join(families)}"', allow_blank=False)
    dv_urgency = DataValidation(type="list", formula1='"(All),Critical,High,Medium,Low"', allow_blank=False)
    for dv, cell in [(dv_scenario, "B3"), (dv_quadrant, "B4"), (dv_family, "B5"), (dv_urgency, "B6")]:
        ws.add_data_validation(dv)
        dv.add(ws[cell])

    quadrant_sel, family_sel, urgency_sel = "$B$4", "$B$5", "$B$6"

    cm_cat = cat_ref["col_map"]
    cat_first, cat_last, cat_sheet = cat_ref["first"], cat_ref["last"], cat_ref["sheet"]
    spend_letter = get_column_letter(cm_cat["annual_spend_inr_cr"])
    family_letter = get_column_letter(cm_cat["l1_family"])
    hhi_letter = get_column_letter(cm_cat["hhi"])
    catid_letter = get_column_letter(cm_cat["category_id"])
    catname_letter = get_column_letter(cm_cat["category_name"])

    quad_letter = get_column_letter(kraljic_ref["quad_col"])
    kr_first, kr_last = kraljic_ref["first"], kraljic_ref["last"]
    kr_catid_letter = get_column_letter(kraljic_ref["col_map"]["category_id"])

    # SUMPRODUCT filter mask: (($sel="(All)") + (range=$sel) > 0) — matches selection OR everything
    family_mask = f"(({family_sel}=\"(All)\")+('{cat_sheet}'!${family_letter}${cat_first}:${family_letter}${cat_last}={family_sel})>0)"
    quad_mask_on_kraljic = f"(({quadrant_sel}=\"(All)\")+('Kraljic'!${quad_letter}${kr_first}:${quad_letter}${kr_last}={quadrant_sel})>0)"

    # --- 12 KPI tiles ---
    kpi_row = 8
    ws.cell(row=kpi_row - 1, column=1, value="KPI Tiles (respond live to the dropdowns above)").font = Font(bold=True, size=12)
    kpi_defs = [
        ("Filtered categories", f"=SUMPRODUCT({family_mask}*1)"),
        ("Filtered annual spend (Cr)", f"=SUMPRODUCT({family_mask},'{cat_sheet}'!${spend_letter}${cat_first}:${spend_letter}${cat_last})"),
        ("Avg HHI (filtered)", f"=SUMPRODUCT({family_mask},'{cat_sheet}'!${hhi_letter}${cat_first}:${hhi_letter}${cat_last})/SUMPRODUCT({family_mask}*1)"),
        ("Categories in selected quadrant", f"=SUMPRODUCT({quad_mask_on_kraljic}*1)"),
        ("Total addressed spend (Cr)", f"='Contract Pipeline'!B{contract_ref['last']+2}"),
        ("Total expected savings (Cr)", f"='Contract Pipeline'!B{contract_ref['last']+3}"),
        ("Award optimiser saving (Cr)", "='Award Optimisation'!B" + str(results["award"]["baseline"].shape[0] + 5)),
        ("Compliance coverage %", f"={results['compliance']['coverage_pct']}"),
        ("Silent renewal risk contracts", f"={results['contracts']['n_silent_renewal_risk']}"),
        ("Categories over HHI threshold", f"=COUNTIF('{cat_sheet}'!${hhi_letter}${cat_first}:${hhi_letter}${cat_last},\">\"&{results['cfg']['spend_cube']['hhi']['high_risk_threshold']})"),
        ("Max category HHI", f"=MAX('{cat_sheet}'!${hhi_letter}${cat_first}:${hhi_letter}${cat_last})"),
        ("Borderline Kraljic categories", f"=COUNTIF('Kraljic'!{get_column_letter(kraljic_ref['border_col'])}{kr_first}:{get_column_letter(kraljic_ref['border_col'])}{kr_last},TRUE)"),
    ]
    tiles_per_row = 4
    tile_w, tile_h = 2, 3
    for i, (label, formula) in enumerate(kpi_defs):
        tr = kpi_row + (i // tiles_per_row) * tile_h
        tc = 1 + (i % tiles_per_row) * (tile_w + 1)
        ws.merge_cells(start_row=tr, start_column=tc, end_row=tr, end_column=tc + tile_w - 1)
        lbl = ws.cell(row=tr, column=tc, value=label)
        lbl.font = Font(bold=True, size=9)
        lbl.fill = PatternFill("solid", fgColor="F4F6F8")
        ws.merge_cells(start_row=tr + 1, start_column=tc, end_row=tr + 1, end_column=tc + tile_w - 1)
        val = ws.cell(row=tr + 1, column=tc, value=formula)
        val.font = Font(bold=True, size=16, color=EXCEL_CONVENTION["cross_sheet_link"])
        val.alignment = Alignment(horizontal="center")

    matrix_row = kpi_row + 3 * tile_h + 2

    # --- live top-10 ranked table (LARGE + INDEX/MATCH + ROW() tie-breaker) ---
    # Helper columns live on THIS sheet (Dashboard), each referencing Category Intelligence by
    # full cross-sheet address, so every formula below can stay same-sheet and simple.
    ws.cell(row=matrix_row - 1, column=1, value="Top 10 Categories by Annual Spend (filtered by L1 Family)").font = Font(bold=True, size=12)
    _header_row(ws, matrix_row, 1, ["Rank", "Category", "Name", "Annual Spend (Cr)"])

    helper_col = 30  # far to the right of every chart anchor, so no chart ever sits over these
    tiebreak_letter = get_column_letter(helper_col)
    masked_key_col = helper_col + 1
    masked_letter = get_column_letter(masked_key_col)
    catid_helper_col = helper_col + 2
    catname_helper_col = helper_col + 3
    spend_helper_col = helper_col + 4

    ws.cell(row=matrix_row, column=helper_col, value="tiebreak_key").font = FONT_HEADER
    ws.cell(row=matrix_row, column=masked_key_col, value="masked_key").font = FONT_HEADER
    ws.cell(row=matrix_row, column=catid_helper_col, value="category_id").font = FONT_HEADER
    ws.cell(row=matrix_row, column=catname_helper_col, value="category_name").font = FONT_HEADER
    ws.cell(row=matrix_row, column=spend_helper_col, value="annual_spend_inr_cr").font = FONT_HEADER

    n_cats = cat_last - cat_first + 1
    for offset in range(n_cats):
        src_row = cat_first + offset
        dst_row = matrix_row + 1 + offset
        # tie-break: spend value + a tiny row-based offset so LARGE never hits an exact duplicate
        tie_f = f"='{cat_sheet}'!{spend_letter}{src_row}+ROW()/10000000"
        ws.cell(row=dst_row, column=helper_col, value=tie_f).font = FONT_FORMULA
        row_mask = f"(({family_sel}=\"(All)\")+('{cat_sheet}'!${family_letter}{src_row}={family_sel})>0)"
        mask_f = f"=IF({row_mask},{tiebreak_letter}{dst_row},-1)"
        ws.cell(row=dst_row, column=masked_key_col, value=mask_f).font = FONT_FORMULA
        ws.cell(row=dst_row, column=catid_helper_col, value=f"='{cat_sheet}'!{catid_letter}{src_row}").font = FONT_LINK
        ws.cell(row=dst_row, column=catname_helper_col, value=f"='{cat_sheet}'!{catname_letter}{src_row}").font = FONT_LINK
        ws.cell(row=dst_row, column=spend_helper_col, value=f"='{cat_sheet}'!{spend_letter}{src_row}").font = FONT_LINK

    helper_first, helper_last = matrix_row + 1, matrix_row + n_cats
    for k in range(1, 11):
        row_idx = matrix_row + k
        ws.cell(row=row_idx, column=1, value=k)
        match_f = (f"MATCH(LARGE(${masked_letter}${helper_first}:${masked_letter}${helper_last},{k}),"
                   f"${masked_letter}${helper_first}:${masked_letter}${helper_last},0)")
        catid_letter_h = get_column_letter(catid_helper_col)
        catname_letter_h = get_column_letter(catname_helper_col)
        spend_letter_h = get_column_letter(spend_helper_col)
        ws.cell(row=row_idx, column=2, value=f"=INDEX(${catid_letter_h}${helper_first}:${catid_letter_h}${helper_last},{match_f})").font = FONT_FORMULA
        ws.cell(row=row_idx, column=3, value=f"=INDEX(${catname_letter_h}${helper_first}:${catname_letter_h}${helper_last},{match_f})").font = FONT_FORMULA
        ws.cell(row=row_idx, column=4, value=f"=INDEX(${spend_letter_h}${helper_first}:${spend_letter_h}${helper_last},{match_f})").font = FONT_FORMULA

    # --- quadrant x urgency matrix ---
    qu_row = matrix_row + 13
    ws.cell(row=qu_row - 1, column=1, value="Quadrant x Urgency Matrix (contract count)").font = Font(bold=True, size=12)
    quadrants = ["Strategic", "Leverage", "Bottleneck", "Non-critical"]
    urgencies = ["Critical", "High", "Medium", "Low"]
    ws.cell(row=qu_row, column=1, value="Quadrant \\ Urgency")
    for j, u in enumerate(urgencies):
        ws.cell(row=qu_row, column=2 + j, value=u).font = FONT_HEADER
        ws.cell(row=qu_row, column=2 + j).fill = FILL_HEADER

    cm_ct = contract_ref["col_map"]
    ct_first, ct_last, ct_sheet = contract_ref["first"], contract_ref["last"], contract_ref["sheet"]
    ct_quad_letter = get_column_letter(cm_ct["quadrant"])
    ct_urg_letter = get_column_letter(cm_ct["urgency"])
    for i, q in enumerate(quadrants):
        row_idx = qu_row + 1 + i
        ws.cell(row=row_idx, column=1, value=q)
        for j, u in enumerate(urgencies):
            f = (f"=SUMPRODUCT(('{ct_sheet}'!${ct_quad_letter}${ct_first}:${ct_quad_letter}${ct_last}=\"{q}\")*"
                 f"('{ct_sheet}'!${ct_urg_letter}${ct_first}:${ct_urg_letter}${ct_last}=\"{u}\"))")
            ws.cell(row=row_idx, column=2 + j, value=f).font = FONT_FORMULA

    # --- dynamic alerts panel ---
    alerts_row = qu_row + 7
    ws.cell(row=alerts_row - 1, column=1, value="Alerts").font = Font(bold=True, size=12)
    alerts = [
        (f"=\"⚠ \"&COUNTIF('{cat_sheet}'!${hhi_letter}${cat_first}:${hhi_letter}${cat_last},\">\"&{results['cfg']['spend_cube']['hhi']['high_risk_threshold']})&\" categories exceed the HHI risk threshold\""),
        (f"=\"⚠ \"&{results['contracts']['n_silent_renewal_risk']}&\" contracts have silent renewal risk\""),
        (f"=\"⚠ \"&{results['award']['n_cost_of_compliance_categories']}&\" categories show a cost of compliance (negative saving)\""),
    ]
    for i, f in enumerate(alerts):
        ws.cell(row=alerts_row + i, column=1, value=f).font = Font(color=EXCEL_CONVENTION["formula"], bold=True)

    # --- 6 native charts ---
    # Two anchor columns (F, S — 13 columns apart) and three anchor rows spaced 18 rows apart:
    # LibreOffice rewrites chart geometry to its own 7.5cm default on a non-Excel round-trip,
    # so anything tighter than that would overlap after this workbook gets recalculated headlessly.
    CHART_W, CHART_H = 16, 9  # cm
    col_a, col_b = "F", "S"
    row_1, row_2, row_3 = kpi_row, kpi_row + 18, kpi_row + 36

    def _place(chart, anchor):
        chart.width, chart.height = CHART_W, CHART_H
        chart.visible_cells_only = False
        ws.add_chart(chart, anchor)

    c1 = BarChart(); c1.title = "Top 10 Category Spend"
    data1 = Reference(ws, min_col=4, min_row=matrix_row, max_row=matrix_row + 10)
    cats1 = Reference(ws, min_col=2, min_row=matrix_row + 1, max_row=matrix_row + 10)
    c1.add_data(data1, titles_from_data=True); c1.set_categories(cats1)
    _place(c1, f"{col_a}{row_1}")

    c2 = PieChart(); c2.title = "Contracts by Urgency"
    urg_counts_row = qu_row + 6
    ws.cell(row=urg_counts_row, column=1, value="(chart source) urgency totals")
    for j, u in enumerate(urgencies):
        ws.cell(row=urg_counts_row, column=2 + j, value=f"=SUM({get_column_letter(2+j)}{qu_row+1}:{get_column_letter(2+j)}{qu_row+4})")
    data2 = Reference(ws, min_col=2, max_col=5, min_row=urg_counts_row)
    c2.add_data(data2, titles_from_data=False, from_rows=True)
    c2.set_categories(Reference(ws, min_col=2, max_col=5, min_row=qu_row))
    c2.series[0].tx = SeriesLabel(v="Contract count")  # explicit title: titles_from_data=False
    # above would otherwise misread the first data POINT as the title on a single-row series
    _place(c2, f"{col_a}{row_2}")

    c3 = BarChart(); c3.title = "HHI Distribution"
    data3 = Reference(wb[cat_sheet], min_col=cm_cat["hhi"], min_row=cat_first - 1, max_row=cat_last)
    c3.add_data(data3, titles_from_data=True)
    _place(c3, f"{col_a}{row_3}")

    c4 = ScatterChart(); c4.title = "Kraljic Matrix (live)"
    xk = Reference(wb["Kraljic"], min_col=kraljic_ref["sr_col"], min_row=kraljic_ref["first"], max_row=kraljic_ref["last"])
    yk = Reference(wb["Kraljic"], min_col=kraljic_ref["pi_col"], min_row=kraljic_ref["first"], max_row=kraljic_ref["last"])
    sk = Series(yk, xk, title="Categories")
    sk.marker = Marker(symbol="diamond", size=6)
    sk.marker.graphicalProperties.solidFill = "0B3D5C"
    sk.graphicalProperties.line.noFill = True
    c4.series.append(sk)
    _place(c4, f"{col_b}{row_1}")

    c5 = LineChart(); c5.title = "Cost-of-De-Risking Frontier"
    frontier_ws = wb["Award Optimisation"]
    frontier_data_start_row = results["award"]["baseline"].shape[0] + 9
    n_frontier = len(results["award"]["portfolio_frontier"])
    data5 = Reference(frontier_ws, min_col=2, min_row=frontier_data_start_row - 1, max_row=frontier_data_start_row - 1 + n_frontier)
    c5.add_data(data5, titles_from_data=True)
    _place(c5, f"{col_b}{row_2}")

    c6 = BarChart(); c6.title = "Compliance Leakage by Rule"
    comp_ws = wb["Compliance"]
    data6 = Reference(comp_ws, min_col=5, min_row=3, max_row=8)
    c6.add_data(data6, titles_from_data=True)
    _place(c6, f"{col_b}{row_3}")

    for col in "ABCDE":
        ws.column_dimensions[col].width = 16
    ws.sheet_view.showGridLines = False
    _print_setup(ws, f"A1:AC{row_3 + 20}")


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def build_workbook(results: dict, out_path: Path) -> Path:
    wb = Workbook()
    wb.remove(wb.active)

    build_readme_sheet(wb, results)
    cat_ref = build_category_intelligence_sheet(wb, results)
    kraljic_ref = build_kraljic_sheet(wb, results, cat_ref)
    contract_ref = build_contract_pipeline_sheet(wb, results)
    build_award_optimisation_sheet(wb, results)
    build_compliance_sheet(wb, results)
    build_leverage_sheet(wb, results)
    build_pvm_sheet(wb, results)
    build_data_dictionary_sheet(wb)
    build_executive_summary_sheet(wb, results, cat_ref, kraljic_ref)
    build_savings_model_sheet(wb, results, contract_ref)
    build_dashboard_sheet(wb, results, cat_ref, kraljic_ref, contract_ref)

    order = ["Read Me & Assumptions", "Executive Summary", "Savings Model", "Category Intelligence",
             "Kraljic", "Supplier Leverage", "Contract Pipeline", "Award Optimisation", "Compliance",
             "Price-Volume-Mix", "Data Dictionary", "Dashboard"]
    wb._sheets = [wb[name] for name in order]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    return out_path
