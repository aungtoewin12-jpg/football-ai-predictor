import streamlit as st
from datetime import datetime, timezone, timedelta
from engine import LEAGUES, ah_to_mm, ai_verdict, compute_model, diagnose_miss, eval_ah, fair_mm_line, fetch_asianbookie_html, get_h2h_list, get_live_odds_events, get_odds_token, get_token, load_auto, match_ab_tip, match_bookie_odds, mm_stats, parse_asianbookie_tips, parse_mm, total_to_mm, convert_to_mm_odds, analyze_odds_movement, extract_live_mm_inputs, filter_top_daily_picks, compute_session_accuracy

st.set_page_config(page_title="Football Pro AI Advisor", page_icon="⚽", layout="wide")
st.title("⚽ Football Pro Analysis & AI Betting Value Advisor")

with st.sidebar:
    st.header("⚙️ Settings & API Keys")
    token = get_token() or st.text_input("FOOTBALL_DATA_API_TOKEN", type="password")
    custom_odds = st.text_input("ODDS_API_KEY (Optional - အသစ်ပြောင်းရန်)", type="password")
    odds_key = custom_odds.strip() if custom_odds.strip() else get_odds_token()
    season_in = st.number_input("Season Year", 2020, 2030, 2026)
    prev_yr = st.slider("H2H Past Seasons", 1, 5, 2)
    form_n = st.slider("Recent Form Matches", 3, 10, 5)
    wf_pct = st.slider("Form Weight %", 10, 60, 45)
    wh_pct = st.slider("H2H Weight %", 0, 40, 8)
    h_boost = st.slider("Home Advantage Boost", 1.00, 1.20, 1.08, 0.01)
    dc_rho = st.slider("Dixon-Coles Rho", -0.20, 0.00, -0.06, 0.01)

if not token:
    st.warning("Sidebar တွင် FOOTBALL_DATA_API_TOKEN ထည့်သွင်းပါ။")
    st.stop()

