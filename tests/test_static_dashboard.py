"""Tests for the static, tab-based dashboard export (GitHub Pages source)."""
from src.sourcing.static_dashboard import build_dashboard


def test_static_dashboard_contains_all_five_tabs(full_pipeline_results):
    html = build_dashboard(full_pipeline_results)
    for tab_id in ["spend", "kraljic", "negotiation", "contracts", "optimiser"]:
        assert f'id="{tab_id}"' in html
        assert f"id=\"btn-{tab_id}\"" in html


def test_static_dashboard_is_self_contained_no_cdn(full_pipeline_results):
    """No <script src="..."> to an external host — plotly.js must be embedded inline.
    (The literal substring "cdn.plot.ly" legitimately appears deep inside plotly.js's own
    source as an unused default config value for an optional topojson feature we never use —
    that's not an external load, so it's not what this test checks.)"""
    html = build_dashboard(full_pipeline_results)
    assert '<script src="http' not in html
    assert "<script>" in html  # plotly.js embedded inline


def test_static_dashboard_discloses_synthetic_data(full_pipeline_results):
    html = build_dashboard(full_pipeline_results)
    assert "synthetic" in html.lower()


def test_static_dashboard_first_tab_active_by_default(full_pipeline_results):
    html = build_dashboard(full_pipeline_results)
    assert 'id="spend" class="tab-panel active"' in html
