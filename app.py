import datetime
import streamlit as st
from engine import (
    compute_model,
    ev_mm,
    get_date_fixtures,
    get_fixture_odds,
    get_h2h_fixtures,
    get_league_fixtures,
    get_leagues,
    get_token,
    parse_mm,
)

st.set_page_config(page_title="World Football Pro Dashboard", layout="wide")
st.title("World Football Pro Analysis & Odds Movement Dashboard")

with st.sidebar:
    st.header("Settings & Model Weights")
    token = st.text_input("API-Football Key", value=get_token(), type="password", key="sb_tok").strip()
    form_n = st.slider("Current Form Games", 3, 10, 5, key="sb_fn")
    wf_pct = st.slider("Form Weight (%)", 0, 60, 30, 5, key="sb_wf")
    wh_pct = st.slider("H2H Weight (%)", 0, 40, 15, 5, key="sb_wh")
    st.caption(f"Weights: Season {max(0, 100 - wf_pct - wh_pct)}% | Form {wf_pct}% | H2H {wh_pct}%")

if not token:
    st.info("ဘယ်ဘက် Sidebar (>> ခလုတ်) ကိုဖွင့်ပြီး API-Football Key ထည့်ပါ သို့မဟုတ် Secrets ထဲတွင် ထည့်ထားပါ။")
    st.stop()

try:
    with st.spinner("Loading world leagues directory..."):
        all_leagues = get_leagues(token)
except Exception as e:
    st.error(f"API Error: {e}")
    st.stop()

t_single, t_daily = st.tabs(["World League & Match Analysis", "Daily World Top Picks (တစ်ကမ္ဘာလုံး စုစည်းမှု)"])