t_daily, t_single, t_mm, t_top = st.tabs(["📅 Daily Picks", "🔍 Single Match", "MM Odds & Report", "🏆 Today's Top 15 & Accuracy"])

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
        st.info(f"Matchday {sm['md']} | {sm['date']} {sm.get('time_mmt', sm['utc'][11:16])} MMT | {sm['status']}")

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
        k1.metric(f"{ht} Win", f"{round(res['hw']*100)}%")
        k2.metric("Draw", f"{round(res['dr']*100)}%")
        k3.metric(f"{at} Win", f"{round(res['aw']*100)}%")
        k4.metric("Best Score", f"{res['bsc'][0]}-{res['bsc'][1]} ({round(res['bp']*100)}%)")

        g1, g2, g3, g4 = st.columns(4)
        g1.metric("Over 2.5", f"{round(res['o25']*100)}%")
        g2.metric("Under 2.5", f"{round((1-res['o25'])*100)}%")
        g3.metric("BTTS Yes", f"{round(res['btts']*100)}%")
        g4.metric("BTTS No", f"{round((1-res['btts'])*100)}%")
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
                    pick_col = f"{v_b['b_pick']} ({round(v_b['b_ev']*100):+d}%)"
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
        st.table([{"Market": f"{ht} (1)", "Fair->Bookie": f"{oh:.2f}->{ch:.2f}", "Implied": f"{fo[0]*100:.1f}%->{fc[0]*100:.1f}%", "Model": f"{res['hw']*100:.1f}%", "Edge/EV": f"{(res['hw']-fc[0])*100:+.1f}%"}, {"Market": "Draw (X)", "Fair->Bookie": f"{od:.2f}->{cd:.2f}", "Implied": f"{fo[1]*100:.1f}%->{fc[1]*100:.1f}%", "Model": f"{res['dr']*100:.1f}%", "Edge/EV": f"{(res['dr']-fc[1])*100:+.1f}%"}, {"Market": f"{at} (2)", "Fair->Bookie": f"{oa:.2f}->{ca:.2f}", "Implied": f"{fo[2]*100:.1f}%->{fc[2]*100:.1f}%", "Model": f"{res['aw']*100:.1f}%", "Edge/EV": f"{(res['aw']-fc[2])*100:+.1f}%"}, {"Market": f"{ht} AH ({ah_l:+g})", "Fair->Bookie": f"@{ah_o:.2f}", "Implied": f"{(1/ah_o)*100:.1f}%", "Model": "-", "Edge/EV": f"EV {ahr['ev']*100:+.1f}%"}])
        st.subheader(f"4. Current Team Form (Last {form_n} Matches)")
        f1, f2 = st.columns(2)
        f1.markdown(f"**{ht}** (GF: `{res['h_gf']:.2f}` | GA: `{res['h_ga']:.2f}`)")
        f1.table([{"Date": m["date"], "Match": f"{m['home']} vs {m['away']}", "Score": f"{m['hg']}-{m['ag']}"} for m in reversed(res["h_rec"])])
        f2.markdown(f"**{at}** (GF: `{res['a_gf']:.2f}` | GA: `{res['a_ga']:.2f}`)")
        f2.table([{"Date": m["date"], "Match": f"{m['home']} vs {m['away']}", "Score": f"{m['hg']}-{m['ag']}"} for m in reversed(res["a_rec"])])

        st.subheader(f"5. Head-to-Head History ({len(h2h)} Matches)")
        if h2h:
            def _ctype(c):
                cl = str(c).lower()
                if "friend" in cl:
                    return "Friendly"
                if any(w in cl for w in ("cup", "fa ", "efl", "carabao", "copa", "coppa", "pokal", "coupe", "champions", "europa", "conference", "shield", "super")):
                    return "Cup / Intl"
                return "League"
            fc1, fc2 = st.columns(2)
            csel = fc1.selectbox("ပြိုင်ပွဲ (Competition)", ["All", "League", "Cup / Intl", "Friendly"], key="h2h_c")
            vsel = fc2.selectbox("ကွင်း (Venue)", ["All Venues", f"{ht} Home Only", f"{at} Home Only"], key="h2h_v")
            hrows = [{"Date": m["date"], "Type": _ctype(m.get("comp", "")), "Competition": m.get("comp", "-"), "Home": m["home"], "Score": f"{m['hg']} - {m['ag']}", "Away": m["away"]} for m in h2h if (csel == "All" or _ctype(m.get("comp", "")) == csel) and (vsel == "All Venues" or (vsel == f"{ht} Home Only" and m["home"] == ht) or (vsel == f"{at} Home Only" and m["home"] == at))]
            if hrows:
                st.dataframe(hrows, use_container_width=True, hide_index=True)
            else:
                st.info("ရွေးချယ်ထားသော Filter အတွက် မှတ်တမ်း မရှိပါ။")
        else:
            st.info(f"ထိပ်တိုက်တွေ့ဆုံမှု မှတ်တမ်း မတွေ့သေးပါ။ (Checked: {ht} vs {at} | Season {used_yr})")

        with t_daily:
            st.subheader("🔥 Daily Top Picks — အားအကောင်းဆုံးနှင့် အသင့်တော်ဆုံး ပွဲစဉ်များ")
            mmt_now = datetime.now(timezone.utc) + timedelta(hours=6, minutes=30)
            d_cols = st.columns([2, 1, 1, 1])
            sel_lgs = d_cols[0].multiselect("Leagues ရွေးချယ်ပါ", list(LEAGUES.keys()), default=list(LEAGUES.keys())[:6], key="d_lgs")
            top_n = d_cols[1].selectbox("Top Picks အရေအတွက်", [3, 5, 8, 12], index=1, key="d_topn")
            min_conf = d_cols[2].slider("Min Confidence %", 40, 75, 50, key="d_conf")
            use_date = d_cols[3].checkbox("Date ဖြင့်ရွေးမည်", value=True, key="d_use_dt")
            target_date = st.date_input("ခန့်မှန်းလိုသော ရက်စွဲ (Myanmar Date - MMT)", value=mmt_now.date(), key="d_dt") if use_date else None
    
            ab_raw = fetch_asianbookie_html()
            ab_paste = st.text_area("AsianBookie Hot Picks Copy/Paste (Auto-fetch မရပါက ဤနေရာတွင် ကူးထည့်ပါ)", height=70, key="ab_paste")
            ab_tips = parse_asianbookie_tips(ab_paste if ab_paste.strip() else ab_raw)
    
            if st.button("🚀 Analyze & Rank Best Daily Picks", type="primary", key="run_daily"):
                picks, err_logs, scanned_cnt = [], [], 0
                prog = st.progress(0.0)
                sel_date_str = target_date.strftime("%Y-%m-%d") if target_date else ""
                for idx, l_name in enumerate(sel_lgs):
                    c_code = LEAGUES[l_name]
                    try:
                        am, dm, u_yr = load_auto(token, c_code, int(season_in))
                        try:
                            odds_evs = get_live_odds_events(odds_key, c_code) if odds_key else []
                        except Exception:
                            odds_evs = []
                        up_m = [m for m in am if m["status"] in ("SCHEDULED", "TIMED", "IN_PLAY")]
                        if sel_date_str:
                            up_m = [m for m in up_m if m.get("date", m.get("utc", "")[:10]) == sel_date_str]
                        else:
                            up_m = up_m[:10]
                        scanned_cnt += len(up_m)
    
                        for m in up_m:
                            b_info = match_bookie_odds(odds_evs, m["home"], m["away"])
                            rd = compute_model(dm, m["home"], m["away"], int(form_n), None, wf_pct/100.0, wh_pct/100.0, h_boost, dc_rho, bk_odds=b_info)
                            best_p = max(rd["hw"], rd["dr"], rd["aw"])
                            if best_p * 100 < min_conf:
                                continue
                            pred_side = m["home"] if rd["hw"] == best_p else ("Draw" if rd["dr"] == best_p else m["away"])
                            fh_d = rd["hw"] >= rd["aw"]
                            fav_d = m["home"] if fh_d else m["away"]
                            dog_d = m["away"] if fh_d else m["home"]
                            fb_d = fair_mm_line(rd["mat"], True, fh_d)
                            ft_d = fair_mm_line(rd["mat"], False, True)
                            bk_b_d, bk_t_d = fb_d, ft_d
                            if b_info.get("spread"):
                                pt, hp, ap = b_info["spread"]
                                bk_b_d = ah_to_mm(pt, hp, ap) if fh_d else ah_to_mm(-pt, ap, hp)
                            if b_info.get("total"):
                                tpt, ovp, unp = b_info["total"]
                                bk_t_d = total_to_mm(tpt, ovp, unp)
                            vd = ai_verdict(rd["mat"], fav_d, dog_d, fh_d, fb_d, bk_b_d, ft_d, bk_t_d)
                            ab_m = match_ab_tip(ab_tips, m["home"], m["away"])
                            ab_str = f"{ab_m['pick']} ({ab_m['raw']})" if ab_m else "-"
                            is_agree = bool(ab_m and (ab_m["pick"].lower() in pred_side.lower() or (ab_m["pick"] in ("Over", "Under") and ab_m["pick"].lower() in vd["t_pick"].lower())))
                            agree = "✅ AGREE" if is_agree else ("⚠️ DISAGREE" if ab_m else "-")
    
                            best_ev = max(vd.get("b_ev", 0.0), vd.get("t_ev", 0.0), 0.0)
                            has_strong_pick = ("ရွေးရန်" in vd["b_pick"] or "ရွေးရန်" in vd["t_pick"] or "Value" in vd["b_pick"] or "Value" in vd["t_pick"])
                            rank_score = (best_p * 100.0) + (best_ev * 80.0) + (10.0 if is_agree else 0.0) + (4.0 if has_strong_pick else 0.0)
    
                            if rank_score >= 68:
                                tier = "🔥 S-Tier (အားအကောင်းဆုံး)"
                            elif rank_score >= 58:
                                tier = "⭐ A-Tier (ရွေးချယ်ရန်သင့်)"
                            else:
                                tier = "✅ B-Tier (စောင့်ကြည့်ရန်)"
    
                            picks.append({
                                "RankScore": rank_score,
                                "အဆင့် (Tier)": tier,
                                "Date/Time (MMT)": f"{m.get('date', '')} {m.get('time_mmt', m.get('utc', '')[11:16])}",
                                "League": c_code,
                                "Match": f"{m['home']} vs {m['away']}",
                                "1X2 Pick": pred_side,
                                "Win %": f"{round(best_p*100)}%",
                                "AI Body Pick (ဘော်ဒီ)": f"{vd['b_pick']} [{bk_b_d}]",
                                "AI Goal Pick (ဂိုးပေါင်း)": f"{vd['t_pick']} [{bk_t_d}]",
                                "AsianBookie": ab_str,
                                "Consensus": agree
                            })
                    except Exception as ex:
                        err_logs.append(f"{l_name}: {ex}")
                    prog.progress((idx + 1) / max(len(sel_lgs), 1))
    
                if err_logs:
                    st.warning("API / Data သတိပေးချက်များ: " + " | ".join(err_logs))
    
                picks.sort(key=lambda x: x["RankScore"], reverse=True)
                st.session_state["daily_raw_picks"] = [dict(x) for x in picks]

                top_picks = picks[:top_n]
                if top_picks:
                    for idx_r, p in enumerate(top_picks, start=1):
                        p["#"] = f"#{idx_r}"
                        p.pop("RankScore", None)
                    cols_order = ["#", "အဆင့် (Tier)", "Date/Time (MMT)", "League", "Match", "1X2 Pick", "Win %", "AI Body Pick (ဘော်ဒီ)", "AI Goal Pick (ဂိုးပေါင်း)", "AsianBookie", "Consensus"]
                    ordered_picks = [{k: p[k] for k in cols_order if k in p} for p in top_picks]
                    st.table(ordered_picks)
                else:
                    st.info(f"စစ်ဆေးပြီးပွဲစဉ် ({scanned_cnt} ပွဲ) အနက် သတ်မှတ်ရက် ({sel_date_str or 'All'}) နှင့် Min Confidence ({min_conf}%) အတွင်း ကိုက်ညီသောပွဲ မတွေ့ပါ။ ('Date ဖြင့်ရွေးမည်' ကို ဖြုတ်၍ သို့မဟုတ် Min Confidence % ကို လျှော့၍ ပြန်စမ်းကြည့်ပါ)")
    
            st.divider()
            st.subheader("📊 Recent Completed Matches Accuracy & Miss Diagnosis")
            d_acc_cols = st.columns([2, 1, 1])
            diag_lg = d_acc_cols[0].selectbox("စစ်ဆေးလိုသော League ရွေးပါ", list(LEAGUES.keys()), key="diag_lg")
            test_cnt = d_acc_cols[1].selectbox("စစ်ဆေးမည့် ပွဲအရေအတွက်", [15, 25, 40], index=1, key="diag_cnt")
            hc_thresh = d_acc_cols[2].slider("High-Conf % သတ်မှတ်ချက်", 50, 65, 55, key="diag_hc")
    
            if st.button("🔍 Run Accuracy & Miss Report", key="run_diag"):
                d_code = LEAGUES[diag_lg]
                try:
                    _, d_done, _ = load_auto(token, d_code, int(season_in))
                    if len(d_done) >= test_cnt + 10:
                        test_set = d_done[-test_cnt:]
                        train_base = d_done[:-test_cnt]
                        rep_rows = []
                        hit_all, hc_tot, hc_hit, ou_hit = 0, 0, 0, 0
                        for idx, tm in enumerate(test_set):
                            hist_slice = train_base + test_set[:idx]
                            rd = compute_model(hist_slice, tm["home"], tm["away"], int(form_n), None, wf_pct/100.0, wh_pct/100.0, h_boost, dc_rho)
                            probs = {"1": rd["hw"], "X": rd["dr"], "2": rd["aw"]}
                            p_code = max(probs, key=probs.get)
                            p_val = probs[p_code]
                            act = "1" if tm["hg"] > tm["ag"] else ("X" if tm["hg"] == tm["ag"] else "2")
                            is_win = (p_code == act)
                            if is_win:
                                hit_all += 1
    
                            is_hc = (p_val * 100.0 >= hc_thresh)
                            if is_hc:
                                hc_tot += 1
                                if is_win:
                                    hc_hit += 1
    
                            ou_pick = "Over 2.5" if rd["o25"] >= 0.5 else "Under 2.5"
                            ou_act = "Over 2.5" if (tm["hg"] + tm["ag"]) > 2 else "Under 2.5"
                            if ou_pick == ou_act:
                                ou_hit += 1
    
                            rep_rows.append({
                                "Date": tm["date"],
                                "Match": f"{tm['home']} vs {tm['away']}",
                                "Score": f"{tm['hg']}-{tm['ag']}",
                                "AI Pick": f"{p_code} ({round(p_val*100)}%)" + (" 🔥" if is_hc else ""),
                                "Result": f"{act} ({'✅' if is_win else '❌'})",
                                "O/U 2.5": f"{ou_pick} ({'✅' if ou_pick == ou_act else '❌'})",
                                "Diagnosis": diagnose_miss(rd, p_code, p_val, tm["hg"], tm["ag"])
                            })
    
                        m_cols = st.columns(3)
                        m_cols[0].metric(f"Overall 1X2 ({test_cnt} ပွဲ)", f"{round((hit_all/test_cnt)*100)}% ({hit_all}/{test_cnt})")
                        hc_pct_str = f"{round((hc_hit/hc_tot)*100)}% ({hc_hit}/{hc_tot})" if hc_tot > 0 else "0% (0/0)"
                        m_cols[1].metric(f"🔥 High-Conf ({hc_thresh}%+)", hc_pct_str)
                        m_cols[2].metric(f"⚽ Over/Under 2.5", f"{round((ou_hit/test_cnt)*100)}% ({ou_hit}/{test_cnt})")
                        st.table(rep_rows)
                    else:
                        st.warning(f"Accuracy စစ်ဆေးရန် ပွဲပြီးရလဒ် အနည်းဆုံး {test_cnt + 10} ပွဲ လိုအပ်ပါသည်။")
                except Exception as e:
                    st.error(f"Error: {e}")

