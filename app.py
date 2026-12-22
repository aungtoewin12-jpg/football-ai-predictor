import datetime, math, os, re, time, requests, streamlit as st

st.set_page_config(page_title="Football Pro Dashboard", layout="wide")
st.title("Football Pro Analysis & Odds Movement Dashboard")

LEAGUES = {"England — Premier League (PL)": "PL", "England — Championship (ELC)": "ELC", "Spain — La Liga (PD)": "PD", "Germany — Bundesliga (BL1)": "BL1", "Italy — Serie A (SA)": "SA", "France — Ligue 1 (FL1)": "FL1"}

def get_token():
    for k in ("FOOTBALL_DATA_API_TOKEN", "FOOTBALL_DATA_TOKEN", "API_TOKEN"):
        try:
            if k in st.secrets: return str(st.secrets[k]).strip()
        except Exception: pass
        if os.environ.get(k): return os.environ[k].strip()
    return ""

@st.cache_data(ttl=3600, show_spinner=False)
def get_matches(token, code, season):
    host = ".".join(["api", "football-data", "org"])
    r = requests.get(f"https://{host}/v4/competitions/{code}/matches", headers={"X-Auth-Token": token}, params={"season": season}, timeout=15)
    r.raise_for_status()
    return r.json().get("matches", [])

@st.cache_data(ttl=86400, show_spinner=False)
def get_h2h(token, match_id):
    host = ".".join(["api", "football-data", "org"])
    r = requests.get(f"https://{host}/v4/matches/{match_id}/head2head", headers={"X-Auth-Token": token}, params={"limit": 30}, timeout=15)
    r.raise_for_status()
    return r.json().get("matches", [])

def clean_list(raw):
    res = []
    for m in raw:
        ft = m.get("score", {}).get("fullTime", {})
        ht, at = m.get("homeTeam", {}).get("name"), m.get("awayTeam", {}).get("name")
        if ht and at:
            res.append({"id": m.get("id"), "utc": str(m.get("utcDate", "")), "date": str(m.get("utcDate", ""))[:10], "status": m.get("status", ""), "md": m.get("matchday", "-"), "comp": m.get("competition", {}).get("name", ""), "home": ht, "away": at, "hg": int(ft["home"]) if ft.get("home") is not None else None, "ag": int(ft["away"]) if ft.get("away") is not None else None})
    res.sort(key=lambda x: x["utc"])
    return res

def load_auto(token, code, season):
    all_m = clean_list(get_matches(token, code, season))
    done = [m for m in all_m if m["status"] == "FINISHED" and m["hg"] is not None]
    if not done and season > 2020:
        alt_m = clean_list(get_matches(token, code, season - 1))
        alt_done = [m for m in alt_m if m["status"] == "FINISHED" and m["hg"] is not None]
        if alt_done: return alt_m, alt_done, season - 1
    return all_m, done, season

def parse_mm(text):
    s = text.strip().replace(" ", "")
    if s in ("=", "0", "0="): return (0, 0.0)
    m = re.fullmatch(r"(\d+)([+-])(\d{1,3})", s)
    return (int(m.group(1)), (1 if m.group(2) == "+" else -1) * (int(m.group(3)) / 100.0)) if m and int(m.group(3)) <= 100 else None