with t_single:
    countries = sorted({x["country"] for x in all_leagues})
    def_c_idx = countries.index("England") if "England" in countries else 0
    sc1, sc2, sc3 = st.columns([1.2, 1.8, 0.8])
    sel_country = sc1.selectbox("Country (နိုင်ငံ)", countries, index=def_c_idx, key="s_ct")
    c_leagues = [x for x in all_leagues if x["country"] == sel_country]
    lg_names = [f"{x['name']} (ID:{x['id']})" for x in c_leagues]
    sel_lg_obj = c_leagues[lg_names.index(sc2.selectbox("League / Cup", lg_names, key="s_lg"))]
    sel_season = sc3.selectbox("Season", sel_lg_obj["seasons"], index=0, key="s_yr")

    try:
        with st.spinner("Fetching league fixtures..."):
            all_m = get_league_fixtures(token, sel_lg_obj["id"], int(sel_season))
    except Exception as e:
        st.error(f"API Error: {e}")
        st.stop()

    done = [m for m in all_m if m["done"]]
    up = [m for m in all_m if m["upcoming"]]
    if not done:
        st.warning("ဤရာသီအတွက် ပြီးဆုံးပြီးသော ပွဲစဉ် မတွေ့သေးပါ။ Season ကို ယခင်နှစ် ပြောင်းကြည့်ပါ။")
        st.stop()

    st.success(f"{sel_country} — {sel_lg_obj['name']} ({sel_season}) | ပြီးဆုံးပြီး {len(done)} ပွဲ | ကစားရန်ကျန်/Live {len(up)} ပွဲ")
    st.subheader("1. Current Match Information")
    teams = sorted({m["home"] for m in done} | {m["away"] for m in done})
    team_id_map = {}
    for m in all_m:
        if m["home_id"]:
            team_id_map[m["home"]] = m["home_id"]
        if m["away_id"]:
            team_id_map[m["away"]] = m["away_id"]

    flabels = ["Manual Team Selection (ကိုယ်တိုင်ရွေးမည်)"] + [
        f"{m['round']} | {m['date']} {m['utc'][11:16]} UTC ({m['status']}) — {m['home']} vs {m['away']}" for m in up[:40]
    ]
    pfix = st.selectbox("Upcoming / Live Fixtures", flabels, key="s_fx")
    sel_fixture_id = None
    if pfix != flabels[0]:
        sm = up[flabels.index(pfix) - 1]
        ht, at, sel_fixture_id = sm["home"], sm["away"], sm["id"]
        st.info(f"{sm['round']} | Date: {sm['date']} | Kickoff: {sm['utc'][11:16]} UTC | Status: {sm['status']}")
    else:
        c1, c2 = st.columns(2)
        ht = c1.selectbox("Home Team", teams, 0, key="s_ht")
        at = c2.selectbox("Away Team", teams, 1 if len(teams) > 1 else 0, key="s_at")

    if ht == at:
        st.warning("မတူညီသော အသင်းနှစ်သင်းကို ရွေးချယ်ပါ။")
        st.stop()

    h2h = [m for m in done if {m["home"], m["away"]} == {ht, at}]
    if team_id_map.get(ht) and team_id_map.get(at):
        try:
            api_h2h = get_h2h_fixtures(token, team_id_map[ht], team_id_map[at])
            if api_h2h:
                h2h = api_h2h
        except Exception:
            pass

    res = compute_model(done, ht, at, int(form_n), h2h, wf_pct / 100.0, wh_pct / 100.0)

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
    st.caption(f"xG: {ht} {res['lh']:.2f} - {res['la']:.2f} {at} | Weights: Season {max(0, 100-wf_pct-wh_pct)}% / Form {wf_pct}% / H2H {wh_pct}%")

    st.subheader("3. Odds Movement & Live Market Analysis")
    fav = st.radio("Favorite (အပေါ်သင်း)", [ht, at], horizontal=True, key="s_fv")
    dog, fh = (at if fav == ht else ht), (fav == ht)
    mc1, mc2, mc3, mc4 = st.columns(4)
    ob = mc1.text_input("ဘော်ဒီ ဖွင့်ကြေး", "1-50", key="s_ob")
    cb = mc2.text_input("ဘော်ဒီ လက်ရှိကြေး", "1+20", key="s_cb")
    ot = mc3.text_input("ဂိုးပေါင်း ဖွင့်ကြေး", "2+50", key="s_ot")
    ct = mc4.text_input("ဂိုးပေါင်း လက်ရှိကြေး", "3-40", key="s_ct")

    mrows = []
    obp, cbp, otp, ctp = parse_mm(ob), parse_mm(cb), parse_mm(ot), parse_mm(ct)
    if obp and cbp:
        eb1, eb2 = ev_mm(res["mat"], obp[0], obp[1], True, fh), ev_mm(res["mat"], cbp[0], cbp[1], True, fh)
        db = (cbp[0] + cbp[1]) - (obp[0] + obp[1])
        mrows.append({"Market": f"ဘော်ဒီ ({fav})", "Open -> Curr": f"{ob} -> {cb}", "Trend": f"ကြေးမာလာ ({fav})" if db > 0 else (f"ကြေးပျော့သွား ({dog})" if db < 0 else "ကြေးငြိမ်"), "အပေါ် EV": f"{eb1*100:+.1f}% -> {eb2*100:+.1f}%", "အောက် EV": f"{-eb1*100:+.1f}% -> {-eb2*100:+.1f}%", "Pick": f"{fav} (အပေါ်)" if eb2 >= 0 else f"{dog} (အောက်)"})
    if otp and ctp:
        et1, et2 = ev_mm(res["mat"], otp[0], otp[1], False), ev_mm(res["mat"], ctp[0], ctp[1], False)
        dt = (ctp[0] + ctp[1]) - (otp[0] + otp[1])
        mrows.append({"Market": "ဂိုးပေါင်း", "Open -> Curr": f"{ot} -> {ct}", "Trend": "ဂိုးပေါ်တက် (Over)" if dt > 0 else ("ဂိုးပေါ်ကျ (Under)" if dt < 0 else "ကြေးငြိမ်"), "အပေါ် EV": f"{et1*100:+.1f}% -> {et2*100:+.1f}%", "အောက် EV": f"{-et1*100:+.1f}% -> {-et2*100:+.1f}%", "Pick": "ဂိုးပေါ် (Over)" if et2 >= 0 else "ဂိုးအောက် (Under)"})
    st.table(mrows if mrows else [{"Info": "ကြေးပုံစံ (=, 1-50, 1+20, 2+50) ရိုက်ပါ"}])

    def_1x2 = (2.15, 3.40, 3.50)
    if sel_fixture_id and st.checkbox("Bookmaker Live 1X2 Odds အလိုအလျောက် ဆွဲယူမည် (1 API Request)", key="live_1x2"):
        try:
            odata = get_fixture_odds(token, sel_fixture_id)
            if odata.get("1x2"):
                def_1x2 = odata["1x2"]
                st.caption(f"Loaded from {odata.get('bookmaker')}: {def_1x2}")
        except Exception as e:
            st.caption(f"Odds error: {e}")

    oc1, oc2, oc3 = st.columns(3)
    oh = oc1.number_input("Home Open", 1.01, 50.0, float(def_1x2[0]), 0.05, key="s_oh")
    ch = oc1.number_input("Home Curr", 1.01, 50.0, float(def_1x2[0]), 0.05, key="s_ch")
    od = oc2.number_input("Draw Open", 1.01, 50.0, float(def_1x2[1]), 0.05, key="s_od")
    cd = oc2.number_input("Draw Curr", 1.01, 50.0, float(def_1x2[1]), 0.05, key="s_cd")
    oa = oc3.number_input("Away Open", 1.01, 50.0, float(def_1x2[2]), 0.05, key="s_oa")
    ca = oc3.number_input("Away Curr", 1.01, 50.0, float(def_1x2[2]), 0.05, key="s_ca")
    io, ic = [1/oh, 1/od, 1/oa], [1/ch, 1/cd, 1/ca]
    fo, fc = [x/sum(io) for x in io], [x/sum(ic) for x in ic]
    st.table([
        {"Outcome": f"{ht} (1)", "Move": f"{oh:.2f}->{ch:.2f}", "Implied %": f"{fo[0]*100:.1f}%->{fc[0]*100:.1f}%", "Model %": f"{res['hw']*100:.1f}%", "Edge": f"{(res['hw']-fc[0])*100:+.1f}%"},
        {"Outcome": "Draw (X)", "Move": f"{od:.2f}->{cd:.2f}", "Implied %": f"{fo[1]*100:.1f}%->{fc[1]*100:.1f}%", "Model %": f"{res['dr']*100:.1f}%", "Edge": f"{(res['dr']-fc[1])*100:+.1f}%"},
        {"Outcome": f"{at} (2)", "Move": f"{oa:.2f}->{ca:.2f}", "Implied %": f"{fo[2]*100:.1f}%->{fc[2]*100:.1f}%", "Model %": f"{res['aw']*100:.1f}%", "Edge": f"{(res['aw']-fc[2])*100:+.1f}%"},
    ])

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
    st.table([{"Date": m["date"], "Comp": m["league"], "Home": m["home"], "Score": f"{m['hg']}-{m['ag']}", "Away": m["away"]} for m in reversed(h2h)] if h2h else [{"Info": "မှတ်တမ်း မတွေ့သေးပါ"}])