with t_mm:
    st.subheader("🇲🇲 မြန်မာကြေး ပြောင်းလဲတွက်ချက်မှုနှင့် Odds Movement Report")
    
    sel_league_mm = st.selectbox("လိဂ်ရွေးချယ်ပါ (Live Odds ဆွဲယူရန်)", list(LEAGUES.keys()), key="mm_lg")
    odds_key = get_odds_token()
    live_events = get_live_odds_events(odds_key, sel_league_mm) if odds_key else []
    
    event_map = {"-- ကိုယ်တိုင်ရိုက်ထည့်မည် (Manual Input) --": None}
    for ev in live_events:
        lbl = f"{ev.get('home_team')} vs {ev.get('away_team')}"
        event_map[lbl] = ev

    chosen_match = st.selectbox("ပွဲစဉ်ရွေးချယ်ပါ (Auto-Fill Close Odds)", list(event_map.keys()), key="mm_ev")
    
    def_ah_l, def_ah_o, def_ou_l, def_ou_o = -0.75, 1.90, 2.50, 1.90
    match_title = "Home vs Away"
    if event_map[chosen_match] is not None:
        match_title = chosen_match
        def_ah_l, def_ah_o, def_ou_l, def_ou_o = extract_live_mm_inputs(event_map[chosen_match])

    match_label = st.text_input("ပွဲစဉ်အမည်", value=match_title, key="mm_lbl")
    
    c_body, c_goal = st.columns(2)
    with c_body:
        st.markdown("**1. Body (Asian Handicap) ကြေးအတက်အကျ**")
        b_open_line = st.number_input("ဖွင့်ကြေး Line (Open)", value=def_ah_l, step=0.25, key="bol")
        b_open_odds = st.number_input("ဖွင့်ကြေး Odds (Open)", value=1.95, step=0.01, key="boo")
        b_close_line = st.number_input("လက်ရှိ/ပိတ်ကြေး Line (Close)", value=def_ah_l, step=0.25, key="bcl")
        b_close_odds = st.number_input("လက်ရှိ/ပိတ်ကြေး Odds (Close)", value=def_ah_o, step=0.01, key="bco")

    with c_goal:
        st.markdown("**2. Goal (Over/Under) ကြေးအတက်အကျ**")
        g_open_line = st.number_input("ဖွင့်ကြေး ဂိုးပေါင်း (Open)", value=def_ou_l, step=0.25, key="gol")
        g_open_odds = st.number_input("ဖွင့်ကြေး Over Odds (Open)", value=1.95, step=0.01, key="goo")
        g_close_line = st.number_input("လက်ရှိ/ပိတ်ကြေး ဂိုးပေါင်း (Close)", value=def_ou_l, step=0.25, key="gcl")
        g_close_odds = st.number_input("လက်ရှိ/ပိတ်ကြေး Over Odds (Close)", value=def_ou_o, step=0.01, key="gco")

    if st.button("📊 Analysis Report ထုတ်မည်", type="primary", key="btn_mm_rep"):
        b_res = analyze_odds_movement(b_open_line, b_open_odds, b_close_line, b_close_odds, is_goal=False)
        g_res = analyze_odds_movement(g_open_line, g_open_odds, g_close_line, g_close_odds, is_goal=True)
        
        st.divider()
        st.markdown(f"### 📋 Odds Movement Report: **{match_label}**")
        report_data = [
            {"အမျိုးအစား": "Body (Handicap)", "ဖွင့်ကြေး (Open MM)": b_res["mm_open"], "ပိတ်ကြေး (Close MM)": b_res["mm_close"], "Prob ပြောင်းလဲမှု": f"{b_res['prob_shift']:+.1f}%", "အခြေအနေ": b_res["signal"]},
            {"အမျိုးအစား": "Goal (Over/Under)", "ဖွင့်ကြေး (Open MM)": g_res["mm_open"], "ပိတ်ကြေး (Close MM)": g_res["mm_close"], "Prob ပြောင်းလဲမှု": f"{g_res['prob_shift']:+.1f}%", "အခြေအနေ": g_res["signal"]}
        ]
        st.table(report_data)
        st.info(f"**Body သုံးသပ်ချက်:** {b_res['verdict']}")
        st.success(f"**Goal သုံးသပ်ချက်:** {g_res['verdict']}")

