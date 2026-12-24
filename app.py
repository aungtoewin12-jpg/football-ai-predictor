import datetime
import time
import streamlit as st
from engine import LEAGUES, compute_model, diagnose_miss, eval_ah, fair_mm_line, get_h2h_list, get_token, load_auto, mm_stats, parse_mm

st.set_page_config(page_title="Football Pro Dashboard (12 Leagues)", layout="wide")
st.title("Football Pro Analysis & Advanced Odds Dashboard")

st.session_state.setdefault("sb_hb", 1.03)
st.session_state.setdefault("sb_dc", -0.05)

def apply_preset(hb_val: float, dc_val: float):
    st.session_state["sb_hb"] = hb_val
    st.session_state["sb_dc"] = dc_val

def render_odds_and_history(res, ht, at, code, h2h, form_n, m_key):
    st.subheader("3. အသေးစိတ် ကြေးတွက်ချက်မှု နှင့် ကြေးပြောင်း Analysis")
    def_fav_idx = 0 if res["hw"] >= res["aw"] else 1
    fav = st.radio("Favorite (အပေါ်သင်း)", [ht, at], index=def_fav_idx, horizontal=True, key=f"fv_{m_key}")
    dog, fh = (at if fav == ht else ht), (fav == ht)

    fair_body = fair_mm_line(res["mat"], True, fh)
    fair_tot = fair_mm_line(res["mat"], False, True)
    st.info(f"ပွဲစဉ်အလိုက် မော်ဒယ် ကြေးအမှန် (Dynamic Fair Line): ဘော်ဒီ **{fav} {fair_body}** | ဂိုးပေါင်း **{fair_tot}**")

    mc1, mc2, mc3, mc4 = st.columns(4)
    ob = mc1.text_input("ဘော်ဒီ ဖွင့်ကြေး", fair_body, key=f"ob_{m_key}_{fh}")
    cb = mc2.text_input("ဘော်ဒီ လက်ရှိကြေး", fair_body, key=f"cb_{m_key}_{fh}")
    ot = mc3.text_input("ဂိုးပေါင်း ဖွင့်ကြေး", fair_tot, key=f"ot_{m_key}")
    ct = mc4.text_input("ဂိုးပေါင်း လက်ရှိကြေး", fair_tot, key=f"ct_{m_key}")

    detail_rows = []
    obp, cbp, otp, ctp = parse_mm(ob), parse_mm(cb), parse_mm(ot), parse_mm(ct)
    if obp and cbp:
        st_ob = mm_stats(res["mat"], obp[0], obp[1], True, fh)
        st_cb = mm_stats(res["mat"], cbp[0], cbp[1], True, fh)
        db = (cbp[0] + cbp[1]) - (obp[0] + obp[1])
        trend_b = f"ကြေးမာလာ ({fav})" if db > 0 else (f"ကြေးပျော့သွား ({dog})" if db < 0 else "ကြေးငြိမ်")
        pick_b = f"{fav} (အပေါ်)" if st_cb["ev"] >= 0 else f"{dog} (အောက်)"
        detail_rows.append({
            "Market": f"ဘော်ဒီ ({fav})",
            "Open -> Curr": f"{ob} -> {cb}",
            "Trend": trend_b,
            "အပြည့်နိုင် / တစ်ဝက်နိုင်": f"{st_cb['win_full']*100:.1f}% / {st_cb['win_half']*100:.1f}%",
            "ပြား / တစ်ဝက်ရှုံး / အပြည့်ရှုံး": f"{st_cb['push']*100:.1f}% / {st_cb['lose_half']*100:.1f}% / {st_cb['lose_full']*100:.1f}%",
            "အပေါ် EV Move": f"{st_ob['ev']*100:+.1f}% -> {st_cb['ev']*100:+.1f}%",
            "Pick (Stake %)": f"{pick_b} ({st_cb['kelly']*100:.1f}%)",
        })

    if otp and ctp:
        st_ot = mm_stats(res["mat"], otp[0], otp[1], False, True)
        st_ct = mm_stats(res["mat"], ctp[0], ctp[1], False, True)
        dt = (ctp[0] + ctp[1]) - (otp[0] + otp[1])
        trend_t = "ဂိုးပေါ်တက် (Over)" if dt > 0 else ("ဂိုးပေါ်ကျ (Under)" if dt < 0 else "ကြေးငြိမ်")
        pick_t = "ဂိုးပေါ် (Over)" if st_ct["ev"] >= 0 else "ဂိုးအောက် (Under)"
        detail_rows.append({
            "Market": "ဂိုးပေါင်း (Total)",
            "Open -> Curr": f"{ot} -> {ct}",
            "Trend": trend_t,
            "အပြည့်နိုင် / တစ်ဝက်နိုင်": f"{st_ct['win_full']*100:.1f}% / {st_ct['win_half']*100:.1f}%",
            "ပြား / တစ်ဝက်ရှုံး / အပြည့်ရှုံး": f"{st_ct['push']*100:.1f}% / {st_ct['lose_half']*100:.1f}% / {st_ct['lose_full']*100:.1f}%",
            "အပေါ် EV Move": f"{st_ot['ev']*100:+.1f}% -> {st_ct['ev']*100:+.1f}%",
            "Pick (Stake %)": f"{pick_t} ({st_ct['kelly']*100:.1f}%)",
        })

    st.table(detail_rows if detail_rows else [{"Info": "မြန်မာကြေး ပုံစံ (=, 1-50, 1+20, 2+50) ရိုက်ပါ"}])

    st.markdown("**နိုင်ငံတကာ 1X2 & Asian Handicap (AH) တွက်ချက်မှု**")
    fair_oh = round(min(50.0, max(1.05, 1.0 / max(res["hw"], 0.02))), 2)
    fair_od = round(min(50.0, max(1.05, 1.0 / max(res["dr"], 0.02))), 2)
    fair_oa = round(min(50.0, max(1.05, 1.0 / max(res["aw"], 0.02))), 2)
    ah_opts = [-2.0, -1.75, -1.5, -1.25, -1.0, -0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0, 1.5]
    xg_diff = res["la"] - res["lh"]
    best_ah_idx = min(range(len(ah_opts)), key=lambda idx: abs(ah_opts[idx] - round(xg_diff * 4) / 4))

    oc1, oc2, oc3, oc4 = st.columns(4)
    oh = oc1.number_input("Home Open", 1.01, 50.0, fair_oh, 0.05, key=f"oh_{m_key}")
    ch = oc1.number_input("Home Curr", 1.01, 50.0, fair_oh, 0.05, key=f"ch_{m_key}")
    od = oc2.number_input("Draw Open", 1.01, 50.0, fair_od, 0.05, key=f"od_{m_key}")
    cd = oc2.number_input("Draw Curr", 1.01, 50.0, fair_od, 0.05, key=f"cd_{m_key}")
    oa = oc3.number_input("Away Open", 1.01, 50.0, fair_oa, 0.05, key=f"oa_{m_key}")
    ca = oc3.number_input("Away Curr", 1.01, 50.0, fair_oa, 0.05, key=f"ca_{m_key}")
    ah_line = oc4.selectbox("Home AH Line", ah_opts, index=best_ah_idx, key=f"ah_{m_key}")
    ah_odds = oc4.number_input("Home AH Odds", 1.05, 10.0, 1.90, 0.05, key=f"aho_{m_key}")

    io, ic = [1/oh, 1/od, 1/oa], [1/ch, 1/cd, 1/ca]
    fo, fc = [x/sum(io) for x in io], [x/sum(ic) for x in ic]
    ah_res = eval_ah(res["mat"], float(ah_line), float(ah_odds), True)
    r_1 = {"Market": f"{ht} (1)", "Odds Move": f"{oh:.2f} -> {ch:.2f}", "Implied %": f"{fo[0]*100:.1f}% -> {fc[0]*100:.1f}%", "Model %": f"{res['hw']*100:.1f}%", "Edge / EV": f"{(res['hw']-fc[0])*100:+.1f}%"}
    r_x = {"Market": "Draw (X)", "Odds Move": f"{od:.2f} -> {cd:.2f}", "Implied %": f"{fo[1]*100:.1f}% -> {fc[1]*100:.1f}%", "Model %": f"{res['dr']*100:.1f}%", "Edge / EV": f"{(res['dr']-fc[1])*100:+.1f}%"}
    r_2 = {"Market": f"{at} (2)", "Odds Move": f"{oa:.2f} -> {ca:.2f}", "Implied %": f"{fo[2]*100:.1f}% -> {fc[2]*100:.1f}%", "Model %": f"{res['aw']*100:.1f}%", "Edge / EV": f"{(res['aw']-fc[2])*100:+.1f}%"}
    r_ah = {"Market": f"{ht} AH ({ah_line:+g})", "Odds Move": f"@{ah_odds:.2f}", "Implied %": f"{(1/ah_odds)*100:.1f}%", "Model %": "-", "Edge / EV": f"EV {ah_res['ev']*100:+.1f}%"}
    st.table([r_1, r_x, r_2, r_ah])

    st.subheader(f"4. Current Team Form (Last {form_n} Matches)")
    f1, f2 = st.columns(2)
    f1.markdown(f"**{ht}** (GF: `{res['h_gf']:.2f}` | GA: `{res['h_ga']:.2f}`)")
    f1.table([{"Date": m["date"], "Match": f"{m['home']} vs {m['away']}", "Score": f"{m['hg']}-{m['ag']}"} for m in reversed(res["h_rec"])])
    f2.markdown(f"**{at}** (GF: `{res['a_gf']:.2f}` | GA: `{res['a_ga']:.2f}`)")
    f2.table([{"Date": m["date"], "Match": f"{m['home']} vs {m['away']}", "Score": f"{m['hg']}-{m['ag']}"} for m in reversed(res["a_rec"])])

    st.subheader(f"5. Head-to-Head History ({len(h2h)} Matches)")
    hwc = sum(1 for m in h2h if (m["home"] == ht and m["hg"] > m["ag"]) or (m["away"] == ht and m["ag"] > m["hg"]))
    awc = sum(1 for m in h2h if (m["home"] == at and m["hg"] > m["ag"]) or (m["away"] == at and m["ag"] > m["hg"]))
    s1, s2, s3 = st.columns(3)
    s1.metric(f"{ht} Wins", hwc)
    s2.metric("Draws", len(h2h) - hwc - awc)
    s3.metric(f"{at} Wins", awc)
    st.table([{"Date": m["date"], "Comp": m["comp"] or code, "Home": m["home"], "Score": f"{m['hg']}-{m['ag']}", "Away": m["away"]} for m in reversed(h2h)] if h2h else [{"Info": "မှတ်တမ်း မတွေ့သေးပါ"}])

