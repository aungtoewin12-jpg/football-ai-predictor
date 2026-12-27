import datetime, time, streamlit as st
from engine import LEAGUES, ah_to_mm, ai_verdict, compute_model, diagnose_miss, eval_ah, fair_mm_line, fetch_asianbookie_html, get_h2h_list, get_live_odds_events, get_odds_token, get_token, load_auto, match_ab_tip, match_bookie_odds, mm_stats, parse_asianbookie_tips, parse_mm, total_to_mm

st.set_page_config(page_title="Football Pro Dashboard (AI + AsianBookie)", layout="wide")
st.title("Football Pro Analysis & AsianBookie Consensus Advisor")
st.session_state.setdefault("sb_hb", 1.03)
st.session_state.setdefault("sb_dc", -0.05)

def apply_preset(hb, dc):
    st.session_state["sb_hb"], st.session_state["sb_dc"] = hb, dc

with st.sidebar:
    st.header("Settings & API Keys")
    token = st.text_input("Football-Data API Token", value=get_token(), type="password", key="sb_tok").strip()
    odds_key = st.text_input("The Odds API Key (Asian/EU)", value=get_odds_token(), type="password", key="sb_ok").strip()
    season = st.number_input("Season", 2020, 2030, 2026, 1, key="sb_yr")
    form_n = st.slider("Current Form Games", 3, 10, 5, key="sb_fn")
    prev_yr = st.slider("H2H Past Seasons", 0, 3, 2, key="sb_py")
    wf_pct = st.slider("Form Weight (%)", 0, 60, 30, 5, key="sb_wf")
    wh_pct = st.slider("H2H Weight (%)", 0, 40, 15, 5, key="sb_wh")
    p1, p2 = st.columns(2)
    p1.button("Normal", on_click=apply_preset, args=(1.03, -0.05), use_container_width=True)
    p2.button("Neutral", on_click=apply_preset, args=(1.00, -0.05), use_container_width=True)
    p3, p4 = st.columns(2)
    p3.button("Strong Home", on_click=apply_preset, args=(1.08, -0.04), use_container_width=True)
    p4.button("Tight Derby", on_click=apply_preset, args=(1.02, -0.10), use_container_width=True)
    h_boost = st.slider("Home Advantage Factor", 0.95, 1.15, step=0.01, key="sb_hb")
    dc_rho = st.slider("Dixon-Coles Draw Adj (ρ)", -0.15, 0.05, step=0.01, key="sb_dc")

if not token:
    st.info("ဘယ်ဘက် Sidebar (>> ခလုတ်) ကိုဖွင့်ပြီး Football-Data API Token ထည့်ပါ။")
    st.stop()

t_single, t_daily, t_pro = st.tabs(["Single Match & Asian Bookies", "Daily Top 3 / Top 5 & AsianBookie Compare","Pro Analysis"])

