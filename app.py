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
                                    ok_1x2 = None
                                    ok_ou = None
                                    act_str = f"Pending ({m['status']})"
                                    status_str = "WAIT"
                                    reason_str = "ပွဲမပြီးသေးပါ (Upcoming / Live)"

                                picks.append({
                                    "League": lc,
                                    "Time": m["utc"][11:16],
                                    "Match": f"{m['home']} vs {m['away']}",
                                    "Top Pick": tp,
                                    "Win %": round(tprob * 100, 1),
                                    "Fair Line": f"{fair_b} / {fair_t}",
                                    "Pred Score": f"{bh}-{ba}",
                                    "Actual Result": act_str,
                                    "Check": status_str,
                                    "Why Missed / Report": reason_str,
                                    "_fin": is_fin,
                                    "_ok1": ok_1x2,
                                    "_okou": ok_ou,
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

                clean_rows = [{k: v for k, v in p.items() if not k.startswith("_")} for p in picks]
                st.table(clean_rows)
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