with t_daily:
    st.subheader("Daily World Top Picks (တစ်နေ့စာ ကမ္ဘာ့ပွဲစဉ်များ ခန့်မှန်းချက်)")
    dc1, dc2, dc3 = st.columns([1, 1, 1.2])
    tdate = dc1.date_input("ရက်စွဲ (Date)", value=datetime.date.today(), key="d_dt")
    mprob = dc2.slider("အနည်းဆုံး နိုင်ခြေ %", 40, 80, 55, 5, key="d_mp")
    max_lgs = dc3.slider("စကင်ဖတ်မည့် League အရေအတွက်", 3, 25, 10, 1, key="d_ml")

    if st.button("တစ်နေ့စာ ကမ္ဘာ့ပွဲစဉ်များ စကင်ဖတ်မည်", type="primary", key="d_bt"):
        try:
            with st.spinner(f"{tdate} အတွက် ကမ္ဘာ့ပွဲစဉ်များ ရှာဖွေနေပါသည်..."):
                day_all = get_date_fixtures(token, str(tdate))
        except Exception as e:
            st.error(f"API Error: {e}")
            st.stop()

        if not day_all:
            st.warning(f"{tdate} ရက်စွဲတွင် ပွဲစဉ် မတွေ့ပါ။")
        else:
            st.info(f"{tdate} တွင် ပွဲစဉ်စုစုပေါင်း {len(day_all)} ပွဲ တွေ့ရှိပါသည်။")
            lg_pairs, seen = [], set()
            for m in day_all:
                key = (m["league_id"], m["season"])
                if m["league_id"] and m["season"] and key not in seen:
                    seen.add(key)
                    lg_pairs.append(key)
                if len(lg_pairs) >= max_lgs:
                    break
            picks, prog = [], st.progress(0)
            for idx, (lid, syr) in enumerate(lg_pairs):
                try:
                    l_m = get_league_fixtures(token, int(lid), int(syr))
                    done_l = [x for x in l_m if x["done"]]
                    if len(done_l) >= 10:
                        for m in [x for x in day_all if x["league_id"] == lid]:
                            rd = compute_model(done_l, m["home"], m["away"], int(form_n), None, wf_pct/100.0, wh_pct/100.0)
                            tp, tprob = max([(f"{m['home']} (1)", rd["hw"]), ("Draw (X)", rd["dr"]), (f"{m['away']} (2)", rd["aw"])], key=lambda x: x[1])
                            if tprob * 100 >= mprob:
                                bh, ba = rd["bsc"]
                                picks.append({"Country": m["country"], "League": m["league"], "Time": m["utc"][11:16], "Match": f"{m['home']} vs {m['away']}", "Top Pick": tp, "Win %": round(tprob * 100, 1), "xG": f"{rd['lh']:.2f}-{rd['la']:.2f}", "O2.5 %": f"{rd['o25']*100:.1f}%", "Score": f"{bh}-{ba}"})
                except Exception:
                    pass
                prog.progress((idx + 1) / len(lg_pairs))
            if picks:
                picks.sort(key=lambda x: x["Win %"], reverse=True)
                st.table(picks)
            else:
                st.warning(f"နိုင်ခြေ {mprob}% အထက် ပွဲစဉ် မတွေ့သေးပါ။")

