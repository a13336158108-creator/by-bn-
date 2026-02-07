import unittest

from core import confirm_state
from core.spread_direction import calc_sds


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


if __name__ == "__main__":
    unittest.main()
