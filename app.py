import datetime
import time
import streamlit as st
from engine import LEAGUES, compute_model, eval_ah, fair_mm_line, get_h2h_list, get_token, load_auto, mm_stats, parse_mm

st.set_page_config(page_title="Football Pro Dashboard (12 Leagues)", layout="wide")
st.title("Football Pro Analysis & Advanced Odds Dashboard")

with st.sidebar:
    st.header("Settings & Odds Calibration")
    token = st.text_input("Football-Data API Token", value=get_token(), type="password", key="sb_tok").strip()
    season = st.number_input("Season", 2020, 2030, 2026, 1, key="sb_yr")
    form_n = st.slider("Current Form Games", 3, 10, 5, key="sb_fn")
    prev_yr = st.slider("H2H Past Seasons", 0, 3, 2, key="sb_py")
    st.divider()
    wf_pct = st.slider("Form Weight (%)", 0, 60, 30, 5, key="sb_wf")
    wh_pct = st.slider("H2H Weight (%)", 0, 40, 15, 5, key="sb_wh")
    h_boost = st.slider("Home Advantage Factor", 0.95, 1.15, 1.03, 0.01, key="sb_hb")
    dc_rho = st.slider("Dixon-Coles Draw Adj (ρ)", -0.15, 0.05, -0.05, 0.01, key="sb_dc")
    st.caption(f"Weights: Season {max(0, 100 - wf_pct - wh_pct)}% | Form {wf_pct}% | H2H {wh_pct}%")

if not token:
    st.info("ဘယ်ဘက် Sidebar (>> ခလုတ်) ကိုဖွင့်ပြီး Football-Data API Token ထည့်ပါ သို့မဟုတ် Secrets ထဲတွင် ထည့်ထားပါ။")
    st.stop()

t_single, t_daily = st.tabs(["Single Match & Odds Analysis", "Daily Top Picks (12 Leagues စုစည်းမှု)"])

with t_daily:
    st.subheader("Top 12 Leagues တစ်နေ့စာ နိုင်ခြေအမြင့်ဆုံး ပွဲစဉ်များ")
    sel_lgs = st.multiselect("စကင်ဖတ်မည့် League များ ရွေးချယ်ပါ", list(LEAGUES.keys()), default=list(LEAGUES.keys())[:8], key="d_lgs")
    dc1, dc2 = st.columns(2)
    tdate = dc1.date_input("ရက်စွဲ ရွေးချယ်ပါ (Date)", value=datetime.date.today(), key="d_dt")
    mprob = dc2.slider("အနည်းဆုံး နိုင်ခြေ %", 35, 80, 45, 5, key="d_mp")

    if st.button("ရွေးချယ်ထားသော League များ စကင်ဖတ်မည်", type="primary", key="d_bt"):
        if not sel_lgs:
            st.warning("အနည်းဆုံး League ၁ ခု ရွေးချယ်ပါ။")
        else:
            picks, ndates, prog = [], [], st.progress(0)
            for i, ln in enumerate(sel_lgs):
                lc = LEAGUES[ln]
                try:
                    am, dm, _ = load_auto(token, lc, int(season))
                    ndates.extend([m["date"] for m in am if m["date"] >= str(tdate) and m["status"] in ("SCHEDULED", "TIMED", "IN_PLAY", "PAUSED")])
                    for m in [x for x in am if x["date"] == str(tdate) and dm]:
                        rd = compute_model(dm, m["home"], m["away"], int(form_n), None, wf_pct/100.0, wh_pct/100.0, h_boost, dc_rho)
                        tp, tprob = max([(f"{m['home']} (1)", rd["hw"]), ("Draw (X)", rd["dr"]), (f"{m['away']} (2)", rd["aw"])], key=lambda x: x[1])
                        if tprob * 100 >= mprob:
                            bh, ba = rd["bsc"]
                            fair_b = fair_mm_line(rd["mat"], True, rd["hw"] >= rd["aw"])
                            fair_t = fair_mm_line(rd["mat"], False, True)
                            picks.append({"League": lc, "Time": m["utc"][11:16], "Match": f"{m['home']} vs {m['away']}", "Top Pick": tp, "Win %": round(tprob * 100, 1), "Fair Body": fair_b, "Fair Total": fair_t, "Score": f"{bh}-{ba}"})
                except Exception as e:
                    st.caption(f"{lc}: {e}")
                prog.progress((i + 1) / len(sel_lgs))
                time.sleep(0.3)

            if picks:
                picks.sort(key=lambda x: x["Win %"], reverse=True)
                st.success(f"{tdate} အတွက် နိုင်ခြေ {mprob}% အထက် ပွဲစဉ် {len(picks)} ပွဲ တွေ့ရှိပါသည်။")
                st.table(picks)
            else:
                hint = f" (အနီးဆုံး ပွဲစဉ်ရှိသည့်ရက်စွဲ: {min(ndates)})" if ndates else ""
                st.warning(f"{tdate} တွင် ပွဲစဉ် မတွေ့ပါ{hint}")