with t_daily:
    st.subheader("AI Model vs AsianBookie.com နှိုင်းယှဉ်ချက် & Top 3 / Top 5 ရွေးထုတ်မှု")
    sel_lgs = st.multiselect("စကင်ဖတ်မည့် League များ ရွေးချယ်ပါ", list(LEAGUES.keys()), default=list(LEAGUES.keys())[:6], key="d_lgs")
    dc1, dc2, dc3 = st.columns(3)
    tdate = dc1.date_input("ရက်စွဲ (Date)", value=datetime.date.today(), key="d_dt")
    mprob = dc2.slider("အနည်းဆုံး နိုင်ခြေ %", 35, 80, 45, 5, key="d_mp")
    top_k = dc3.radio("ထိပ်ဆုံး ရွေးထုတ်မည့် အရေအတွက်", [3, 5], horizontal=True, key="d_tk")
    with st.expander("AsianBookie.com Tips (Auto-Fetch သို့မဟုတ် ကိုယ်တိုင် Paste ချရန်)", expanded=False):
        ab_paste = st.text_area("AsianBookie site မှ Tips များကို Copy (Ctrl+A, Ctrl+C) လုပ်ပြီး ဒီနေရာမှာ Paste ချနိုင်ပါသည်", height=80, key="d_ab")
    if st.button(f"စကင်ဖတ်ပြီး Top {top_k} ရွေးထုတ်မည်", type="primary", key="d_bt") and sel_lgs:
        raw_ab = ab_paste.strip() if ab_paste.strip() else fetch_asianbookie_html()
        ab_tips = parse_asianbookie_tips(raw_ab)
        st.caption(f"AsianBookie Tips: {len(ab_tips)} ပွဲ ဖတ်ယူရရှိပါသည်" if ab_tips else "AsianBookie Auto-Fetch: တိုက်ရိုက်ဖတ်ခွင့် ကန့်သတ်ထားပါသည် (အပေါ်ရှိ Box ထဲတွင် Copy/Paste ချ၍ နှိုင်းယှဉ်နိုင်ပါသည်)")
        picks, ndates, prog = [], [], st.progress(0)
        for i, ln in enumerate(sel_lgs):
            lc = LEAGUES[ln]
            try:
                am, dm, _ = load_auto(token, lc, int(season))
                bk_evs = get_live_odds_events(odds_key, lc) if odds_key else []
                ndates.extend([m["date"] for m in am if m["date"] >= str(tdate) and m["status"] in ("SCHEDULED", "TIMED", "IN_PLAY", "PAUSED")])
                for m in [x for x in am if x["date"] == str(tdate)]:
                    is_fin = m["status"] == "FINISHED" and m["hg"] is not None
                    base_dm = [x for x in dm if x["utc"] < m["utc"]] if is_fin else dm
                    if len(base_dm) >= 15:
                        rd = compute_model(base_dm, m["home"], m["away"], int(form_n), [x for x in base_dm if {x["home"], x["away"]} == {m["home"], m["away"]}], wf_pct/100.0, wh_pct/100.0, h_boost, dc_rho)
                        pcode, tp, tprob = max([("1", f"{m['home']} (1)", rd["hw"]), ("X", "Draw (X)", rd["dr"]), ("2", f"{m['away']} (2)", rd["aw"])], key=lambda x: x[2])
                        if tprob * 100 >= mprob:
                            fh_d = rd["hw"] >= rd["aw"]
                            fav_d, dog_d = (m["home"], m["away"]) if fh_d else (m["away"], m["home"])
                            fb, ft = fair_mm_line(rd["mat"], True, fh_d), fair_mm_line(rd["mat"], False, True)
                            bk = match_bookie_odds(bk_evs, m["home"], m["away"])
                            body_sug = f"ဘော်ဒီ: {fav_d} (Fair {fb})"
                            goal_sug = f"ဂိုးပေါ် Over 2.5 ({rd['o25']*100:.2f}%)" if rd["o25"] >= 0.52 else (f"ဂိုးအောက် Under 2.5 ({(1-rd['o25'])*100:.2f}%)" if rd["o25"] <= 0.48 else f"ဂိုးမျှခြေ (Fair {ft})")
                            ev_bonus = 0.0
                            if bk.get("spread"):
                                pt, hp, ap = bk["spread"]
                                bk_b = ah_to_mm(pt, hp, ap) if fh_d else ah_to_mm(-pt, ap, hp)
                                bk_t = total_to_mm(*bk["total"]) if bk.get("total") else ft
                                v = ai_verdict(rd["mat"], fav_d, dog_d, fh_d, fb, bk_b, ft, bk_t)
                                ev_bonus = max(0.0, v["b_ev"])
                                body_sug = f"{v['b_pick']} (EV {v['b_ev']*100:+.1f}%)" if "SKIP" not in v["b_pick"] else "ဘော်ဒီ ရှောင်ရန် (မျှခြေ)"
                                if bk.get("total"):
                                    goal_sug = f"{v['t_pick']} (EV {v['t_ev']*100:+.1f}%)" if "SKIP" not in v["t_pick"] else "ဂိုးပေါင်း ရှောင်ရန် (မျှခြေ)"
                            ab_m = match_ab_tip(ab_tips, m["home"], m["away"])
                            ab_pick_str, agree_str, ab_bonus = "-", "No AB Tip", 0.0
                            if ab_m:
                                ab_p = ab_m["pick"]
                                ab_pick_str = f"{ab_p} ({ab_m['raw']})" if ab_m["raw"] else ab_p
                                ai_target = m["home"] if pcode == "1" else (m["away"] if pcode == "2" else "Draw")
                                is_agree = (ab_p == ai_target) or (ab_p == "Over" and rd["o25"] >= 0.52) or (ab_p == "Under" and rd["o25"] <= 0.48)
                                agree_str = "AGREE (နှစ်ခုလုံးတူညီ)" if is_agree else "DISAGREE (ကွဲလွဲ)"
                                ab_bonus = 0.08 if is_agree else -0.02
                            acode = ("1" if m["hg"] > m["ag"] else ("X" if m["hg"] == m["ag"] else "2")) if is_fin else ""
                            ok1 = (pcode == acode) if is_fin else None
                            okou = ((rd["o25"] >= 0.5) == ((m["hg"] + m["ag"]) > 2)) if is_fin else None
                            picks.append({"League": lc, "Time": m["utc"][11:16], "Match": f"{m['home']} vs {m['away']}", "AI Body Pick (ဘော်ဒီ)": body_sug, "AI Goal Pick (ဂိုးပေါင်း)": goal_sug, "AsianBookie Tip": ab_pick_str, "Compare": agree_str, "Win %": f"{tprob*100:.2f}%", "Actual": f"{m['hg']}-{m['ag']} ({acode})" if is_fin else m["status"], "Check": ("PASS" if ok1 else "MISS") if is_fin else "WAIT", "_score": tprob + ev_bonus + ab_bonus, "_fin": is_fin, "_ok1": ok1, "_okou": okou})
            except Exception as e:
                st.caption(f"{lc}: {e}")
            prog.progress((i + 1) / len(sel_lgs)); time.sleep(0.25)
        if picks:
            picks.sort(key=lambda x: x["_score"], reverse=True)
            st.success(f"AI Model + AsianBookie နှိုင်းယှဉ်မှုအရ အကောင်းဆုံး Top {min(top_k, len(picks))} ရွေးချယ်မှု")
            st.table([{k: v for k, v in p.items() if not k.startswith("_")} for p in picks[:top_k]])
            fin = [p for p in picks if p["_fin"]]
            if fin:
                h1, hou, ms = sum(1 for p in fin if p["_ok1"]), sum(1 for p in fin if p["_okou"]), [p for p in fin if not p["_ok1"]]
                k1, k2, k3 = st.columns(3)
                k1.metric("1X2 Accuracy", f"{(h1/len(fin))*100:.2f}% ({h1}/{len(fin)})"); k2.metric("O/U 2.5 Accuracy", f"{(hou/len(fin))*100:.2f}% ({hou}/{len(fin)})"); k3.metric("Missed", f"{len(ms)} ပွဲ")
            st.markdown("#### ပွဲစဉ်အားလုံး နှိုင်းယှဉ်ဇယား (All Matched Fixtures)")
            st.table([{k: v for k, v in p.items() if not k.startswith("_")} for p in picks])
        else:
            st.warning(f"{tdate} တွင် ပွဲစဉ် မတွေ့ပါ" + (f" (အနီးဆုံးရက်စွဲ: {min(ndates)})" if ndates else ""))



