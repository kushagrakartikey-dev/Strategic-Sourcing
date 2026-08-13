"""Shared visual theme for Plotly figures, the Dash app, and the HTML report."""
from __future__ import annotations

from src.shared.config import load_config

_cfg = load_config()["theme"]

COLORS: dict[str, str] = _cfg["colors"]
QUADRANT_COLORS: dict[str, str] = _cfg["quadrant_colors"]
FONT_FAMILY: str = _cfg["font_family"]
EXCEL_CONVENTION: dict[str, str] = _cfg["excel_convention"]

PLOTLY_LAYOUT_DEFAULTS = dict(
    font=dict(family=FONT_FAMILY, color=COLORS["primary"], size=12),
    paper_bgcolor=COLORS["background"],
    plot_bgcolor=COLORS["surface"],
    colorway=[
        COLORS["primary"], COLORS["secondary"], COLORS["accent"],
        COLORS["success"], COLORS["risk"], COLORS["neutral"],
    ],
    margin=dict(l=60, r=30, t=60, b=50),
)


def apply_theme(fig):
    """Apply the shared layout defaults to a Plotly figure in place, return it."""
    fig.update_layout(**PLOTLY_LAYOUT_DEFAULTS)
    return fig