with t_single:
    lname = st.selectbox("Select League / Competition (12 Leagues)", list(LEAGUES.keys()), key="s_lg")
    code = LEAGUES[lname]
    try:
        all_m, done, used_yr = load_auto(token, code, int(season))
    except Exception as e:
        st.error(f"API Error: {e}")
        st.stop()

    up = [m for m in all_m if m["status"] in ("SCHEDULED", "TIMED", "IN_PLAY", "PAUSED")]
    if not done:
        st.warning("ပြီးဆုံးပြီးသော ပွဲစဉ် မတွေ့သေးပါ။")
        st.stop()

    teams = sorted({m["home"] for m in done} | {m["away"] for m in done})
    st.success(f"{lname} (Season {used_yr}) — ပြီးဆုံးပြီး {len(done)} ပွဲ | ကစားရန်ကျန်/Live {len(up)} ပွဲ")

    st.subheader("1. Current Match Information")
    flabels = ["Manual Team Selection (ကိုယ်တိုင်ရွေးမည်)"] + [f"MD {m['md']} | {m['date']} {m['utc'][11:16]} UTC ({m['status']}) — {m['home']} vs {m['away']}" for m in up[:40]]
    pfix = st.selectbox("Upcoming / Live Fixtures", flabels, key="s_fx")
    if pfix != flabels[0]:
        sm = up[flabels.index(pfix) - 1]
        ht, at = sm["home"], sm["away"]
        st.info(f"Matchday {sm['md']} | {sm['date']} {sm['utc'][11:16]} UTC | {sm['status']}")
    else:
        c1, c2 = st.columns(2)
        ht = c1.selectbox("Home Team", teams, 0, key="s_ht")
        at = c2.selectbox("Away Team", teams, 1 if len(teams) > 1 else 0, key="s_at")

    if ht == at:
        st.warning("မတူညီသော အသင်းနှစ်သင်းကို ရွေးချယ်ပါ။")
        st.stop()

    h2h = get_h2h_list(token, code, used_yr, prev_yr, all_m, done, ht, at)
    res = compute_model(done, ht, at, int(form_n), h2h, wf_pct / 100.0, wh_pct / 100.0, h_boost, dc_rho)

    st.subheader("2. Potential Winning Result")
    k1, k2, k3, k4 = st.columns(4)
    k1.metric(f"{ht} Win", f"{res['hw']*100:.1f}%")
    k2.metric("Draw", f"{res['dr']*100:.1f}%")
    k3.metric(f"{at} Win", f"{res['aw']*100:.1f}%")
    k4.metric("Best Score", f"{res['bsc'][0]}-{res['bsc'][1]} ({res['bp']*100:.1f}%)")

    g1, g2, g3, g4 = st.columns(4)
    g1.metric("Over 2.5", f"{res['o25']*100:.1f}%")
    g2.metric("Under 2.5", f"{(1-res['o25'])*100:.1f}%")
    g3.metric("BTTS Yes", f"{res['btts']*100:.1f}%")
    g4.metric("BTTS No", f"{(1-res['btts'])*100:.1f}%")
    st.caption(f"xG: {ht} {res['lh']:.2f} - {res['la']:.2f} {at} | Home Boost: {h_boost:.2f} | Dixon-Coles ρ: {dc_rho:.2f}")

    st.subheader("3. အသေးစိတ် ကြေးတွက်ချက်မှု နှင့် ကြေးပြောင်း Analysis")
    fav = st.radio("Favorite (အပေါ်သင်း)", [ht, at], horizontal=True, key="s_fv")
    dog, fh = (at if fav == ht else ht), (fav == ht)

    fair_body = fair_mm_line(res["mat"], True, fh)
    fair_tot = fair_mm_line(res["mat"], False, True)
    st.info(f"မော်ဒယ်အရ ဖြစ်သင့်သည့် ကြေးအမှန် (Fair Line): ဘော်ဒီ **{fav} {fair_body}** | ဂိုးပေါင်း **{fair_tot}**")

    mc1, mc2, mc3, mc4 = st.columns(4)
    ob = mc1.text_input("ဘော်ဒီ ဖွင့်ကြေး", "1-50", key="s_ob")
    cb = mc2.text_input("ဘော်ဒီ လက်ရှိကြေး", "1+20", key="s_cb")
    ot = mc3.text_input("ဂိုးပေါင်း ဖွင့်ကြေး", "2+50", key="s_ot")
    ct = mc4.text_input("ဂိုးပေါင်း လက်ရှိကြေး", "3-40", key="s_ct")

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
    oc1, oc2, oc3, oc4 = st.columns(4)
    oh, ch = oc1.number_input("Home Open", 1.01, 50.0, 2.15, 0.05, key="s_oh"), oc1.number_input("Home Curr", 1.01, 50.0, 1.95, 0.05, key="s_ch")
    od, cd = oc2.number_input("Draw Open", 1.01, 50.0, 3.40, 0.05, key="s_od"), oc2.number_input("Draw Curr", 1.01, 50.0, 3.55, 0.05, key="s_cd")
    oa, ca = oc3.number_input("Away Open", 1.01, 50.0, 3.50, 0.05, key="s_oa"), oc3.number_input("Away Curr", 1.01, 50.0, 3.90, 0.05, key="s_ca")
    ah_line = oc4.selectbox("Home AH Line", [-2.0, -1.75, -1.5, -1.25, -1.0, -0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0, 1.5], index=6, key="s_ah")
    ah_odds = oc4.number_input("Home AH Odds", 1.05, 10.0, 1.90, 0.05, key="s_aho")

    io, ic = [1/oh, 1/od, 1/oa], [1/ch, 1/cd, 1/ca]
    fo, fc = [x/sum(io) for x in io], [x/sum(ic) for x in ic]
    ah_res = eval_ah(res["mat"], float(ah_line), float(ah_odds), True)
    st.table([
