"""Tests for the shared validation harness itself."""
from src.shared.validation import ValidationRegister


def test_register_starts_clean():
    reg = ValidationRegister()
    assert reg.summary()["n_errors"] == 0
    assert reg.summary()["n_warnings"] == 0
    assert reg.summary()["status"] == "PASS"


def test_error_flips_status_to_fail():
    reg = ValidationRegister()
    reg.error("GATE", "boom", "test")
    assert reg.summary()["status"] == "FAIL"
    assert reg.has_errors()


def test_warning_does_not_flip_status():
    reg = ValidationRegister()
    reg.warn("FINDING", "just fyi", "test")
    assert reg.summary()["status"] == "PASS"
    assert not reg.has_errors()
    assert len(reg.warnings) == 1


def test_check_records_only_on_failure():
    reg = ValidationRegister()
    reg.check(True, "GATE_A", "should not fire", "test")
    reg.check(False, "GATE_B", "should fire", "test")
    assert len(reg.errors) == 1
    assert reg.errors[0].gate == "GATE_B"


def test_check_respects_warn_level():
    reg = ValidationRegister()
    reg.check(False, "GATE", "warn not error", "test", level="WARN")
    assert reg.has_errors() is False
    assert len(reg.warnings) == 1


def test_reset_clears_accumulated_findings():
    reg = ValidationRegister()
    reg.error("GATE", "boom", "test")
    reg.warn("FINDING", "fyi", "test")
    reg.reset()
    assert reg.summary()["n_errors"] == 0
    assert reg.summary()["n_warnings"] == 0


def test_assert_close_uses_float_tolerance_not_bit_exact_equality():
    """A weighted sum of values all equal to 1.0 can return 0.9999999999999999
    in raw float arithmetic — the register must not flag that as an error."""
    reg = ValidationRegister()
    weighted_sum = 0.1 + 0.1 + 0.1 + 0.1 + 0.1 + 0.1 + 0.1 + 0.1 + 0.1 + 0.1  # famously != 1.0 exactly
    ok = reg.assert_close(weighted_sum, 1.0, "WEIGHTS_SUM", "weights must sum to 1", "test", tolerance=1e-6)
    assert ok is True
    assert not reg.has_errors()


def test_assert_close_still_catches_real_discrepancies():
    reg = ValidationRegister()
    ok = reg.assert_close(1.5, 1.0, "GATE", "should fail", "test", tolerance=1e-6)
    assert ok is False
    assert reg.has_errors()


def test_to_dict_round_trips_findings():
    reg = ValidationRegister()
    reg.error("GATE", "boom", "test", category_id="CAT001")
    d = reg.to_dict()
    assert d["summary"]["n_errors"] == 1
    assert d["findings"][0]["details"]["category_id"] == "CAT001"


def test_raise_if_errors_raises_only_on_error():
    reg = ValidationRegister()
    reg.warn("FINDING", "fyi", "test")
    reg.raise_if_errors()  # must not raise
    reg.error("GATE", "boom", "test")
    try:
        reg.raise_if_errors()
        assert False, "expected ValidationError"
    except Exception as e:
        assert "1 validation gate" in str(e)
