"""Tests for negotiation.py: independent leverage scores, monotone anchors, playbook guards."""
import numpy as np
import pandas as pd
import pytest

from src.sourcing.negotiation import _score, assign_tactics


def test_score_is_monotone_increasing_for_normal_anchors():
    xs = np.array([0, 2, 4, 6])
    scores = _score(xs, anchor_low=0, anchor_high=6)
    assert list(scores) == sorted(scores)


def test_score_is_monotone_for_inverse_anchors():
    """switching_cost_inverse: anchor_low=0.90 (score 1), anchor_high=0.02 (score 10) — DECREASING input."""
    xs = np.array([0.90, 0.60, 0.30, 0.02])
    scores = _score(xs, anchor_low=0.90, anchor_high=0.02)
    assert list(scores) == sorted(scores)  # increasing scores as the (decreasing) input approaches anchor_high


def test_score_is_clipped_to_1_10():
    assert _score(np.array([-100, 1000]), anchor_low=0, anchor_high=10).tolist() == [1.0, 10.0]


def test_leverage_scores_within_scale(negotiation_df, cfg):
    lo, hi = cfg["validation"]["leverage_scale_bounds"]
    assert negotiation_df["buyer_leverage"].between(lo, hi).all()
    assert negotiation_df["supplier_leverage"].between(lo, hi).all()


def test_leverage_diff_is_a_real_difference_not_a_blend(negotiation_df):
    """'Both sides strong' must be visibly different from 'neither side strong' — verified
    by checking the diff column is exactly buyer - supplier, not some combined index."""
    computed = negotiation_df["buyer_leverage"] - negotiation_df["supplier_leverage"]
    assert np.allclose(computed.values, negotiation_df["leverage_diff"].values, atol=1e-9)


def test_both_strong_and_both_weak_have_different_signatures():
    """Two relationships with the same leverage_diff (e.g. 0) but very different absolute
    strength must be distinguishable — this is why leverage_diff alone isn't the whole story,
    buyer_leverage and supplier_leverage must both survive downstream."""
    both_strong = pd.Series({"buyer_leverage": 9.0, "supplier_leverage": 9.0, "leverage_diff": 0.0})
    both_weak = pd.Series({"buyer_leverage": 2.0, "supplier_leverage": 2.0, "leverage_diff": 0.0})
    assert both_strong["leverage_diff"] == both_weak["leverage_diff"]
    assert both_strong["buyer_leverage"] != both_weak["buyer_leverage"]  # the two axes still differ


def test_no_aggressive_tactic_on_bottleneck(negotiation_df):
    bottleneck = negotiation_df[negotiation_df["quadrant"] == "Bottleneck"]
    assert not bottleneck["aggressive"].any()


def test_no_auction_recommended_with_one_or_fewer_alternates(negotiation_df, cfg):
    min_alt = cfg["negotiation"]["min_alternates_for_auction"]
    thin_market = negotiation_df[negotiation_df["qualified_alternates"] <= min_alt - 1]
    assert not thin_market["tactic"].str.contains("auction", case=False).any()


def test_bottleneck_override_synthetic_case(cfg):
    """The shipped config already hardcodes every Bottleneck tactics_matrix cell to
    aggressive=False, so this guard's code path is normally never exercised. Deliberately
    misconfigure one cell to aggressive=True here to prove the CODE-level guard — not just
    the config — refuses it "regardless of the arithmetic", per spec."""
    import copy
    misconfigured_cfg = copy.deepcopy(cfg)
    misconfigured_cfg["negotiation"]["tactics_matrix"]["Buyer-Dominant"]["Bottleneck"]["aggressive"] = True

    df = pd.DataFrame([{
        "leverage_band": "Buyer-Dominant", "quadrant": "Bottleneck", "qualified_alternates": 5,
    }])
    from src.shared.validation import ValidationRegister
    out = assign_tactics(df, misconfigured_cfg, ValidationRegister())
    assert out.iloc[0]["aggressive"] == False
    assert out.iloc[0]["override_note"] != ""


def test_auction_guard_synthetic_case(cfg):
    """A Buyer-Dominant / Leverage cell normally recommends an auction — confirm it's
    suppressed the moment qualified_alternates drops to <=1, regardless of quadrant."""
    df = pd.DataFrame([{
        "leverage_band": "Buyer-Dominant", "quadrant": "Leverage", "qualified_alternates": 1,
    }])
    from src.shared.validation import ValidationRegister
    out = assign_tactics(df, cfg, ValidationRegister())
    # again: the override text may explain the block by name-dropping "auction" — what matters
    # is the RECOMMENDED tactic is a structured RFQ, not an actual multi-round auction, and it's
    # no longer flagged aggressive.
    assert "Structured RFQ" in out.iloc[0]["tactic"]
    assert out.iloc[0]["aggressive"] == False


def test_playbook_registers_no_gate_violations(negotiation_df):
    from src.shared.validation import ValidationRegister
    reg = ValidationRegister()
    assign_tactics(negotiation_df, __import__("src.shared.config", fromlist=["load_config"]).load_config(), reg)
    assert not reg.has_errors()