with t_single:
    lname = st.selectbox("Select League (12 Leagues)", list(LEAGUES.keys()), key="s_lg")

    code = LEAGUES[lname]
    all_m, done, used_yr = load_auto(token, code, int(season))
    up = [m for m in all_m if m["status"] in ("SCHEDULED", "TIMED", "IN_PLAY", "PAUSED")]
    if not done:
        st.warning("ပြီးဆုံးပြီးသော ပွဲစဉ် မတွေ့သေးပါ။")
    else:
        teams = sorted({m["home"] for m in done} | {m["away"] for m in done})
        st.success(f"{lname} (Season {used_yr}) — ပြီးဆုံးပြီး {len(done)} ပွဲ | ကစားရန်ကျန် {len(up)} ပွဲ")
        st.subheader("1. Current Match Information")
        flabels = ["Manual Team Selection"] + [f"MD {m['md']} | {m['date']} {m['utc'][11:16]} UTC — {m['home']} vs {m['away']}" for m in up[:40]]
        pfix = st.selectbox("Upcoming / Live Fixtures", flabels, key="s_fx")
        
        if pfix != flabels[0]:
            sm = up[flabels.index(pfix) - 1]
            ht, at = sm["home"], sm["away"]
            st.info(f"Matchday {sm['md']} | {sm['date']} {sm['utc'][11:16]} UTC | {sm['status']}")
        else:
            c1, c2 = st.columns(2)
            ht, at = c1.selectbox("Home Team", teams, 0, key="s_ht"), c2.selectbox("Away Team", teams, 1 if len(teams) > 1 else 0, key="s_at")
        if ht != at:
            h2h = get_h2h_list(token, code, used_yr, prev_yr, all_m, done, ht, at)
            st.subheader("1.5 Head-to-Head (H2H) History")
            if h2h:
                def _comp_type(c_name):
                    cl = str(c_name).lower()
                    if any(w in cl for w in ("friend", "club friendly", "international friendly")):
                        return "Friendly"

                    if any(w in cl for w in ("cup", "fa ", "efl", "carabao", "copa", "coppa", "pokal", "coupe", "champions", "europa", "conference", "shield", "super")):
                        return "Cup / Intl"
                    return "League"

                f1, f2 = st.columns(2)
                comp_sel = f1.selectbox("ပြိုင်ပွဲအမျိုးအစား (Competition)", ["All", "League", "Cup / Intl", "Friendly"], key="h2h_comp_f")
                venue_sel = f2.selectbox("ကွင်းအခြေအနေ (Venue)", ["All Venues", f"{ht} Home Only", f"{at} Home Only"], key="h2h_ven_f")

                filtered_h2h = []
                for m in h2h:
                    ctype = _comp_type(m.get("comp", ""))
                    if comp_sel != "All" and ctype != comp_sel:
                        continue
                    if venue_sel == f"{ht} Home Only" and m["home"] != ht:
                        continue
                    if venue_sel == f"{at} Home Only" and m["home"] != at:
                        continue
                    filtered_h2h.append({
                        "Date": m["date"],
                        "Type": ctype,
                        "Competition": m.get("comp", "-"),
                        "Home": m["home"],
                        "Score": f"{m['hg']} - {m['ag']}",
                        "Away": m["away"]
                    })

                if filtered_h2h:
                    st.dataframe(filtered_h2h, use_container_width=True, hide_index=True)
                else:
                    st.info("ရွေးချယ်ထားသော Filter အတွက် H2H မှတ်တမ်း မရှိပါ။")
            else:
                st.info("လက်ရှိ ရာသီအတွင်း ထိပ်တိုက်တွေ့ဆုံမှု မှတ်တမ်း မရှိသေးပါ။")
            res = compute_model(done, ht, at, int(form_n), h2h, wf_pct/100.0, wh_pct/100.0, h_boost, dc_rho)
            st.subheader("2. Potential Winning Result")
            k1, k2, k3, k4 = st.columns(4)
            k1.metric(f"{ht} Win", f"{res['hw']*100:.2f}%"); k2.metric("Draw", f"{res['dr']*100:.2f}%"); k3.metric(f"{at} Win", f"{res['aw']*100:.2f}%"); k4.metric("Best Score", f"{res['bsc'][0]}-{res['bsc'][1]} ({res['bp']*100:.2f}%)")
            g1, g2, g3, g4 = st.columns(4)
            g1.metric("Over 2.5", f"{res['o25']*100:.2f}%"); g2.metric("Under 2.5", f"{(1-res['o25'])*100:.2f}%"); g3.metric("BTTS Yes", f"{res['btts']*100:.2f}%"); g4.metric("BTTS No", f"{(1-res['btts'])*100:.2f}%")
            st.caption(f"xG: {ht} {res['lh']:.2f} - {res['la']:.2f} {at}")
            st.subheader("3. Model Fair Line vs Asian Bookies & AI Suggestion")
            bk = {}
            if odds_key:
                try: bk = match_bookie_odds(get_live_odds_events(odds_key, code), ht, at)
                except Exception as e: st.caption(f"The Odds API: {e}")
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
            if bk: c_cmp2.success(f"Asian Primary ({bk['bookmaker']}): ဘော်ဒီ **{fav} {bk_body}** | ဂိုးပေါင်း **{bk_tot}**")
            else: c_cmp2.warning("Asian Bookie Odds: Sidebar တွင် ODDS_API_KEY ထည့်ပါ သို့မဟုတ် အောက်တွင် ကိုယ်တိုင်ရိုက်ထည့်ပါ")
            mc1, mc2, mc3, mc4 = st.columns(4)
            ob, cb = mc1.text_input("ဘော်ဒီ Fair Line", fb, key=f"ob_{mk}_{fh}"), mc2.text_input("ဘော်ဒီ Bookie ကြေး", bk_body, key=f"cb_{mk}_{fh}")
            ot, ct = mc3.text_input("ဂိုးပေါင်း Fair Line", ft, key=f"ot_{mk}"), mc4.text_input("ဂိုးပေါင်း Bookie ကြေး", bk_tot, key=f"ct_{mk}")
            verd = ai_verdict(res["mat"], fav, dog, fh, ob, cb, ot, ct)
            st.markdown("#### AI ရွေးချယ်မှု အကြံပြုချက် (AI Smart Suggestion)")
            if "STRONG" in verd["b_msg"] or "SLIGHT" in verd["b_msg"]: st.success(f"**ဘော်ဒီ အကြံပြုချက်:** {verd['b_msg']}")
            else: st.info(f"**ဘော်ဒီ အကြံပြုချက်:** {verd['b_msg']}")
            if "VALUE" in verd["t_msg"]: st.success(f"**ဂိုးပေါင်း အကြံပြုချက်:** {verd['t_msg']}")
            else: st.info(f"**ဂိုးပေါင်း အကြံပြုချက်:** {verd['t_msg']}")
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
            foh, fod, foa = round(min(50.0, max(1.05, 1.0/max(res["hw"], 0.02))), 2), round(min(50.0, max(1.05, 1.0/max(res["dr"], 0.02))), 2), round(min(50.0, max(1.05, 1.0/max(res["aw"], 0.02))), 2)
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
            f1.markdown(f"**{ht}** (GF: `{res['h_gf']:.2f}` | GA: `{res['h_ga']:.2f}`)"); f1.table([{"Date": m["date"], "Match": f"{m['home']} vs {m['away']}", "Score": f"{m['hg']}-{m['ag']}"} for m in reversed(res["h_rec"])])
            f2.markdown(f"**{at}** (GF: `{res['a_gf']:.2f}` | GA: `{res['a_ga']:.2f}`)"); f2.table([{"Date": m["date"], "Match": f"{m['home']} vs {m['away']}", "Score": f"{m['hg']}-{m['ag']}"} for m in reversed(res["a_rec"])])
            st.subheader(f"5. Head-to-Head History ({len(h2h)} Matches)")