def compute_model(done, ht, at, form_n=5, h2h=None, ha_adj=0.0, aa_adj=0.0):
    avg_h = max(sum(m["hg"] for m in done) / len(done), 0.2)
    avg_a = max(sum(m["ag"] for m in done) / len(done), 0.2)
    def st_team(t):
        hg = [m["hg"] for m in done if m["home"] == t]; hga = [m["ag"] for m in done if m["home"] == t]
        ag = [m["ag"] for m in done if m["away"] == t]; aga = [m["hg"] for m in done if m["away"] == t]
        rec = [m for m in done if m["home"] == t or m["away"] == t][-form_n:]
        gf = sum(m["hg"] if m["home"] == t else m["ag"] for m in rec) / max(len(rec), 1)
        ga = sum(m["ag"] if m["home"] == t else m["hg"] for m in rec) / max(len(rec), 1)
        return (sum(hg)/len(hg)/avg_h if hg else 1.0), (sum(hga)/len(hga)/avg_a if hga else 1.0), (sum(ag)/len(ag)/avg_a if ag else 1.0), (sum(aga)/len(aga)/avg_h if aga else 1.0), gf, ga, rec
    h_ha, h_hd, _, _, h_gf, h_ga, h_rec = st_team(ht)
    _, _, a_aa, a_ad, a_gf, a_ga, a_rec = st_team(at)
    bh, ba, fh, fa = h_ha * a_ad * avg_h, a_aa * h_hd * avg_a, (h_gf + a_ga) / 2.0, (a_gf + h_ga) / 2.0
    if h2h:
        hh = sum(m["hg"] if m["home"] == ht else m["ag"] for m in h2h) / len(h2h)
        ha = sum(m["ag"] if m["home"] == ht else m["hg"] for m in h2h) / len(h2h)
        lh, la = max(0.2, 0.55*bh + 0.30*fh + 0.15*hh + ha_adj), max(0.2, 0.55*ba + 0.30*fa + 0.15*ha + aa_adj)
    else:
        lh, la = max(0.2, 0.70*bh + 0.30*fh + ha_adj), max(0.2, 0.70*ba + 0.30*fa + aa_adj)
    mat, hw, dr, aw, o25, btts, bsc, bp = [], 0.0, 0.0, 0.0, 0.0, 0.0, (0, 0), -1.0
    for h in range(9):
        ph = math.exp(-lh) * (lh**h) / math.factorial(h)
        for a in range(9):
            p = ph * math.exp(-la) * (la**a) / math.factorial(a)
            mat.append((h, a, p))
            if p > bp: bsc, bp = (h, a), p
            if h > a: hw += p
            elif h == a: dr += p
            else: aw += p
            if h + a > 2: o25 += p
            if h > 0 and a > 0: btts += p
    tp = hw + dr + aw
    return {"hw": hw/tp, "dr": dr/tp, "aw": aw/tp, "o25": o25/tp, "btts": btts/tp, "bsc": bsc, "bp": bp/tp, "lh": lh, "la": la, "mat": [(h, a, p/tp) for h, a, p in mat], "h_gf": h_gf, "h_ga": h_ga, "a_gf": a_gf, "a_ga": a_ga, "h_rec": h_rec, "a_rec": a_rec}

def ev_mm(mat, g, adj, body=True, fh=True):
    w = sum(p for h, a, p in mat if (((h-a) if fh else (a-h)) if body else (h+a)) > g)
    ex = sum(p for h, a, p in mat if (((h-a) if fh else (a-h)) if body else (h+a)) == g)
    return w + ex * adj - (1.0 - w - ex)

with st.sidebar:
    st.header("Settings")
    token = st.text_input("API Token", value=get_token(), type="password", key="sb_tok").strip()
    season = st.number_input("Season", 2020, 2030, 2026, 1, key="sb_yr")
    form_n = st.slider("Current Form Games", 3, 10, 5, key="sb_fn")
    prev_yr = st.slider("H2H Past Seasons", 0, 3, 2, key="sb_py")

if not token:
    st.info("ဘယ်ဘက် Sidebar (>> ခလုတ်) ကိုဖွင့်ပြီး API Token ထည့်ပါ သို့မဟုတ် Secrets ထဲတွင် ထည့်ထားပါ။")
    st.stop()

t_single, t_daily = st.tabs(["Single Match & Odds Movement", "Daily Top Picks (League 6 ခု စုစည်းမှု)"])

