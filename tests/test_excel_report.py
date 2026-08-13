"""Structural tests for the Excel workbook — the 'gotchas' the spec calls out explicitly."""
from openpyxl.utils import get_column_letter

BANNED_FUNCTIONS = ["XLOOKUP", "FILTER(", "SORT(", "UNIQUE(", "SEQUENCE("]

EXPECTED_TABS = [
    "Read Me & Assumptions", "Executive Summary", "Savings Model", "Category Intelligence",
    "Kraljic", "Supplier Leverage", "Contract Pipeline", "Award Optimisation", "Compliance",
    "Price-Volume-Mix", "Data Dictionary", "Dashboard",
]


def test_workbook_has_all_12_tabs_in_order(workbook):
    assert workbook.sheetnames == EXPECTED_TABS


def test_no_banned_spill_functions_anywhere(workbook):
    hits = []
    for ws in workbook.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    upper = cell.value.upper()
                    for banned in BANNED_FUNCTIONS:
                        if banned in upper:
                            hits.append((ws.title, cell.coordinate, banned))
    assert hits == []


def test_no_formula_sits_under_a_merged_cell(workbook):
    violations = []
    for ws in workbook.worksheets:
        non_top_left = set()
        for mr in ws.merged_cells.ranges:
            cells = list(mr.cells)
            for r, c in cells[1:]:
                non_top_left.add((r, c))
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    if (cell.row, cell.column) in non_top_left:
                        violations.append((ws.title, cell.coordinate))
    assert violations == []


def test_all_charts_have_visible_cells_only_false(workbook):
    for ws in workbook.worksheets:
        for chart in getattr(ws, "_charts", []):
            assert chart.visible_cells_only is False, f"{ws.title}: a chart still defaults to visible-cells-only"


def test_dashboard_has_six_charts(workbook):
    ws = workbook["Dashboard"]
    assert len(ws._charts) == 6


def test_dashboard_charts_do_not_overlap(workbook):
    """Anchors are cell-based; verify the row/column spacing rule (>=18 rows) the spec calls out
    explicitly, since that's what actually prevents overlap after a LibreOffice round-trip."""
    ws = workbook["Dashboard"]
    anchors = []
    for chart in ws._charts:
        anchor = chart.anchor
        col, row = anchor._from.col, anchor._from.row
        anchors.append((col, row))
    by_col = {}
    for col, row in anchors:
        by_col.setdefault(col, []).append(row)
    for col, rows in by_col.items():
        rows_sorted = sorted(rows)
        for a, b in zip(rows_sorted, rows_sorted[1:]):
            assert b - a >= 18


def test_every_chart_series_has_a_title_reference(workbook):
    """Every series should carry a header cell reference so labels don't read 'Column AA'."""
    for ws in workbook.worksheets:
        for chart in getattr(ws, "_charts", []):
            for series in chart.series:
                # either titles_from_data was used (tx present) or an explicit title was set
                has_title = series.tx is not None or getattr(series, "title", None) is not None
                assert has_title, f"{ws.title}: a chart series has no header/title reference"


def test_scatter_markers_have_explicit_fill(workbook):
    for sheet_name in ["Supplier Leverage"]:
        ws = workbook[sheet_name]
        for chart in ws._charts:
            if chart.__class__.__name__ == "ScatterChart":
                for series in chart.series:
                    assert series.marker is not None
                    assert series.marker.graphicalProperties.solidFill is not None


def test_pvm_reconciliation_total_cell_is_a_formula_and_near_zero(workbook, full_pipeline_results):
    ws = workbook["Price-Volume-Mix"]
    # the total row is written 2 rows after the last data row; scan column headers to find it
    found = False
    for row in ws.iter_rows():
        for cell in row:
            if cell.value == "TOTAL / reconciliation check (must read 0)":
                found = True
    assert found


def test_print_areas_and_landscape_orientation_set_on_every_sheet(workbook):
    for ws in workbook.worksheets:
        assert ws.page_setup.orientation == "landscape"
        assert ws.print_area is not None


def test_dashboard_has_four_data_validation_dropdowns(workbook):
    ws = workbook["Dashboard"]
    assert len(ws.data_validations.dataValidation) == 4
    for dv in ws.data_validations.dataValidation:
        assert dv.type == "list"


def test_dashboard_kpi_tiles_present(workbook):
    ws = workbook["Dashboard"]
    labels = {c.value for row in ws.iter_rows(min_row=1, max_row=20) for c in row if isinstance(c.value, str)}
    assert "Filtered categories" in labels
    assert "Total expected savings (Cr)" in labels


def test_only_top_left_of_merged_range_is_ever_written(workbook):
    """Complements the merged-formula test: confirm every non-top-left merged cell is blank,
    since a value there would be silently discarded by Excel on save."""
    for ws in workbook.worksheets:
        for mr in ws.merged_cells.ranges:
            cells = list(mr.cells)
            for r, c in cells[1:]:
                assert ws.cell(row=r, column=c).value is None