# =====================================================================
# 🔬 PRO ANALYSIS TAB (Auto-Fetch API Teams + Auto-Calculate)
# =====================================================================
with t_pro:
    import os
    import requests
    import numpy as np
    from scipy.stats import poisson

    st.header("🔬 Pro Match Analysis (API Auto-Fill & Live Calculate)")
    st.caption("လိဂ်နှင့် အသင်းရွေးချယ်လိုက်သည်နှင့် API မှ ဂိုးပျမ်းမျှများကို အလိုအလျောက် ဆွဲယူတွက်ချက်ပေးပါမည်။")

    # ၁။ လိဂ်ရွေးချယ်ခြင်း (12 Leagues)
    PRO_LEAGUES = {
        "Premier League (PL)": "PL",
        "La Liga (PD)": "PD",
        "Bundesliga (BL1)": "BL1",
        "Serie A (SA)": "SA",
        "Ligue 1 (FL1)": "FL1",
        "Champions League (CL)": "CL",
        "Eredivisie (DED)": "DED",
        "Primeira Liga (PPL)": "PPL",
        "Championship (ELC)": "ELC",
        "Serie B (SB)": "SB",
        "Brasileirao (BSA)": "BSA",
        "MLS (MLS)": "MLS"
    }

    # API Token ယူခြင်း (st.secrets သို့မဟုတ် Environment Variable မှ အလိုအလျောက် ရှာဖွေမည်)
    api_token = ""
    try:
        api_token = st.secrets.get("FOOTBALL_DATA_TOKEN", "") or st.secrets.get("API_TOKEN", "")
    except Exception:
        pass
    if not api_token:
        api_token = os.environ.get("FOOTBALL_DATA_TOKEN", "")

    @st.cache_data(ttl=3600)
    def fetch_league_team_stats(league_code, token):
        if not token:
            return {}
        url = f"https://football-data.org{league_code}/standings"
        headers = {"X-Auth-Token": token}
        try:
            resp = requests.get(url, headers=headers, timeout=10)
            if resp.status_code != 200:
                return {}
            data = resp.json()
            team_stats = {}
            for standing in data.get("standings", []):
                if standing.get("type") == "TOTAL":
                    for row in standing.get("table", []):
                        t_name = row["team"]["name"]
                        played = row.get("playedGames", 0)
                        gf = row.get("goalsFor", 0)
                        ga = row.get("goalsAgainst", 0)
                        if played > 0:
                            team_stats[t_name] = {
                                "gf": round(gf / played, 2),
                                "ga": round(ga / played, 2)
                            }
                        else:
                            team_stats[t_name] = {"gf": 1.40, "ga": 1.40}
            return team_stats
        except Exception:
            return {}

    sel_col1, sel_col2 = st.columns([2, 1])
    with sel_col1:
        pro_lname = st.selectbox("Select League (လိဂ်ရွေးချယ်ပါ)", list(PRO_LEAGUES.keys()), key="pro_lg_select")
    with sel_col2:
        if not api_token:
            api_token = st.text_input("API Token (Secrets မရှိပါက ထည့်ပါ)", type="password", key="pro_manual_token")

    pro_lcode = PRO_LEAGUES[pro_lname]
    teams_data = fetch_league_team_stats(pro_lcode, api_token)
    team_names = sorted(list(teams_data.keys())) if teams_data else ["Arsenal", "Chelsea", "Liverpool", "Man City"]

    # ၂။ အသင်းရွေးချယ်ခြင်း (Dropdown) နှင့် Auto-filled Stats + xG
    p_col1, p_col2 = st.columns(2)
    with p_col1:
        st.subheader("🏠 Home Team")
        p_home = st.selectbox("Select Home Team", team_names, index=0, key="pro_h_select")
        auto_hgf = teams_data[p_home]["gf"] if p_home in teams_data else 1.80
        auto_hga = teams_data[p_home]["ga"] if p_home in teams_data else 1.00

        h_gf = st.number_input("Avg Goals For (API Auto)", 0.0, 5.0, float(auto_hgf), 0.05, key=f"pro_hgf_{p_home}")
        h_ga = st.number_input("Avg Goals Against (API Auto)", 0.0, 5.0, float(auto_hga), 0.05, key=f"pro_hga_{p_home}")
        h_xg = st.number_input("Avg xG (ဂိုးသွင်းနိုင်ခြေ - Optional)", 0.0, 5.0, float(auto_hgf), 0.05, key=f"pro_hxg_{p_home}")
        h_xga = st.number_input("Avg xGA (ဂိုးပေးရနိုင်ခြေ - Optional)", 0.0, 5.0, float(auto_hga), 0.05, key=f"pro_hxga_{p_home}")

    with p_col2:
        st.subheader("✈️ Away Team")
        default_away_idx = 1 if len(team_names) > 1 else 0
        p_away = st.selectbox("Select Away Team", team_names, index=default_away_idx, key="pro_a_select")
        auto_agf = teams_data[p_away]["gf"] if p_away in teams_data else 1.50
        auto_aga = teams_data[p_away]["ga"] if p_away in teams_data else 1.20

        a_gf = st.number_input("Avg Goals For (API Auto)", 0.0, 5.0, float(auto_agf), 0.05, key=f"pro_agf_{p_away}")
        a_ga = st.number_input("Avg Goals Against (API Auto)", 0.0, 5.0, float(auto_aga), 0.05, key=f"pro_aga_{p_away}")
        a_xg = st.number_input("Avg xG (ဂိုးသွင်းနိုင်ခြေ - Optional)", 0.0, 5.0, float(auto_agf), 0.05, key=f"pro_axg_{p_away}")
        a_xga = st.number_input("Avg xGA (ဂိုးပေးရနိုင်ခြေ - Optional)", 0.0, 5.0, float(auto_aga), 0.05, key=f"pro_axga_{p_away}")

    st.divider()

    # ၃။ Lineup & Injury Impact
    st.subheader("🏥 Lineup & Injury Impact (ပွဲထွက်လူစာရင်း အကျိုးသက်ရောက်မှု)")
    ic1, ic2, ic3, ic4 = st.columns(4)
    with ic1:
        h_att_out = st.checkbox(f"{p_home}: Key Attacker Out (-15%)", key="pro_hatt")
    with ic2:
        h_def_out = st.checkbox(f"{p_home}: Key Defender/GK Out (+15% Opp)", key="pro_hdef")
    with ic3:
        a_att_out = st.checkbox(f"{p_away}: Key Attacker Out (-15%)", key="pro_aatt")
    with ic4:
        a_def_out = st.checkbox(f"{p_away}: Key Defender/GK Out (+15% Opp)", key="pro_adef")

    st.divider()

    # ၄။ Odds Movement
    st.subheader("📈 Odds Movement & Value Check (1X2 Decimal Odds)")
    oc1, oc2, oc3 = st.columns(3)
    with oc1:
        p_target = st.selectbox("Target Outcome (စစ်ဆေးလိုသည့်ဘက်)", ["Home Win", "Draw", "Away Win"], key="pro_target")
    with oc2:
        p_open = st.number_input("Opening Odds (စဖွင့်ကြေး)", 1.01, 25.0, 1.95, 0.01, key="pro_open")
    with oc3:
        p_curr = st.number_input("Current Odds (လက်ရှိကြေး)", 1.01, 25.0, 1.80, 0.01, key="pro_curr")

    st.divider()

    # =================================================================
    # ⚡ AUTO CALCULATION ENGINE
    # =================================================================
    w_h_for = (h_gf * 0.4) + (h_xg * 0.6) if h_xg > 0 else h_gf
    w_h_ag = (h_ga * 0.4) + (h_xga * 0.6) if h_xga > 0 else h_ga
    w_a_for = (a_gf * 0.4) + (a_xg * 0.6) if a_xg > 0 else a_gf
    w_a_ag = (a_ga * 0.4) + (a_xga * 0.6) if a_xga > 0 else a_ga

    lg_avg = 1.45
    lam_h = (w_h_for / lg_avg) * (w_a_ag / lg_avg) * lg_avg * 1.10
    lam_a = (w_a_for / lg_avg) * (w_h_ag / lg_avg) * lg_avg

    if h_att_out: lam_h *= 0.85
    if h_def_out: lam_a *= 1.15
    if a_att_out: lam_a *= 0.85
    if a_def_out: lam_h *= 1.15

    max_g = 9
    matrix = np.zeros((max_g, max_g))
    for i in range(max_g):
        for j in range(max_g):
            matrix[i, j] = poisson.pmf(i, lam_h) * poisson.pmf(j, lam_a)

    prob_h = np.sum(np.tril(matrix, -1)) * 100
    prob_d = np.sum(np.diag(matrix)) * 100
    prob_a = np.sum(np.triu(matrix, 1)) * 100
    prob_o25 = sum(matrix[i, j] for i in range(max_g) for j in range(max_g) if i + j > 2.5) * 100
    prob_btts = sum(matrix[i, j] for i in range(max_g) for j in range(max_g) if i > 0 and j > 0) * 100
    fair_ah = lam_h - lam_a

    best_idx = np.unravel_index(np.argmax(matrix), matrix.shape)
    best_score = f"{best_idx[0]}-{best_idx[1]}"
    best_score_prob = matrix[best_idx] * 100

    sel_prob = prob_h if p_target == "Home Win" else (prob_d if p_target == "Draw" else prob_a)
    open_imp = (1.0 / p_open) * 100
    curr_imp = (1.0 / p_curr) * 100
    shift = curr_imp - open_imp
    edge = sel_prob - curr_imp

    if edge >= 5.0 and shift >= 3.0:
        signal = "🔥 TOP PICK (High Value + Sharp Money)"
    elif edge >= 5.0:
        signal = "✅ VALUE BET (AI Edge > 5%)"
    elif shift >= 5.0:
        signal = "⚡ STEAM MOVE (Heavy Market Drop)"
    elif edge < -5.0:
        signal = "❌ OVERVALUED (Avoid)"
    else:
        signal = "⚖️ FAIR MARKET"

    st.success(f"### 🤖 Live Pro Analysis: {p_home} vs {p_away} (Best Score: {best_score} • {best_score_prob:.1f}%)")
    
    r1, r2, r3, r4 = st.columns(4)
    r1.metric("Adjusted xG (Lambda)", f"{lam_h:.2f} - {lam_a:.2f}")
    r2.metric("1X2 Probabilities", f"{prob_h:.1f}% | {prob_d:.1f}% | {prob_a:.1f}%")
    r3.metric("Over 2.5 / BTTS", f"{prob_o25:.1f}% / {prob_btts:.1f}%")
    r4.metric("Fair Line (Home)", f"{fair_ah:+.2f}")

    st.markdown("#### 💰 Market Value & Smart Money")
    v1, v2, v3, v4 = st.columns(4)
    v1.metric(f"AI Prob ({p_target})", f"{sel_prob:.1f}%")
    v2.metric("Market Implied Prob", f"{curr_imp:.1f}%", f"{shift:+.1f}% Shift")
    v3.metric("AI Value Edge", f"{edge:+.1f}%")
    v4.info(f"**Signal:** {signal}")




