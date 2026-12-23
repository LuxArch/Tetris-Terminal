"""Regression tests for the calibration plausibility gate (groundcal).

Uses the REAL numbers captured in game_debug.log / ground_calib.json.

The stale-cache bug: one run measured bh_span=246.65 -> bh=8.51 -> 9 (about
half the real ~17.9px cell) and CACHED it; every later run reused the bad bh
and the ground rendered at half height. The gate must (a) reject that cache on
load and (b) refuse to save an implausible calibration.
"""
import json
import os

import groundcal as gc

# Logged from game_debug.log:
#   bad  (line 135): bw_span=163.38 bh_span=246.65 -> bw=18.15->18 bh=8.51->9
#   good (lines 20-49): bh_span 456-776 -> bh 15-16, bw ~19.4, bh0 ~17.9


def test_sane_rejects_bad_cached_bh():
    # The cached solve: bh=9.0 against bh0=17.9 is ~half -> rejected.
    ok, why = gc._sane(18.0, 9.0, 16.55, 17.9, 246.65, 30)
    assert not ok
    assert "bh" in why


def test_sane_accepts_healthy_calibration():
    # Healthy logged run: bw~19.4 bh~16 against bw0=17.5 bh0=17.9, span_y ok.
    ok, why = gc._sane(19.38, 16.0, 17.5, 17.9, 496.0, 30)
    assert ok, why


def test_sane_span_y_gate():
    # bh_span=246.65 across (30-1)*17.9=519.9 is far outside +/-25%.
    ok, why = gc._sane(19.38, 16.0, 17.5, 17.9, 246.65, 30)
    assert not ok
    assert "span_y" in why


def test_load_calib_rejects_stale_cache():
    # Write the exact bad cache, load with the current estimate -> rejected.
    bad = {
        "mode": "auto", "ox": 119.53456437329048, "oy": 114.31113960994242,
        "bw": 18.0, "bh": 9.0, "sig": [993, 537, 120, 30, 96, 96],
        "raw": {"bw_span": 163.3842107075228, "bh_span": 246.64817013926375,
                "bw_width": 18.0, "bh_height": 9.0,
                "ox": 119.53456437329048, "oy": 114.31113960994242,
                "round_tol": 1.0, "bw0": 16.55, "bh0": 17.9},
    }
    orig = gc.CALIB_FILE
    gc.CALIB_FILE = os.path.join(os.path.dirname(orig), "_test_calib_bad.json")
    try:
        with open(gc.CALIB_FILE, "w", encoding="utf-8") as f:
            json.dump(bad, f)
        # est = the (bw0, bh0) recorded in the bad cache's own raw.
        assert gc.load_calib((16.55, 17.9), None, 30) is None
    finally:
        if os.path.exists(gc.CALIB_FILE):
            os.remove(gc.CALIB_FILE)
        gc.CALIB_FILE = orig


def test_save_calib_refuses_implausible():
    # A calibration that fails the gate is never written to disk.
    bad = gc.Calib("auto", 119.53, 114.31, 18.0, 9.0, [1, 2, 3, 4, 5, 6],
                   {"bh_span": 246.65, "bw0": 16.55, "bh0": 17.9})
    orig = gc.CALIB_FILE
    gc.CALIB_FILE = os.path.join(os.path.dirname(orig), "_test_calib_save.json")
    try:
        assert gc.save_calib(bad, (16.55, 17.9), None, 30) is False
        assert not os.path.exists(gc.CALIB_FILE)
    finally:
        if os.path.exists(gc.CALIB_FILE):
            os.remove(gc.CALIB_FILE)
        gc.CALIB_FILE = orig


def test_save_calib_accepts_plausible():
    # A plausible calibration IS written.
    good = gc.Calib("auto", 8.0, 0.0, 19.0, 16.0, [1, 2, 3, 4, 5, 6],
                    {"bh_span": 464.0, "bw0": 17.5, "bh0": 17.9})
    orig = gc.CALIB_FILE
    gc.CALIB_FILE = os.path.join(os.path.dirname(orig), "_test_calib_ok.json")
    try:
        assert gc.save_calib(good, (17.5, 17.9), None, 30) is True
        assert os.path.exists(gc.CALIB_FILE)
    finally:
        if os.path.exists(gc.CALIB_FILE):
            os.remove(gc.CALIB_FILE)
        gc.CALIB_FILE = orig


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print("All calibration tests passed.")