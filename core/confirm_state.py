STATE = {}

def update_confirm(symbol, raw_state, now):
    st = STATE.setdefault(symbol, {
        "expand_count": 0,
        "converge_count": 0,
        "expand_start": None,
        "converge_start": None,
        "confirmed": None
    })

    if raw_state == "EXPAND":
        st["expand_count"] += 1
        st["converge_count"] = 0
        st["converge_start"] = None
        if st["confirmed"] == "CONVERGE_CONFIRMED":
            st["confirmed"] = None
        if st["expand_start"] is None:
            st["expand_start"] = now

        if st["expand_count"] >= 3 and now - st["expand_start"] >= 60:
            st["confirmed"] = "EXPAND_CONFIRMED"

    elif raw_state == "CONVERGE":
        st["converge_count"] += 1
        st["expand_count"] = 0
        st["expand_start"] = None
        if st["confirmed"] == "EXPAND_CONFIRMED":
            st["confirmed"] = None
        if st["converge_start"] is None:
            st["converge_start"] = now

        if st["converge_count"] >= 3 and now - st["converge_start"] >= 30:
            st["confirmed"] = "CONVERGE_CONFIRMED"

    else:
        st["expand_count"] = st["converge_count"] = 0
        st["expand_start"] = st["converge_start"] = None
        st["confirmed"] = None

    return st