with st.sidebar:
    st.header("Settings & Odds Calibration")
    token = st.text_input("Football-Data API Token", value=get_token(), type="password", key="sb_tok").strip()
    season = st.number_input("Season", 2020, 2030, 2026, 1, key="sb_yr")
    form_n = st.slider("Current Form Games", 3, 10, 5, key="sb_fn")
    prev_yr = st.slider("H2H Past Seasons", 0, 3, 2, key="sb_py")
    st.divider()
    wf_pct = st.slider("Form Weight (%)", 0, 60, 30, 5, key="sb_wf")
    wh_pct = st.slider("H2H Weight (%)", 0, 40, 15, 5, key="sb_wh")
    st.caption("Quick Match Presets (တစ်ချက်နှိပ် ချိန်ညှိရန်)")
    p1, p2 = st.columns(2)
    p1.button("Normal", on_click=apply_preset, args=(1.03, -0.05), use_container_width=True)
    p2.button("Neutral", on_click=apply_preset, args=(1.00, -0.05), use_container_width=True)
    p3, p4 = st.columns(2)
    p3.button("Strong Home", on_click=apply_preset, args=(1.08, -0.04), use_container_width=True)
    p4.button("Tight Derby", on_click=apply_preset, args=(1.02, -0.10), use_container_width=True)
    h_boost = st.slider("Home Advantage Factor", 0.95, 1.15, step=0.01, key="sb_hb")
    dc_rho = st.slider("Dixon-Coles Draw Adj (ρ)", -0.15, 0.05, step=0.01, key="sb_dc")
    st.caption(f"Weights: Season {max(0, 100 - wf_pct - wh_pct)}% | Form {wf_pct}% | H2H {wh_pct}%")

