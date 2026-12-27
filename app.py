import streamlit as st
from engine import LEAGUES, ah_to_mm, ai_verdict, compute_model, diagnose_miss, eval_ah, fair_mm_line, fetch_asianbookie_html, get_h2h_list, get_live_odds_events, get_odds_token, get_token, load_auto, match_ab_tip, match_bookie_odds, mm_stats, parse_asianbookie_tips, parse_mm, total_to_mm

st.set_page_config(page_title="Football Pro AI Advisor", page_icon="⚽", layout="wide")
st.title("⚽ Football Pro Analysis & AI Betting Value Advisor")

with st.sidebar:
    st.header("⚙️ Settings & API Keys")
    token = get_token() or st.text_input("FOOTBALL_DATA_API_TOKEN", type="password")
    odds_key = get_odds_token() or st.text_input("ODDS_API_KEY (Optional)", type="password")
    season_in = st.number_input("Season Year", 2020, 2030, 2026)
    prev_yr = st.slider("H2H Past Seasons", 1, 5, 3)
    form_n = st.slider("Recent Form Matches", 3, 10, 5)
    wf_pct = st.slider("Form Weight %", 10, 60, 32)
    wh_pct = st.slider("H2H Weight %", 0, 40, 15)
    h_boost = st.slider("Home Advantage Boost", 1.00, 1.20, 1.04, 0.01)
    dc_rho = st.slider("Dixon-Coles Rho", -0.20, 0.00, -0.08, 0.01)

if not token:
    st.warning("Sidebar တွင် FOOTBALL_DATA_API_TOKEN ထည့်သွင်းပါ။")
    st.stop()

t_single, t_daily = st.tabs(["🎯 Single Match Analysis", "🔥 Daily Top 3 / Top 5 Picks"])

