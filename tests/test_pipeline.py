"""End-to-end pipeline integration tests."""


def test_full_pipeline_runs_with_zero_errors(full_pipeline_results):
    summary = full_pipeline_results["register"].summary()
    assert summary["n_errors"] == 0
    assert summary["status"] == "PASS"


def test_full_pipeline_produces_all_expected_outputs(full_pipeline_results):
    for key in ["cube", "hhi", "pareto", "pvm", "tail", "compliance", "kraljic",
                "negotiation", "contracts", "award", "register"]:
        assert key in full_pipeline_results


def test_validation_report_is_written_to_disk(full_pipeline_results):
    from src.sourcing.pipeline import VALIDATION_REPORT_PATH
    assert VALIDATION_REPORT_PATH.exists()
    import json
    report = json.load(VALIDATION_REPORT_PATH.open())
    assert report["summary"]["status"] == "PASS"


def test_pipeline_is_deterministic_given_same_seed(cfg):
    from src.sourcing.pipeline import run_pipeline
    r1 = run_pipeline(regenerate=True, config=cfg)
    r2 = run_pipeline(regenerate=True, config=cfg)
    assert r1["hhi"]["hhi"].sum() == r2["hhi"]["hhi"].sum()
    assert r1["contracts"]["total_expected_savings_inr_cr"] == r2["contracts"]["total_expected_savings_inr_cr"]
