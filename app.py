import datetime, time, streamlit as st
from engine import LEAGUES, compute_model, diagnose_miss, eval_ah, fair_mm_line, get_h2h_list, get_token, load_auto, mm_stats, parse_mm

st.set_page_config(page_title="Football Pro Dashboard (12 Leagues)", layout="wide")
st.title("Football Pro Analysis & Advanced Odds Dashboard")

st.session_state.setdefault("sb_hb", 1.03)
st.session_state.setdefault("sb_dc", -0.05)

def apply_preset(hb_val, dc_val):
    st.session_state["sb_hb"] = hb_val
    st.session_state["sb_dc"] = dc_val

def run_daily_scan(token, season, sel_lgs, tdate, mprob, form_n, wf_pct, wh_pct, h_boost, dc_rho):
    picks, ndates, prog = [], [], st.progress(0)
    for i, ln in enumerate(sel_lgs):
        lc = LEAGUES[ln]
        try:
            am, dm, _ = load_auto(token, lc, int(season))
            ndates.extend([m["date"] for m in am if m["date"] >= str(tdate) and m["status"] in ("SCHEDULED", "TIMED", "IN_PLAY", "PAUSED")])
            for m in [x for x in am if x["date"] == str(tdate)]:
                pre_dm = [x for x in dm if x["utc"] < m["utc"]]
                if len(pre_dm) >= 15:
                    past_h2h = [x for x in pre_dm if {x["home"], x["away"]} == {m["home"], m["away"]}]
                    rd = compute_model(pre_dm, m["home"], m["away"], int(form_n), past_h2h, wf_pct/100.0, wh_pct/100.0, h_boost, dc_rho)
                    opts = [("1", f"{m['home']} (1)", rd["hw"]), ("X", "Draw (X)", rd["dr"]), ("2", f"{m['away']} (2)", rd["aw"])]
                    pcode, tp, tprob = max(opts, key=lambda x: x[2])
                    if tprob * 100 >= mprob:
                        bh, ba = rd["bsc"]
                        fair_b = fair_mm_line(rd["mat"], True, rd["hw"] >= rd["aw"])
                        fair_t = fair_mm_line(rd["mat"], False, True)
                        is_fin = m["status"] == "FINISHED" and m["hg"] is not None and m["ag"] is not None
                        if is_fin:
                            acode = "1" if m["hg"] > m["ag"] else ("X" if m["hg"] == m["ag"] else "2")
                            ok_1x2 = pcode == acode
                            ok_ou = (rd["o25"] >= 0.5) == ((m["hg"] + m["ag"]) > 2)
                            act_str = f"{m['hg']}-{m['ag']} ({acode})"
                            status_str = "PASS" if ok_1x2 else "MISS"
                            reason_str = diagnose_miss(rd, pcode, tprob, m["hg"], m["ag"])
                        else:
                            ok_1x2, ok_ou = None, None
                            act_str, status_str = f"Pending ({m['status']})", "WAIT"
                            reason_str = "ပွဲမပြီးသေးပါ (Upcoming / Live)"
                        picks.append({
                            "League": lc, "Time": m["utc"][11:16], "Match": f"{m['home']} vs {m['away']}",
                            "Top Pick": tp, "Win %": round(tprob * 100, 1), "Fair Line": f"{fair_b} / {fair_t}",
                            "Pred Score": f"{bh}-{ba}", "Actual Result": act_str, "Check": status_str,
                            "Why Missed / Report": reason_str, "_fin": is_fin, "_ok1": ok_1x2, "_okou": ok_ou,
                        })
        except Exception as e:
            st.caption(f"{lc}: {e}")
        prog.progress((i + 1) / len(sel_lgs))
        time.sleep(0.3)

    if picks:
        picks.sort(key=lambda x: x["Win %"], reverse=True)
        fin_list = [p for p in picks if p["_fin"]]
        if fin_list:
            hit1 = sum(1 for p in fin_list if p["_ok1"])
            hitou = sum(1 for p in fin_list if p["_okou"])
            miss_list = [p for p in fin_list if not p["_ok1"]]
            st.success(f"{tdate} — Top Picks စုစုပေါင်း {len(fin_list)} ပွဲ ပြီးဆုံးပြီး မှန်ကန်မှု ရလဒ်:")
            k1, k2, k3 = st.columns(3)
            k1.metric("Daily Picks 1X2 Accuracy", f"{(hit1/len(fin_list))*100:.1f}% ({hit1}/{len(fin_list)})")
            k2.metric("Over/Under 2.5 Accuracy", f"{(hitou/len(fin_list))*100:.1f}% ({hitou}/{len(fin_list)})")
            k3.metric("Missed Matches (မှားယွင်းပွဲ)", f"{len(miss_list)} ပွဲ")
            if miss_list:
                rcount = {}
                for p in miss_list:
                    rcount[p["Why Missed / Report"]] = rcount.get(p["Why Missed / Report"], 0) + 1
                st.markdown("**မှားယွင်းရသည့် အကြောင်းရင်း အကျဉ်းချုပ် (Miss Summary)**")
                st.table([{"အကြောင်းရင်း (Root Cause)": r, "ပွဲအရေအတွက်": c} for r, c in sorted(rcount.items(), key=lambda x: x[1], reverse=True)])
        else:
            st.success(f"{tdate} အတွက် နိုင်ခြေ {mprob}% အထက် Top Picks {len(picks)} ပွဲ တွေ့ရှိပါသည်။")
        st.table([{k: v for k, v in p.items() if not k.startswith("_")} for p in picks])
    else:
        hint = f" (အနီးဆုံး ပွဲစဉ်ရှိသည့်ရက်စွဲ: {min(ndates)})" if ndates else ""
        st.warning(f"{tdate} တွင် ပွဲစဉ် မတွေ့ပါ{hint}")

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
        detail_rows.append({"Market": f"ဘော်ဒီ ({fav})", "Open -> Curr": f"{ob} -> {cb}", "Trend": trend_b, "အပြည့်နိုင် / တစ်ဝက်နိုင်": f"{st_cb['win_full']*100:.1f}% / {st_cb['win_half']*100:.1f}%", "ပြား / တစ်ဝက်ရှုံး / အပြည့်ရှုံး": f"{st_cb['push']*100:.1f}% / {st_cb['lose_half']*100:.1f}% / {st_cb['lose_full']*100:.1f}%", "အပေါ် EV Move": f"{st_ob['ev']*100:+.1f}% -> {st_cb['ev']*100:+.1f}%", "Pick (Stake %)": f"{pick_b} ({st_cb['kelly']*100:.1f}%)"})
    if otp and ctp:
        st_ot = mm_stats(res["mat"], otp[0], otp[1], False, True)
        st_ct = mm_stats(res["mat"], ctp[0], ctp[1], False, True)
        dt = (ctp[0] + ctp[1]) - (otp[0] + otp[1])
        trend_t = "ဂိုးပေါ်တက် (Over)" if dt > 0 else ("ဂိုးပေါ်ကျ (Under)" if dt < 0 else "ကြေးငြိမ်")
        pick_t = "ဂိုးပေါ် (Over)" if st_ct["ev"] >= 0 else "ဂိုးအောက် (Under)"
        detail_rows.append({"Market": "ဂိုးပေါင်း (Total)", "Open -> Curr": f"{ot} -> {ct}", "Trend": trend_t, "အပြည့်နိုင် / တစ်ဝက်နိုင်": f"{st_ct['win_full']*100:.1f}% / {st_ct['win_half']*100:.1f}%", "ပြား / တစ်ဝက်ရှုံး / အပြည့်ရှုံး": f"{st_ct['push']*100:.1f}% / {st_ct['lose_half']*100:.1f}% / {st_ct['lose_full']*100:.1f}%", "အပေါ် EV Move": f"{st_ot['ev']*100:+.1f}% -> {st_ct['ev']*100:+.1f}%", "Pick (Stake %)": f"{pick_t} ({st_ct['kelly']*100:.1f}%)"})
    st.table(detail_rows if detail_rows else [{"Info": "မြန်မာကြေး ပုံစံ (=, 1-50, 1+20, 2+50) ရိုက်ပါ"}])

    st.markdown("**နိုင်ငံတကာ 1X2 & Asian Handicap (AH) တွက်ချက်မှု**")
    fair_oh = round(min(50.0, max(1.05, 1.0 / max(res["hw"], 0.02))), 2)
    fair_od = round(min(50.0, max(1.05, 1.0 / max(res["dr"], 0.02))), 2)
    fair_oa = round(min(50.0, max(1.05, 1.0 / max(res["aw"], 0.02))), 2)
    ah_opts = [-2.0, -1.75, -1.5, -1.25, -1.0, -0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0, 1.5]
    best_ah_idx = min(range(len(ah_opts)), key=lambda idx: abs(ah_opts[idx] - round((res["la"] - res["lh"]) * 4) / 4))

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