with t_single:
    lg_label = st.selectbox("1. League / Competition ရွေးချယ်ပါ", list(LEAGUES.keys()), key="s_lg")
    code = LEAGUES[lg_label]
    try:
        all_m, done, used_yr = load_auto(token, code, int(season_in))
    except Exception as e:
        st.error(f"API Error: {e}")
        st.stop()

    if not all_m:
        st.warning("ပွဲစဉ်ဒေတာ မတွေ့ပါ။")
        st.stop()

    up = [m for m in all_m if m["status"] in ("SCHEDULED", "TIMED", "IN_PLAY", "PAUSED")]
    teams = sorted({m["home"] for m in all_m} | {m["away"] for m in all_m})
    flabels = ["-- Manual Team Selection (ကိုယ်တိုင်ရွေးမည်) --"] + [f"MD {m['md']} | {m['date']} | {m['home']} vs {m['away']}" for m in up]
    pfix = st.selectbox("Upcoming Match ရွေးချယ်ပါ", flabels, key="s_fix")

    if pfix != flabels[0]:
        sm = up[flabels.index(pfix) - 1]
        ht, at = sm["home"], sm["away"]
        st.info(f"Matchday {sm['md']} | {sm['date']} {sm['utc'][11:16]} UTC | {sm['status']}")
    else:
        c1, c2 = st.columns(2)
        ht = c1.selectbox("Home Team", teams, 0, key="s_ht")
        at = c2.selectbox("Away Team", teams, 1 if len(teams) > 1 else 0, key="s_at")

    if ht != at:
        bk = {}
        if odds_key:
            try:
                bk = match_bookie_odds(get_live_odds_events(odds_key, code), ht, at)
            except Exception as e:
                st.caption(f"The Odds API: {e}")

        h2h = get_h2h_list(token, code, used_yr, prev_yr, all_m, done, ht, at)
        res = compute_model(done, ht, at, int(form_n), h2h, wf_pct/100.0, wh_pct/100.0, h_boost, dc_rho, bk_odds=bk)

        st.subheader("2. Potential Winning Result")
        k1, k2, k3, k4 = st.columns(4)
        k1.metric(f"{ht} Win", f"{res['hw']*100:.2f}%")
        k2.metric("Draw", f"{res['dr']*100:.2f}%")
        k3.metric(f"{at} Win", f"{res['aw']*100:.2f}%")
        k4.metric("Best Score", f"{res['bsc'][0]}-{res['bsc'][1]} ({res['bp']*100:.2f}%)")

        g1, g2, g3, g4 = st.columns(4)
        g1.metric("Over 2.5", f"{res['o25']*100:.2f}%")
        g2.metric("Under 2.5", f"{(1-res['o25'])*100:.2f}%")
        g3.metric("BTTS Yes", f"{res['btts']*100:.2f}%")
        g4.metric("BTTS No", f"{(1-res['btts'])*100:.2f}%")
        st.caption(f"xG: {ht} {res['lh']:.2f} - {res['la']:.2f} {at}")

        st.subheader("3. Model Fair Line vs Asian Bookies & AI Suggestion")
        mk = f"{code}_{ht}_{at}_{form_n}_{wf_pct}_{wh_pct}_{h_boost}_{dc_rho}_{bool(bk)}"
        def_fav = 1 if (bk.get("spread") and bk["spread"][0] > 0) else (0 if res["hw"] >= res["aw"] else 1)
        fav = st.radio("Favorite (အပေါ်သင်း)", [ht, at], index=def_fav, horizontal=True, key=f"fv_{mk}")
        dog, fh = (at if fav == ht else ht), (fav == ht)
        fb, ft = fair_mm_line(res["mat"], True, fh), fair_mm_line(res["mat"], False, True)
        bk_body, bk_tot = fb, ft
        if bk.get("spread"):
            pt, hp, ap = bk["spread"]
            bk_body = ah_to_mm(pt, hp, ap) if fh else ah_to_mm(-pt, ap, hp)
        if bk.get("total"):
            tpt, ovp, unp = bk["total"]
            bk_tot = total_to_mm(tpt, ovp, unp)

        c_cmp1, c_cmp2 = st.columns(2)
        c_cmp1.info(f"မော်ဒယ် Fair Line: ဘော်ဒီ **{fav} {fb}** | ဂိုးပေါင်း **{ft}**")
        if bk:
            c_cmp2.success(f"Asian Primary ({bk['bookmaker']}): ဘော်ဒီ **{fav} {bk_body}** | ဂိုးပေါင်း **{bk_tot}**")
        else:
            c_cmp2.warning("Asian Bookie Odds: Sidebar တွင် ODDS_API_KEY ထည့်ပါ သို့မဟုတ် အောက်တွင် ကိုယ်တိုင်ရိုက်ထည့်ပါ")

        mc1, mc2, mc3, mc4 = st.columns(4)
        ob = mc1.text_input("ဘော်ဒီ Fair Line", fb, key=f"ob_{mk}_{fh}")
        cb = mc2.text_input("ဘော်ဒီ Bookie ကြေး", bk_body, key=f"cb_{mk}_{fh}")
        ot = mc3.text_input("ဂိုးပေါင်း Fair Line", ft, key=f"ot_{mk}")
        ct = mc4.text_input("ဂိုးပေါင်း Bookie ကြေး", bk_tot, key=f"ct_{mk}")

        verd = ai_verdict(res["mat"], fav, dog, fh, ob, cb, ot, ct)
        st.markdown("#### AI ရွေးချယ်မှု အကြံပြုချက် (AI Smart Suggestion)")
        if "STRONG" in verd["b_msg"] or "SLIGHT" in verd["b_msg"]:
            st.success(f"**ဘော်ဒီ အကြံပြုချက်:** {verd['b_msg']}")
        else:
            st.info(f"**ဘော်ဒီ အကြံပြုချက်:** {verd['b_msg']}")
        if "VALUE" in verd["t_msg"]:
            st.success(f"**ဂိုးပေါင်း အကြံပြုချက်:** {verd['t_msg']}")
        else:
            st.info(f"**ဂိုးပေါင်း အကြံပြုချက်:** {verd['t_msg']}")

        if bk.get("all_bookies"):
            st.markdown("**Top Asian Bookmakers နှိုင်းယှဉ်ဇယား (Top 5 Bookies)**")
            top_bks = [b for b in bk["all_bookies"] if b.get("spread") or b.get("total")][:5] or bk["all_bookies"][:5]
            bk_rows = []
            for b_item in top_bks:
                body_col, tot_col, pick_col = "-", "-", "-"
                if b_item.get("spread"):
                    pt, hp, ap = b_item["spread"]
                    f_line = pt if fh else -pt
                    mm_b = ah_to_mm(pt, hp, ap) if fh else ah_to_mm(-pt, ap, hp)
                    body_col = f"{fav} {mm_b} (AH {f_line:+g})"
                    v_b = ai_verdict(res["mat"], fav, dog, fh, fb, mm_b, ft, ft)
                    pick_col = f"{v_b['b_pick']} ({v_b['b_ev']*100:+.1f}%)"
                if b_item.get("total"):
                    tpt, ovp, unp = b_item["total"]
                    mm_t = total_to_mm(tpt, ovp, unp)
                    tot_col = f"{mm_t} (O/U {tpt:g})"
                bk_rows.append({"Bookmaker": b_item["bookmaker"], "ဘော်ဒီ (မြန်မာ / AH)": body_col, "ဂိုးပေါင်း (မြန်မာ / O/U)": tot_col, "AI Pick (EV)": pick_col})
            st.table(bk_rows)

        drows, obp, cbp, otp, ctp = [], parse_mm(ob), parse_mm(cb), parse_mm(ot), parse_mm(ct)
        if obp and cbp:
            sc = mm_stats(res["mat"], cbp[0], cbp[1], True, fh)
            drows.append({"Market": f"ဘော်ဒီ ({fav})", "Fair vs Bookie": f"{ob} vs {cb}", "ပြည့်/ဝက်နိုင်": f"{sc['win_full']*100:.1f}%/{sc['win_half']*100:.1f}%", "ပြား/ဝက်ရှုံး/ပြည့်ရှုံး": f"{sc['push']*100:.1f}%/{sc['lose_half']*100:.1f}%/{sc['lose_full']*100:.1f}%", "AI Pick": verd["b_pick"], "Value EV": f"{verd['b_ev']*100:+.1f}%", "Stake %": f"{sc['kelly']*100:.1f}%"})
        if otp and ctp:
            sc = mm_stats(res["mat"], ctp[0], ctp[1], False, True)
            drows.append({"Market": "ဂိုးပေါင်း", "Fair vs Bookie": f"{ot} vs {ct}", "ပြည့်/ဝက်နိုင်": f"{sc['win_full']*100:.1f}%/{sc['win_half']*100:.1f}%", "ပြား/ဝက်ရှုံး/ပြည့်ရှုံး": f"{sc['push']*100:.1f}%/{sc['lose_half']*100:.1f}%/{sc['lose_full']*100:.1f}%", "AI Pick": verd["t_pick"], "Value EV": f"{verd['t_ev']*100:+.1f}%", "Stake %": f"{sc['kelly']*100:.1f}%"})
        st.table(drows if drows else [{"Info": "မြန်မာကြေး ပုံစံ (=, 1-50, 1+20, 2+50) ရိုက်ပါ"}])

        foh = round(min(50.0, max(1.05, 1.0/max(res["hw"], 0.02))), 2)
        fod = round(min(50.0, max(1.05, 1.0/max(res["dr"], 0.02))), 2)
        foa = round(min(50.0, max(1.05, 1.0/max(res["aw"], 0.02))), 2)
        boh, bod, boa = bk["h2h"] if bk.get("h2h") else (foh, fod, foa)
        ah_opts = [-2.0, -1.75, -1.5, -1.25, -1.0, -0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0, 1.5]
        def_ah = bk["spread"][0] if (bk.get("spread") and bk["spread"][0] in ah_opts) else round((res["la"] - res["lh"]) * 4) / 4
        b_idx = min(range(len(ah_opts)), key=lambda idx: abs(ah_opts[idx] - def_ah))
        def_aho = bk["spread"][1] if bk.get("spread") else 1.90

        oc1, oc2, oc3, oc4 = st.columns(4)
        oh, ch = oc1.number_input("Home Fair", 1.01, 50.0, foh, 0.05, key=f"oh_{mk}"), oc1.number_input("Home Bookie", 1.01, 50.0, float(boh), 0.05, key=f"ch_{mk}")
        od, cd = oc2.number_input("Draw Fair", 1.01, 50.0, fod, 0.05, key=f"od_{mk}"), oc2.number_input("Draw Bookie", 1.01, 50.0, float(bod), 0.05, key=f"cd_{mk}")
        oa, ca = oc3.number_input("Away Fair", 1.01, 50.0, foa, 0.05, key=f"oa_{mk}"), oc3.number_input("Away Bookie", 1.01, 50.0, float(boa), 0.05, key=f"ca_{mk}")
        ah_l, ah_o = oc4.selectbox("Home AH Line", ah_opts, index=b_idx, key=f"ah_{mk}"), oc4.number_input("Home AH Odds", 1.05, 10.0, float(def_aho), 0.05, key=f"aho_{mk}")
        io, ic = [1/oh, 1/od, 1/oa], [1/ch, 1/cd, 1/ca]
        fo, fc = [x/sum(io) for x in io], [x/sum(ic) for x in ic]
        ahr = eval_ah(res["mat"], float(ah_l), float(ah_o), True)
