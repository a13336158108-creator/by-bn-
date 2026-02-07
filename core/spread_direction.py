SPREAD_SLOPE_EPS = 0.00005
REL_RET_EPS = 0.0002
FUNDING_GAP_EPS = 1e-6
FUNDING_TREND_EPS = 1e-6
OI_RET_EPS = 0.0005
BASIS_TREND_EPS = 1e-5
VOL_RET_EPS = 0.0005
STATE_THRESHOLD = 0.35


def _sign_with_eps(value, eps):
    if value > eps:
        return 1
    if value < -eps:
        return -1
    return 0


def calc_sds(x, p):
    dt = max(1, x["ts"] - p["ts"])
    slope = lambda a, b: (a - b) / dt

    spread_slope = slope(x["spread"], p["spread"])
    spread_momentum = _sign_with_eps(spread_slope, SPREAD_SLOPE_EPS)

    bybit_ret = (x["bybit_mid"] - p["bybit_mid"]) / p["bybit_mid"] if p["bybit_mid"] else 0.0
    binance_ret = (x["binance_mid"] - p["binance_mid"]) / p["binance_mid"] if p["binance_mid"] else 0.0
    rel_move = _sign_with_eps(bybit_ret - binance_ret, REL_RET_EPS)

    funding_gap = x["funding_b"] - x["funding_bn"]
    prev_funding_gap = p["funding_b"] - p["funding_bn"]
    funding_trend = slope(funding_gap, prev_funding_gap)
    if abs(funding_gap) <= FUNDING_GAP_EPS or abs(funding_trend) <= FUNDING_TREND_EPS:
        funding = 0
    elif funding_gap * funding_trend > 0:
        funding = 1
    else:
        funding = -1

    oi_b_ret = (x["oi_b"] - p["oi_b"]) / p["oi_b"] if p["oi_b"] else 0.0
    oi_bn_ret = (x["oi_bn"] - p["oi_bn"]) / p["oi_bn"] if p["oi_bn"] else 0.0
    oi = _sign_with_eps(oi_b_ret - oi_bn_ret, OI_RET_EPS)

    basis_gap = (x["bybit_mid"] - x["index_b"]) - (x["binance_mid"] - x["index_bn"])
    prev_basis_gap = (p["bybit_mid"] - p["index_b"]) - (p["binance_mid"] - p["index_bn"])
    basis_trend = slope(basis_gap, prev_basis_gap)
    basis = _sign_with_eps(basis_trend, BASIS_TREND_EPS)

    vol_b_ret = (x["volume_b"] - p["volume_b"]) / p["volume_b"] if p["volume_b"] else 0.0
    vol_bn_ret = (x["volume_bn"] - p["volume_bn"]) / p["volume_bn"] if p["volume_bn"] else 0.0
    if spread_slope > SPREAD_SLOPE_EPS and vol_b_ret > VOL_RET_EPS and vol_bn_ret > VOL_RET_EPS:
        volume = 1
    elif spread_slope < -SPREAD_SLOPE_EPS and vol_b_ret > VOL_RET_EPS and vol_bn_ret > VOL_RET_EPS:
        volume = -1
    else:
        volume = 0

    SDS = (
        0.25 * spread_momentum
        + 0.15 * rel_move
        + 0.2 * funding
        + 0.15 * oi
        + 0.15 * basis
        + 0.1 * volume
    )

    if SDS > STATE_THRESHOLD:
        state = "EXPAND"
    elif SDS < -STATE_THRESHOLD:
        state = "CONVERGE"
    else:
        state = "NEUTRAL"

    return SDS, state
