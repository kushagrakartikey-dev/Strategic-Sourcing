"""Shared pytest fixtures — the pipeline is expensive (MILP solves, 40k PO
lines), so everything session-scoped is computed exactly once per test run.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.shared.config import clear_cache, load_config
from src.shared.validation import ValidationRegister
from src.sourcing import award_optimizer as ao
from src.sourcing import contracts as ct
from src.sourcing import kraljic as kj
from src.sourcing import negotiation as ng
from src.sourcing import spend_cube as sc
from src.sourcing.data_generator import generate_all


@pytest.fixture(scope="session")
def cfg():
    clear_cache()
    return load_config()


@pytest.fixture(scope="session")
def generated(cfg):
    return generate_all(cfg, seed=cfg["meta"]["random_seed"])


@pytest.fixture(scope="session")
def cube(generated):
    return sc.build_cube(generated.po_lines, generated.categories, generated.suppliers)


@pytest.fixture(scope="session")
def period_masks(cube):
    months_sorted = cube["fiscal_month"].sort_values().unique()
    mid = len(months_sorted) // 2
    p0 = cube["fiscal_month"] < months_sorted[mid]
    return p0, ~p0


@pytest.fixture()
def register():
    """Function-scoped: each test gets an isolated, freshly-reset register."""
    return ValidationRegister()


@pytest.fixture(scope="session")
def hhi_df(cube, cfg):
    reg = ValidationRegister()
    return sc.compute_hhi(cube, cfg, reg)


@pytest.fixture(scope="session")
def tail_df(cube, cfg):
    return sc.compute_tail_spend(cube, cfg)


@pytest.fixture(scope="session")
def kraljic_result(generated, hhi_df, cfg):
    reg = ValidationRegister()
    return kj.run_kraljic(generated.categories, hhi_df, cfg, reg)


@pytest.fixture(scope="session")
def negotiation_df(cube, generated, kraljic_result, period_masks, cfg):
    reg = ValidationRegister()
    p0, p1 = period_masks
    return ng.run_negotiation(cube, generated.supplier_category, generated.suppliers,
                               generated.categories, kraljic_result["classified"], p0, p1, cfg, reg)


@pytest.fixture(scope="session")
def contracts_result(cube, generated, kraljic_result, negotiation_df, cfg):
    reg = ValidationRegister()
    return ct.run_contracts(cube, generated.contracts, generated.category_price_index,
                             kraljic_result["classified"], negotiation_df, cfg, reg)


@pytest.fixture(scope="session")
def award_result(cube, generated, kraljic_result, cfg):
    reg = ValidationRegister()
    return ao.run_award_optimizer(cube, generated.supplier_category, kraljic_result["classified"],
                                   generated.suppliers, generated.categories, cfg, reg)


@pytest.fixture(scope="session")
def full_pipeline_results(cfg):
    """The one full, real pipeline run (same path run_demo.py takes), session-scoped."""
    from src.sourcing.pipeline import run_pipeline
    return run_pipeline(regenerate=True, config=cfg)


@pytest.fixture(scope="session")
def workbook_path(full_pipeline_results, tmp_path_factory):
    from src.sourcing.excel_report import build_workbook
    out_dir = tmp_path_factory.mktemp("excel")
    return build_workbook(full_pipeline_results, out_dir / "test_workbook.xlsx")


@pytest.fixture(scope="session")
def workbook(workbook_path):
    import openpyxl
    return openpyxl.load_workbook(workbook_path, data_only=False)
