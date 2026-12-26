import datetime, time, streamlit as st
from engine import LEAGUES, ah_to_mm, ai_verdict, compute_model, diagnose_miss, eval_ah, fair_mm_line, get_h2h_list, get_live_odds_events, get_odds_token, get_token, load_auto, match_bookie_odds, mm_stats, parse_mm, total_to_mm

st.set_page_config(page_title="Football Pro Dashboard (AI Value Advisor)", layout="wide")
st.title("Football Pro Analysis & AI Betting Value Advisor")
st.session_state.setdefault("sb_hb", 1.03)
st.session_state.setdefault("sb_dc", -0.05)

def apply_preset(hb, dc):
    st.session_state["sb_hb"], st.session_state["sb_dc"] = hb, dc

with st.sidebar:
    st.header("Settings & API Keys")
    token = st.text_input("Football-Data API Token", value=get_token(), type="password", key="sb_tok").strip()
    odds_key = st.text_input("The Odds API Key (Live Bookie)", value=get_odds_token(), type="password", key="sb_ok").strip()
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

t_single, t_daily = st.tabs(["Single Match & AI Value Advisor", "Daily Top Picks & Accuracy Report"])

with t_daily:
    st.subheader("Daily Top Picks & AI Value Suggestion (12 Leagues)")
    sel_lgs = st.multiselect("စကင်ဖတ်မည့် League များ ရွေးချယ်ပါ", list(LEAGUES.keys()), default=list(LEAGUES.keys())[:6], key="d_lgs")
    dc1, dc2 = st.columns(2)
    tdate = dc1.date_input("ရက်စွဲ (Date)", value=datetime.date.today(), key="d_dt")
    mprob = dc2.slider("အနည်းဆုံး နိုင်ခြေ %", 35, 80, 45, 5, key="d_mp")
    if st.button("Daily Top Picks စကင်ဖတ်မည်", type="primary", key="d_bt") and sel_lgs:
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
                            fb = fair_mm_line(rd["mat"], True, fh_d)
                            ft = fair_mm_line(rd["mat"], False, True)
                            bk = match_bookie_odds(bk_evs, m["home"], m["away"])
                            bk_str, ai_sug = "-", f"{tp} (Model)"
                            if bk.get("spread"):
                                pt, hp, ap = bk["spread"]
                                bk_b = ah_to_mm(pt, hp, ap) if fh_d else ah_to_mm(-pt, ap, hp)
                                bk_str = f"{fav_d} {bk_b}"
                                v = ai_verdict(rd["mat"], fav_d, dog_d, fh_d, fb, bk_b, ft, ft)
                                ai_sug = f"{v['b_pick']} ({v['b_ev']*100:+.1f}%)"
                            acode = ("1" if m["hg"] > m["ag"] else ("X" if m["hg"] == m["ag"] else "2")) if is_fin else ""
                            ok1 = (pcode == acode) if is_fin else None
                            okou = ((rd["o25"] >= 0.5) == ((m["hg"] + m["ag"]) > 2)) if is_fin else None
                            picks.append({"League": lc, "Time": m["utc"][11:16], "Match": f"{m['home']} vs {m['away']}", "Model Fair": f"{fav_d} {fb}", "Bookie Line": bk_str, "AI Suggestion": ai_sug, "Win %": round(tprob*100, 1), "Actual": f"{m['hg']}-{m['ag']} ({acode})" if is_fin else m["status"], "Check": ("PASS" if ok1 else "MISS") if is_fin else "WAIT", "Report": diagnose_miss(rd, pcode, tprob, m["hg"], m["ag"]) if is_fin else "Upcoming", "_fin": is_fin, "_ok1": ok1, "_okou": okou})
            except Exception as e:
                st.caption(f"{lc}: {e}")
            prog.progress((i + 1) / len(sel_lgs)); time.sleep(0.25)
        if picks:
            picks.sort(key=lambda x: x["Win %"], reverse=True)
            fin = [p for p in picks if p["_fin"]]
            if fin:
                h1, hou, ms = sum(1 for p in fin if p["_ok1"]), sum(1 for p in fin if p["_okou"]), [p for p in fin if not p["_ok1"]]
                k1, k2, k3 = st.columns(3)
                k1.metric("1X2 Accuracy", f"{(h1/len(fin))*100:.1f}% ({h1}/{len(fin)})"); k2.metric("O/U 2.5 Accuracy", f"{(hou/len(fin))*100:.1f}% ({hou}/{len(fin)})"); k3.metric("Missed", f"{len(ms)} ပွဲ")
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
            res = compute_model(done, ht, at, int(form_n), h2h, wf_pct/100.0, wh_pct/100.0, h_boost, dc_rho)
            st.subheader("2. Potential Winning Result")
            k1, k2, k3, k4 = st.columns(4)
            k1.metric(f"{ht} Win", f"{res['hw']*100:.1f}%"); k2.metric("Draw", f"{res['dr']*100:.1f}%"); k3.metric(f"{at} Win", f"{res['aw']*100:.1f}%"); k4.metric("Best Score", f"{res['bsc'][0]}-{res['bsc'][1]} ({res['bp']*100:.1f}%)")
            g1, g2, g3, g4 = st.columns(4)
            g1.metric("Over 2.5", f"{res['o25']*100:.1f}%"); g2.metric("Under 2.5", f"{(1-res['o25'])*100:.1f}%"); g3.metric("BTTS Yes", f"{res['btts']*100:.1f}%"); g4.metric("BTTS No", f"{(1-res['btts'])*100:.1f}%")
            st.caption(f"xG: {ht} {res['lh']:.2f} - {res['la']:.2f} {at}")

            st.subheader("3. Model Fair Line vs Bookie Odds & AI Suggestion")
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
            if bk: c_cmp2.success(f"Bookie Live ({bk['bookmaker']}): ဘော်ဒီ **{fav} {bk_body}** | ဂိုးပေါင်း **{bk_tot}**")
            else: c_cmp2.warning("Bookie Live Odds: Sidebar တွင် ODDS_API_KEY ထည့်ပါ သို့မဟုတ် အောက်တွင် ကိုယ်တိုင်ရိုက်ထည့်ပါ")