with t_top:
    st.subheader("🏆 တစ်ရက်တာ အမြင့်ဆုံး ခန့်မှန်းချက် (Top 12-15) နှင့် မှန်ကန်မှု Analysis")
    
    if "saved_top_picks" not in st.session_state:
        st.session_state["saved_top_picks"] = []

    c_set1, c_set2 = st.columns([1, 1])
    with c_set1:
        top_limit = st.radio("ရွေးထုတ်မည့် ပွဲအရေအတွက်", [12, 15], index=1, horizontal=True)
    with c_set2:
        if st.button("📥 Daily Picks မှ ထိပ်တန်းပွဲများ ဆွဲထုတ်မှတ်သားမည်", type="primary"):
            raw_list = st.session_state.get("daily_raw_picks", [])
            if raw_list:
                # Sort by Win % or RankScore and take top 12 or 15
                formatted_raw = []
                for r in raw_list:
                    win_num = float(str(r.get("Win %", "0")).replace("%", ""))
                    formatted_raw.append({
                        "match": r.get("Match", "Unknown"),
                        "pick": f"{r.get('1X2 Pick', '-')} | {r.get('AI Body Pick (ဘော်ဒီ)', '-')}",
                        "mm_line": r.get("AI Goal Pick (ဂိုးပေါင်း)", "-"),
                        "conf": win_num
                    })
                top_selected = filter_top_daily_picks(formatted_raw, top_n=top_limit)
                for m in top_selected:
                    if not any(x["match"] == m["match"] for x in st.session_state["saved_top_picks"]):
                        st.session_state["saved_top_picks"].append({
                            "match": m["match"],
                            "pick": m["pick"],
                            "mm_line": m["mm_line"],
                            "conf": m["conf"],
                            "result": "Pending"
                        })
                st.success(f"ထိပ်တန်း {len(top_selected)} ပွဲကို Session Memory ထဲသို့ မှတ်သားပြီးပါပြီ။")
            else:
                st.warning("Daily Picks Tab တွင် '🚀 Analyze & Rank Best Daily Picks' ကို အရင်နှိပ်ပေးပါ။")

    with st.expander("➕ ပွဲစဉ် ကိုယ်တိုင်ထပ်ဖြည့်ရန် (Manual Add to Memory)"):
        m_name = st.text_input("ပွဲစဉ် (ဥပမာ - Liverpool vs Everton)", key="man_m")
        m_pick = st.text_input("ရွေးချယ်မှု (ဥပမာ - Liverpool -1.0 / Over 2.5)", key="man_p")
        m_conf = st.slider("ခန့်မှန်းချက် Confidence %", 50.0, 95.0, 72.0, step=0.5, key="man_c")
        if st.button("Memory ထဲသို့ ထည့်မည်", key="btn_man_add") and m_name:
            st.session_state["saved_top_picks"].append({
                "match": m_name, "pick": m_pick, "mm_line": m_pick, "conf": m_conf, "result": "Pending"
            })
            st.rerun()

    st.divider()
    saved_list = st.session_state["saved_top_picks"]
    
    if saved_list:
        st.markdown("### 📋 မှတ်သားထားသော ထိပ်တန်းပွဲစဉ်များ (အသေးစိတ် စစ်ဆေးရန် & ရလဒ်မှတ်ရန်)")
        for idx, item in enumerate(saved_list):
            col_a, col_b, col_c, col_d = st.columns([3, 2, 1.5, 2])
            col_a.write(f"**{idx+1}. {item['match']}**")
            col_b.write(f"Pick: `{item['pick']}`")
            col_c.write(f"Conf: **{item['conf']}%**")
            new_res = col_d.selectbox(
                "ရလဒ်", ["Pending", "Win", "Loss"],
                index=["Pending", "Win", "Loss"].index(item["result"]),
                key=f"res_sel_{idx}", label_visibility="collapsed"
            )
            st.session_state["saved_top_picks"][idx]["result"] = new_res

        st.divider()
        rep = compute_session_accuracy(saved_list)
        st.markdown("### 📊 မှန်ကန်မှု ရာခိုင်နှုန်း (Accuracy Analysis Report)")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("စုစုပေါင်း ရွေးချယ်ပွဲ", f"{rep['total']} ပွဲ")
        m2.metric("အနိုင် / အရှုံး", f"{rep['wins']} W - {rep['losses']} L")
        m3.metric("မှန်ကန်မှု (Accuracy)", f"{rep['accuracy']}%")
        m4.metric("စောင့်ဆိုင်းဆဲ (Pending)", f"{rep['pending']} ပွဲ")

        st.info(
            f"💡 **Model Performance Insight:** အနိုင်ရပွဲများ၏ ပျမ်းမျှ Confidence မှာ **{rep['avg_win_conf']}%** ဖြစ်ပြီး "
            f"ရှုံးနိမ့်ပွဲများ၏ ပျမ်းမျှ Confidence မှာ **{rep['avg_loss_conf']}%** ဖြစ်ပါသည်။"
        )
        
        if st.button("🗑️ Session Memory ကို ရှင်းလင်းမည် (Reset List)"):
            st.session_state["saved_top_picks"] = []
            st.rerun()