if not token:
    st.info("ဘယ်ဘက် Sidebar (>> ခလုတ်) ကိုဖွင့်ပြီး Football-Data API Token ထည့်ပါ သို့မဟုတ် Secrets ထဲတွင် ထည့်ထားပါ။")
    st.stop()

t_single, t_daily = st.tabs(["Single Match & Odds Analysis", "Daily Top Picks & Accuracy Report (12 Leagues)"])

with t_daily:
    st.subheader("Daily Top Picks & Actual Result Verification (12 Leagues)")
    st.caption("ယနေ့/မနက်ဖြန် ရက်စွဲရွေးလျှင် ခန့်မှန်းချက် ထုတ်ပေးမည်ဖြစ်ပြီး၊ ပြီးခဲ့သော ရက်စွဲရွေးလျှင် တကယ့်ရလဒ် (Actual Result) နှင့် မှားယွင်းမှု အကြောင်းရင်း Report ကို အလိုအလျောက် တိုက်ဆိုင်စစ်ဆေးပေးပါမည်။")
    sel_lgs = st.multiselect("စကင်ဖတ်မည့် League များ ရွေးချယ်ပါ", list(LEAGUES.keys()), default=list(LEAGUES.keys())[:8], key="d_lgs")
    dc1, dc2 = st.columns(2)
    tdate = dc1.date_input("ရက်စွဲ ရွေးချယ်ပါ (Date — ယနေ့ သို့မဟုတ် ပြီးခဲ့သောရက်)", value=datetime.date.today(), key="d_dt")
    mprob = dc2.slider("အနည်းဆုံး နိုင်ခြေ %", 35, 80, 45, 5, key="d_mp")

    if st.button("Daily Top Picks စကင်ဖတ်ပြီး ရလဒ်စစ်ဆေးမည်", type="primary", key="d_bt"):
        if not sel_lgs:
            st.warning("အနည်းဆုံး League ၁ ခု ရွေးချယ်ပါ။")
        else:
            picks, ndates, prog = [], [], st.progress(0)
            for i, ln in enumerate(sel_lgs):
                lc = LEAGUES[ln]
                try:
                    am, dm, _ = load_auto(token, lc, int(season))
                    ndates.extend([m["date"] for m in am if m["date"] >= str(tdate) and m["status"] in ("SCHEDULED", "TIMED", "IN_PLAY", "PAUSED")])
                    for m in [x for x in am if x["date"] == str(tdate)]:
