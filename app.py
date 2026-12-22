import math
import os
import re
import requests
import streamlit as st

st.set_page_config(page_title="Football Pro Analysis Dashboard", layout="wide")
st.title("Football Match & Market Analysis Dashboard")

LEAGUES = {
    "England — Premier League (PL)": "PL",
    "England — Championship (ELC)": "ELC",
    "Spain — La Liga (PD)": "PD",
    "Germany — Bundesliga (BL1)": "BL1",
    "Italy — Serie A (SA)": "SA",
    "France — Ligue 1 (FL1)": "FL1",
}


def get_token() -> str:
    for k in ("FOOTBALL_DATA_API_TOKEN", "FOOTBALL_DATA_TOKEN", "API_TOKEN"):
        try:
            if k in st.secrets:
                return str(st.secrets[k]).strip()
        except Exception:
            pass
        if os.environ.get(k):
            return os.environ[k].strip()
    return ""


@st.cache_data(ttl=3600, show_spinner=False)
def get_matches(token: str, code: str, season: int) -> list:
    host = ".".join(["api", "football-data", "org"])
    r = requests.get(f"https://{host}/v4/competitions/{code}/matches", headers={"X-Auth-Token": token}, params={"season": season}, timeout=15)
    r.raise_for_status()
    return r.json().get("matches", [])


@st.cache_data(ttl=86400, show_spinner=False)
def get_h2h(token: str, match_id: int) -> list:
    host = ".".join(["api", "football-data", "org"])
    r = requests.get(f"https://{host}/v4/matches/{match_id}/head2head", headers={"X-Auth-Token": token}, params={"limit": 30}, timeout=15)
    r.raise_for_status()
    return r.json().get("matches", [])


def parse_mm(text: str):
    s = text.strip().replace(" ", "")
    if s in ("=", "0", "0="):
        return 0, 0.0
    m = re.fullmatch(r"(\d+)([+-])(\d{1,3})", s)
    return (int(m.group(1)), (1 if m.group(2) == "+" else -1) * (int(m.group(3)) / 100.0)) if m and int(m.group(3)) <= 100 else None


def clean_list(raw: list) -> list:
    res = []
    for m in raw:
        ft = m.get("score", {}).get("fullTime", {})
        ht, at = m.get("homeTeam", {}).get("name"), m.get("awayTeam", {}).get("name")
        if ht and at:
            res.append({
                "id": m.get("id"),
                "utc": str(m.get("utcDate", "")),
                "date": str(m.get("utcDate", ""))[:10],
                "status": m.get("status", ""),
                "md": m.get("matchday", "-"),
                "comp": m.get("competition", {}).get("name", ""),
                "home": ht,
                "away": at,
                "hg": int(ft["home"]) if ft.get("home") is not None else None,
                "ag": int(ft["away"]) if ft.get("away") is not None else None,
            })
    res.sort(key=lambda x: x["utc"])
    return res


with st.sidebar:
    st.header("Dashboard Settings")
    token = st.text_input("API Token", value=get_token(), type="password").strip()
    league_name = st.selectbox("Select League", list(LEAGUES.keys()))
    code = LEAGUES[league_name]
    season = st.number_input("Season", 2020, 2030, 2026, 1)
    form_n = st.slider("Current Form Games", 3, 10, 5)
    prev_yr = st.slider("H2H Past Seasons", 0, 3, 2)

if not token:
    st.info("ဘယ်ဘက် Sidebar (>> ခလုတ်) ကိုဖွင့်ပြီး API Token ထည့်ပါ သို့မဟုတ် Secrets ထဲတွင် ထည့်ထားပါ။")
    st.stop()

try:
    with st.spinner("Fetching league data..."):
        all_m = clean_list(get_matches(token, code, int(season)))
except Exception as e:
    st.error(f"API Error: {e}")
    st.stop()

done = [m for m in all_m if m["status"] == "FINISHED" and m["hg"] is not None and m["ag"] is not None]
upcoming = [m for m in all_m if m["status"] in ("SCHEDULED", "TIMED")]
if not done:
    st.warning("ပြီးဆုံးပြီးသော ပွဲစဉ် မတွေ့သေးပါ။ Season ကို 2025 ပြောင်းကြည့်ပါ။")
    st.stop()

teams = sorted({m["home"] for m in done} | {m["away"] for m in done})
st.success(f"{league_name} ({int(season)}) — ပြီးဆုံးပြီး {len(done)} ပွဲ | ကစားရန်ကျန် {len(upcoming)} ပွဲ")

# ၁။ Current Match Information (Upcoming Fixture သို့မဟုတ် Manual ရွေးချယ်မှု)
st.subheader("1. Current Match Information")
fix_labels = ["Manual Team Selection (ကိုယ်တိုင်ရွေးမည်)"] + [f"MD {m['md']} | {m['date']} {m['utc'][11:16]} UTC — {m['home']} vs {m['away']}" for m in upcoming[:25]]
picked_fix = st.selectbox("Upcoming Fixtures (လာမည့်ပွဲစဉ် ရွေးချယ်ရန်)", fix_labels)

if picked_fix != fix_labels[0]:
    sel_m = upcoming[fix_labels.index(picked_fix) - 1]
    home_team, away_team = sel_m["home"], sel_m["away"]
    st.info(f"Matchday {sel_m['md']} | Date: {sel_m['date']} | Kickoff: {sel_m['utc'][11:16]} UTC | Status: {sel_m['status']}")
else:
    c1, c2 = st.columns(2)
    home_team = c1.selectbox("Home Team", teams, index=0)
    away_team = c2.selectbox("Away Team", teams, index=1 if len(teams) > 1 else 0)

if home_team == away_team:
    st.warning("မတူညီသော အသင်းနှစ်သင်းကို ရွေးချယ်ပါ။")
    st.stop()

n1, n2 = st.columns(2)
h_adj = n1.slider(f"{home_team} Team News / Injury xG", -0.30, 0.20, 0.0, 0.05)
a_adj = n2.slider(f"{away_team} Team News / Injury xG", -0.30, 0.20, 0.0, 0.05)

# H2H History စုစည်းခြင်း
h2h_map = {m["id"] or f"{m['date']}_{m['home']}": m for m in done if {m["home"], m["away"]} == {home_team, away_team}}
pair_id = next((m["id"] for m in all_m if {m["home"], m["away"]} == {home_team, away_team} and m["id"]), None)
if pair_id:
    try:
        for m in clean_list(get_h2h(token, pair_id)):
            if m["status"] == "FINISHED" and m["hg"] is not None:
                h2h_map[m["id"] or f"{m['date']}_{m['home']}"] = m
    except Exception:
        pass
for y in range(int(season) - 1, int(season) - int(prev_yr) - 1, -1):
    try:
        for m in clean_list(get_matches(token, code, y)):
            if m["status"] == "FINISHED" and m["hg"] is not None and {m["home"], m["away"]} == {home_team, away_team}:
                h2h_map[m["id"] or f"{m['date']}_{m['home']}"] = m
    except Exception:
        pass
h2h = sorted(h2h_map.values(), key=lambda x: x["date"])

# Team Ratings & Form တွက်ချက်ခြင်း
avg_h = max(sum(m["hg"] for m in done) / len(done), 0.2)
avg_a = max(sum(m["ag"] for m in done) / len(done), 0.2)


def get_stats(t):
    hg = [m["hg"] for m in done if m["home"] == t]
    hga = [m["ag"] for m in done if m["home"] == t]
    ag = [m["ag"] for m in done if m["away"] == t]
    aga = [m["hg"] for m in done if m["away"] == t]
    rec = [m for m in done if m["home"] == t or m["away"] == t][-form_n:]
    gf = sum(m["hg"] if m["home"] == t else m["ag"] for m in rec) / max(len(rec), 1)
    ga = sum(m["ag"] if m["home"] == t else m["hg"] for m in rec) / max(len(rec), 1)
    return (sum(hg) / len(hg) / avg_h if hg else 1.0), (sum(hga) / len(hga) / avg_a if hga else 1.0), (sum(ag) / len(ag) / avg_a if ag else 1.0), (sum(aga) / len(aga) / avg_h if aga else 1.0), gf, ga, rec


h_ha, h_hd, _, _, h_gf, h_ga, h_rec = get_stats(home_team)
_, _, a_aa, a_ad, a_gf, a_ga, a_rec = get_stats(away_team)

base_h, base_a = h_ha * a_ad * avg_h, a_aa * h_hd * avg_a
form_h, form_a = (h_gf + a_ga) / 2.0, (a_gf + h_ga) / 2.0
if h2h:
    h2h_h = sum(m["hg"] if m["home"] == home_team else m["ag"] for m in h2h) / len(h2h)
    h2h_a = sum(m["ag"] if m["home"] == home_team else m["hg"] for m in h2h) / len(h2h)
    lam_h = max(0.2, 0.55 * base_h + 0.30 * form_h + 0.15 * h2h_h + h_adj)
    lam_a = max(0.2, 0.55 * base_a + 0.30 * form_a + 0.15 * h2h_a + a_adj)
else:
    lam_h = max(0.2, 0.70 * base_h + 0.30 * form_h + h_adj)
    lam_a = max(0.2, 0.70 * base_a + 0.30 * form_a + a_adj)

matrix = []
hw = dr = aw = o25 = btts = 0.0
best_sc, best_p = (0, 0), -1.0
for h in range(9):
    ph = math.exp(-lam_h) * (lam_h ** h) / math.factorial(h)
    for a in range(9):
        pa = math.exp(-lam_a) * (lam_a ** a) / math.factorial(a)
        p = ph * pa
        matrix.append((h, a, p))
        if p > best_p:
            best_sc, best_p = (h, a), p
        if h > a:
            hw += p
        elif h == a:
            dr += p
        else:
            aw += p
        if h + a > 2:
            o25 += p
        if h > 0 and a > 0:
            btts += p

tot_p = hw + dr + aw
matrix = [(h, a, p / tot_p) for h, a, p in matrix]
hw, dr, aw, o25, btts = hw / tot_p, dr / tot_p, aw / tot_p, o25 / tot_p, btts / tot_p

# ၂။ Potential Winning Result
st.subheader("2. Potential Winning Result (AI Prediction)")
k1, k2, k3, k4 = st.columns(4)
k1.metric(f"{home_team} Win", f"{hw * 100:.1f}%")
k2.metric("Draw", f"{dr * 100:.1f}%")
k3.metric(f"{away_team} Win", f"{aw * 100:.1f}%")
k4.metric("Most Likely Score", f"{best_sc[0]} - {best_sc[1]} ({best_p * 100:.1f}%)")

g1, g2, g3, g4 = st.columns(4)
g1.metric("Over 2.5 Goals", f"{o25 * 100:.1f}%")
g2.metric("Under 2.5 Goals", f"{(1 - o25) * 100:.1f}%")
g3.metric("BTTS Yes", f"{btts * 100:.1f}%")
g4.metric("BTTS No", f"{(1 - btts) * 100:.1f}%")
st.caption(f"Expected Goals (xG): {home_team} {lam_h:.2f} - {lam_a:.2f} {away_team}")

# ၃။ Market Analysis (မြန်မာကြေး + 1X2 Odds)
st.subheader("3. Market Analysis (Myanmar Odds & 1X2 Edge)")
mm1, mm2, mm3 = st.columns(3)
fav_team = mm1.radio("Favorite (အပေါ်သင်း)", [home_team, away_team], horizontal=True)
body_s = mm2.text_input("ဘော်ဒီကြေး (=, 1-50, 1+30)", "1-50")
tot_s = mm3.text_input("ဂိုးပေါင်းကြေး (2+60, 3-40)", "2+60")

bp, tp = parse_mm(body_s), parse_mm(tot_s)
mm_rows = []
if bp:
    bg, badj = bp
    fh = fav_team == home_team
    fw = sum(p for h, a, p in matrix if ((h - a) if fh else (a - h)) > bg)
    ex = sum(p for h, a, p in matrix if ((h - a) if fh else (a - h)) == bg)
    dw = 1.0 - fw - ex
    fev = fw + ex * badj - dw
    dog = away_team if fh else home_team
    mm_rows.append({"Market": f"ဘော်ဒီ ({fav_team} {body_s.strip()})", "Side A": f"{fav_team}: EV {fev * 100:+.1f}%", "Exact %": f"{ex * 100:.1f}%", "Side B": f"{dog}: EV {-fev * 100:+.1f}%", "Pick": f"{fav_team} (အပေါ်)" if fev >= 0 else f"{dog} (အောက်)"})
if tp:
    tg, tadj = tp
    ow = sum(p for h, a, p in matrix if (h + a) > tg)
    tex = sum(p for h, a, p in matrix if (h + a) == tg)
    uw = 1.0 - ow - tex
    oev = ow + tex * tadj - uw