with t_daily:
    st.subheader("League 6 ခုလုံး တစ်နေ့စာ နိုင်ခြေအမြင့်ဆုံး ပွဲစဉ်များ")
    dc1, dc2 = st.columns(2)
    tdate = dc1.date_input("ရက်စွဲ ရွေးချယ်ပါ (Date)", value=datetime.date.today(), key="d_dt")
    mprob = dc2.slider("အနည်းဆုံး နိုင်ခြေ %", 35, 80, 45, 5, key="d_mp")
    if st.button("League 6 ခုလုံး စကင်ဖတ်ပြီး တွက်ချက်မည်", type="primary", key="d_bt"):
        picks, ndates, prog = [], [], st.progress(0)
        for i, (ln, lc) in enumerate(LEAGUES.items()):
            try:
                am, dm, _ = load_auto(token, lc, int(season))
                for m in am:
                    if m["date"] >= str(tdate) and m["status"] in ("SCHEDULED", "TIMED", "IN_PLAY", "PAUSED"): ndates.append(m["date"])
                for m in [x for x in am if x["date"] == str(tdate)]:
                    if dm:
                        rd = compute_model(dm, m["home"], m["away"], int(form_n))
                        tp, tprob = max([(f"{m['home']} (1)", rd["hw"]), ("Draw (X)", rd["dr"]), (f"{m['away']} (2)", rd["aw"])], key=lambda x: x[1])
                        if tprob * 100 >= mprob:
                            picks.append({"League": lc, "Time": m["utc"][11:16], "Match": f"{m['home']} vs {m['away']}", "Top Pick": tp, "Win %": round(tprob*100, 1), "xG": f"{rd['lh']:.2f}-{rd['la']:.2f}", "O2.5 %": f"{rd['o25']*100:.1f}%", "Score": f"{rd['bsc'][0]}-{rd['bsc'][1]}"})
            except Exception as e:
                st.caption(f"{lc}: {e}")
            prog.progress((i + 1) / len(LEAGUES))
            time.sleep(0.15)
        if picks:
            picks.sort(key=lambda x: x["Win %"], reverse=True)
            st.table(picks)
        else:
            st.warning(f"{tdate} တွင် ပွဲစဉ် မတွေ့ပါ" + (f" (အနီးဆုံးရက်စွဲ: {min(ndates)})" if ndates else ""))

with t_single:
    lname = st.selectbox("Select League", list(LEAGUES.keys()), key="s_lg")
    code = LEAGUES[lname]
    all_m, done, used_yr = load_auto(token, code, int(season))
    up = [m for m in all_m if m["status"] in ("SCHEDULED", "TIMED", "IN_PLAY", "PAUSED")]
    if not done:
        st.warning("ပြီးဆုံးပြီးသော ပွဲစဉ် မတွေ့သေးပါ။")
    else:
        teams = sorted({m["home"] for m in done} | {m["away"] for m in done})
        st.success(f"{lname} (Season {used_yr}) — ပြီးဆုံးပြီး {len(done)} ပွဲ | ကစားရန်ကျန် {len(up)} ပွဲ")
        st.subheader("1. Current Match Information")
        flabels = ["Manual Team Selection"] + [f"MD {m['md']} | {m['date']} {m['utc'][11:16]} UTC — {m['home']} vs {m['away']}" for m in up[:30]]
        pfix = st.selectbox("Upcoming / Live Fixtures", flabels, key="s_fx")
        if pfix != flabels[0]:
            sm = up[flabels.index(pfix) - 1]
            ht, at = sm["home"], sm["away"]
            st.info(f"Matchday {sm['md']} | {sm['date']} {sm['utc'][11:16]} UTC | {sm['status']}")
        else:
            c1, c2 = st.columns(2)
            ht = c1.selectbox("Home Team", teams, 0, key="s_ht")
            at = c2.selectbox("Away Team", teams, 1 if len(teams) > 1 else 0, key="s_at")
        if ht != at:
            n1, n2 = st.columns(2)
            ha_adj = n1.slider(f"{ht} Injury/News xG", -0.30, 0.20, 0.0, 0.05, key="s_ha")
            aa_adj = n2.slider(f"{at} Injury/News xG", -0.30, 0.20, 0.0, 0.05, key="s_aa")
            hmap = {m["id"] or f"{m['date']}_{m['home']}": m for m in done if {m["home"], m["away"]} == {ht, at}}
            pid = next((m["id"] for m in all_m if {m["home"], m["away"]} == {ht, at} and m["id"]), None)
            if pid:
                try:
                    for m in clean_list(get_h2h(token, pid)):
                        if m["status"] == "FINISHED" and m["hg"] is not None: hmap[m["id"] or f"{m['date']}_{m['home']}"] = m
                except Exception: pass
            for y in range(used_yr - 1, used_yr - int(prev_yr) - 1, -1):
                try:
                    for m in clean_list(get_matches(token, code, y)):
                        if m["status"] == "FINISHED" and m["hg"] is not None and {m["home"], m["away"]} == {ht, at}: hmap[m["id"] or f"{m['date']}_{m['home']}"] = m
                except Exception: pass
