import json
import os
import tempfile
import unittest

from core import confirm_state
from core.spread_direction import calc_sds
import scanner


def make_point(
    ts,
    *,
    funding_b,
    funding_bn,
    oi_b,
    oi_bn,
    mid_b,
    mid_bn,
    volume,
    index_b,
    index_bn,
):
    spread = (mid_b - mid_bn) / ((mid_b + mid_bn) / 2)
    return {
        "ts": ts,
        "funding_b": funding_b,
        "funding_bn": funding_bn,
        "oi_b": oi_b,
        "oi_bn": oi_bn,
        "bybit_mid": mid_b,
        "binance_mid": mid_bn,
        "bybit_ask": mid_b,
        "binance_bid": mid_bn,
        "volume": volume,
        "volume_b": volume,
        "volume_bn": volume,
        "index_b": index_b,
        "index_bn": index_bn,
        "spread": spread,
    }


class ConfirmStateTests(unittest.TestCase):
    def setUp(self):
        confirm_state.STATE.clear()

    def test_expand_confirms_after_count_and_duration(self):
        symbol = "TEST"
        for t in (0, 10, 20):
            st = confirm_state.update_confirm(symbol, "EXPAND", t)
            self.assertIsNone(st["confirmed"])

        st = confirm_state.update_confirm(symbol, "EXPAND", 61)
        self.assertEqual(st["confirmed"], "EXPAND_CONFIRMED")

    def test_neutral_clears_confirmed(self):
        symbol = "TEST"
        for t in (0, 10, 20):
            confirm_state.update_confirm(symbol, "EXPAND", t)
        confirm_state.update_confirm(symbol, "EXPAND", 61)

        st = confirm_state.update_confirm(symbol, "NEUTRAL", 62)
        self.assertIsNone(st["confirmed"])
        self.assertEqual(st["expand_count"], 0)
        self.assertEqual(st["converge_count"], 0)

    def test_converge_confirms_without_expand(self):
        symbol = "TEST"
        for t in (0, 10, 20):
            st = confirm_state.update_confirm(symbol, "CONVERGE", t)
            self.assertIsNone(st["confirmed"])

        st = confirm_state.update_confirm(symbol, "CONVERGE", 31)
        self.assertEqual(st["confirmed"], "CONVERGE_CONFIRMED")

    def test_opposite_state_clears_confirmed(self):
        symbol = "TEST"
        for t in (0, 10, 20):
            confirm_state.update_confirm(symbol, "CONVERGE", t)
        confirm_state.update_confirm(symbol, "CONVERGE", 31)

        st = confirm_state.update_confirm(symbol, "EXPAND", 40)
        self.assertIsNone(st["confirmed"])


class SpreadDirectionTests(unittest.TestCase):
    def test_basis_uses_exchange_index_prices(self):
        prev = make_point(
            0,
            funding_b=0.01,
            funding_bn=0.01,
            oi_b=100,
            oi_bn=100,
            mid_b=100,
            mid_bn=100,
            volume=1000,
            index_b=100,
            index_bn=100,
        )
        current_pos = make_point(
            1,
            funding_b=0.01,
            funding_bn=0.01,
            oi_b=101,
            oi_bn=100,
            mid_b=100,
            mid_bn=100,
            volume=1000,
            index_b=99,
            index_bn=100,
        )
        current_neg = make_point(
            1,
            funding_b=0.01,
            funding_bn=0.01,
            oi_b=101,
            oi_bn=100,
            mid_b=100,
            mid_bn=100,
            volume=1000,
            index_b=101,
            index_bn=100,
        )

        sds_pos, _ = calc_sds(current_pos, prev)
        sds_neg, _ = calc_sds(current_neg, prev)

        self.assertGreater(sds_pos, sds_neg)

    def test_funding_trend_is_symmetric(self):
        prev = make_point(
            0,
            funding_b=0.01,
            funding_bn=0.02,
            oi_b=100,
            oi_bn=100,
            mid_b=100,
            mid_bn=100,
            volume=1000,
            index_b=100,
            index_bn=100,
        )
        current = make_point(
            1,
            funding_b=0.0,
            funding_bn=0.02,
            oi_b=100,
            oi_bn=100,
            mid_b=100,
            mid_bn=100,
            volume=1000,
            index_b=100,
            index_bn=100,
        )

        sds, _ = calc_sds(current, prev)
        self.assertGreater(sds, 0)


class ScannerUtilsTests(unittest.TestCase):
    def setUp(self):
        scanner.STATE.clear()
        scanner.DIVERGE_STATE.clear()
        scanner.SDS_STATE.clear()

    def test_calc_book_quality_handles_invalid(self):
        self.assertEqual(scanner.calc_book_quality(0.0), 0.0)
        self.assertEqual(scanner.calc_book_quality(-0.1), 0.0)

    def test_calc_book_quality_caps(self):
        self.assertEqual(scanner.calc_book_quality(1e-8), 6.0)
        self.assertAlmostEqual(scanner.calc_book_quality(1e-2), 2.0, places=6)

    def test_atomic_write_json(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "out.json")
            data = {"a": 1, "b": "x"}
            scanner.atomic_write_json(path, data)
            with open(path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            self.assertEqual(loaded, data)

    def test_cleanup_states(self):
        scanner.STATE["A"] = {}
        scanner.STATE["B"] = {}
        scanner.DIVERGE_STATE["A"] = {}
        scanner.DIVERGE_STATE["C"] = {}
        scanner.SDS_STATE["A"] = 0.1
        scanner.SDS_STATE["C"] = 0.2
        scanner.cleanup_states({"A"})
        self.assertEqual(set(scanner.STATE.keys()), {"A"})
        self.assertEqual(set(scanner.DIVERGE_STATE.keys()), {"A"})
        self.assertEqual(set(scanner.SDS_STATE.keys()), {"A"})

    def test_smooth_sds(self):
        s1 = scanner.smooth_sds("X", 1.0, alpha=0.2)
        s2 = scanner.smooth_sds("X", -1.0, alpha=0.2)
        self.assertAlmostEqual(s1, 1.0, places=6)
        self.assertAlmostEqual(s2, 0.6, places=6)


if __name__ == "__main__":
    unittest.main()
