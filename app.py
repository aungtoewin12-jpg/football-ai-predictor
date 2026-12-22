import math
import os
import re
import requests
import streamlit as st

st.set_page_config(page_title="Myanmar Odds AI Predictor", layout="wide")
st.title("Myanmar Odds & Form AI Match Predictor")

LEAGUES = {
    "Premier League (PL)": "PL",
    "La Liga (PD)": "PD",
    "Serie A (SA)": "SA",
    "Bundesliga (BL1)": "BL1",
    "Ligue 1 (FL1)": "FL1",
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
def fetch_matches(token: str, code: str, season: int) -> list:
    host = ".".join(["api", "football-data", "org"])
    url = f"https://{host}/v4/competitions/{code}/matches"
    r = requests.get(url, headers={"X-Auth-Token": token}, params={"season": season, "status": "FINISHED"}, timeout=15)
    r.raise_for_status()
    return r.json().get("matches", [])


@st.cache_data(ttl=86400, show_spinner=False)
def fetch_team_history(token: str, team_id: int) -> list:
    host = ".".join(["api", "football-data", "org"])
    url = f"https://{host}/v4/teams/{team_id}/matches"
    r = requests.get(url, headers={"X-Auth-Token": token}, params={"status": "FINISHED", "limit": 100}, timeout=15)
    r.raise_for_status()
    return r.json().get("matches", [])


def parse_line(text: str):
    s = text.strip().replace(" ", "")
    if s in ("=", "0", "0="):
        return 0, 0.0
    m = re.fullmatch(r"(\d+)([+-])(\d{1,3})", s)
    if not m or int(m.group(3)) > 100:
        return None
    return int(m.group(1)), (1 if m.group(2) == "+" else -1) * (int(m.group(3)) / 100.0)


def parse_raw_matches(raw_list: list) -> list:
    parsed = []
    for m in raw_list:
        ft = m.get("score", {}).get("fullTime", {})
        hg, ag = ft.get("home"), ft.get("away")
        h_obj, a_obj = m.get("homeTeam", {}), m.get("awayTeam", {})
        ht, at = h_obj.get("name"), a_obj.get("name")
        if hg is not None and ag is not None and ht and at:
            parsed.append({
                "id": m.get("id"),
                "date": str(m.get("utcDate", ""))[:10],
                "comp": m.get("competition", {}).get("name", ""),
                "home_id": h_obj.get("id"),
                "away_id": a_obj.get("id"),
                "home": ht,
                "away": at,
                "hg": int(hg),
                "ag": int(ag),
            })
    parsed.sort(key=lambda x: x["date"])
    return parsed


with st.sidebar:
    st.header("Settings")
    api_token = st.text_input("API Token", value=get_token(), type="password").strip()
    league_code = LEAGUES[st.selectbox("League", list(LEAGUES.keys()))]
    season = st.number_input("Season", min_value=2020, max_value=2030, value=2026, step=1)
    form_n = st.slider("Current Form (Last N Games)", 3, 10, 5)
    past_seasons = st.slider("H2H ယခင်ရာသီ အရေအတွက်", 0, 5, 3)

if not api_token:
    st.info("ဘယ်ဘက် Sidebar (>> ခလုတ်) ကိုဖွင့်ပြီး API Token ထည့်ပါ သို့မဟုတ် Secrets ထဲတွင် ထည့်ထားပါ။")
    st.stop()

try:
    with st.spinner("Loading match data..."):
        raw_matches = fetch_matches(api_token, league_code, int(season))
except Exception as e:
    st.error(f"API Error: {e}")
    st.stop()

games = parse_raw_matches(raw_matches)
if not games:
    st.warning("ပြီးဆုံးပြီးသော ပွဲစဉ် မတွေ့သေးပါ။ Season ကို 2025 ပြောင်းကြည့်ပါ။")
    st.stop()

team_ids = {}
for g in games:
    if g["home_id"]:
        team_ids[g["home"]] = g["home_id"]
    if g["away_id"]:
        team_ids[g["away"]] = g["away_id"]

teams = sorted(team_ids.keys())
st.success(f"{league_code} ({int(season)}) — စုစုပေါင်း {len(games)} ပွဲ (နောက်ဆုံးရက်စွဲ: {games[-1]['date']})")

c1, c2 = st.columns(2)
home_team = c1.selectbox("Home Team", teams, index=0)
away_team = c2.selectbox("Away Team", teams, index=1 if len(teams) > 1 else 0)
if home_team == away_team:
    st.warning("မတူညီသော အသင်းနှစ်သင်းကို ရွေးချယ်ပါ။")
    st.stop()

h2h_dict = {}
for g in games:
    if {g["home"], g["away"]} == {home_team, away_team}:
        h2h_dict[g.get("id") or f"{g['date']}_{g['home']}"] = g

for y in range(int(season) - 1, int(season) - int(past_seasons) - 1, -1):
    try:
        for g in parse_raw_matches(fetch_matches(api_token, league_code, y)):
            if {g["home"], g["away"]} == {home_team, away_team}:
                h2h_dict[g.get("id") or f"{g['date']}_{g['home']}"] = g
    except Exception:
        pass

if team_ids.get(home_team):
    try:
        for g in parse_raw_matches(fetch_team_history(api_token, team_ids[home_team])):
            if {g["home"], g["away"]} == {home_team, away_team}:
                h2h_dict[g.get("id") or f"{g['date']}_{g['home']}"] = g
    except Exception:
        pass

h2h = sorted(h2h_dict.values(), key=lambda x: x["date"])

st.subheader("၁။ မြန်မာကြေး နှင့် အသင်းသတင်း")
m1, m2, m3 = st.columns(3)
fav_team = m1.radio("အပေါ်သင်း (Favorite)", [home_team, away_team], horizontal=True)
body_str = m2.text_input("ဘော်ဒီကြေး (ဥပမာ: =, 1-50, 1+30)", "1-50")
total_str = m3.text_input("ဂိုးပေါင်းကြေး (ဥပမာ: 2+60, 3-40)", "2+60")

n1, n2 = st.columns(2)
h_news = n1.slider(f"{home_team} News xG (ဒဏ်ရာရ - / လူစုံ +)", -0.30, 0.20, 0.0, 0.05)
a_news = n2.slider(f"{away_team} News xG (ဒဏ်ရာရ - / လူစုံ +)", -0.30, 0.20, 0.0, 0.05)

avg_h = max(sum(g["hg"] for g in games) / len(games), 0.2)
avg_a = max(sum(g["ag"] for g in games) / len(games), 0.2)


def team_xg_stats(team):
    hg = [g["hg"] for g in games if g["home"] == team]
    hga = [g["ag"] for g in games if g["home"] == team]
    ag = [g["ag"] for g in games if g["away"] == team]
    aga = [g["hg"] for g in games if g["away"] == team]
    ha = (sum(hg) / len(hg) / avg_h) if hg else 1.0
    hd = (sum(hga) / len(hga) / avg_a) if hga else 1.0
    aa = (sum(ag) / len(ag) / avg_a) if ag else 1.0
    ad = (sum(aga) / len(aga) / avg_h) if aga else 1.0
    recent = [g for g in games if g["home"] == team or g["away"] == team][-form_n:]
    gf = sum(g["hg"] if g["home"] == team else g["ag"] for g in recent) / max(len(recent), 1)
    ga = sum(g["ag"] if g["home"] == team else g["hg"] for g in recent) / max(len(recent), 1)
    return ha, hd, aa, ad, gf, ga, recent


h_ha, h_hd, _, _, h_gf, h_ga, h_rec = team_xg_stats(home_team)
_, _, a_aa, a_ad, a_gf, a_ga, a_rec = team_xg_stats(away_team)

season_h, season_a = h_ha * a_ad * avg_h, a_aa * h_hd * avg_a
form_h, form_a = (h_gf + a_ga) / 2.0, (a_gf + h_ga) / 2.0

if h2h:
    h2h_h = sum(g["hg"] if g["home"] == home_team else g["ag"] for g in h2h) / len(h2h)
    h2h_a = sum(g["ag"] if g["home"] == home_team else g["hg"] for g in h2h) / len(h2h)
    lam_h = max(0.2, 0.55 * season_h + 0.30 * form_h + 0.15 * h2h_h + h_news)
    lam_a = max(0.2, 0.55 * season_a + 0.30 * form_a + 0.15 * h2h_a + a_news)
else:
    lam_h = max(0.2, 0.70 * season_h + 0.30 * form_h + h_news)
    lam_a = max(0.2, 0.70 * season_a + 0.30 * form_a + a_news)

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

st.subheader("၂။ ပွဲရလဒ် ခန့်မှန်းချက် (AI Prediction)")
k1, k2, k3, k4 = st.columns(4)
k1.metric(f"{home_team} Win", f"{hw * 100:.1f}%")
k2.metric("Draw", f"{dr * 100:.1f}%")
k3.metric(f"{away_team} Win", f"{aw * 100:.1f}%")
k4.metric("Best Score", f"{best_sc[0]} - {best_sc[1]} ({best_p * 100:.1f}%)")

g1, g2, g3, g4 = st.columns(4)
g1.metric("Over 2.5", f"{o25 * 100:.1f}%")
g2.metric("Under 2.5", f"{(1 - o25) * 100:.1f}%")
g3.metric("BTTS Yes", f"{btts * 100:.1f}%")
g4.metric("BTTS No", f"{(1 - btts) * 100:.1f}%")
st.caption(f"Expected Goals (xG): {home_team} {lam_h:.2f} - {lam_a:.2f} {away_team}")

st.subheader("၃။ မြန်မာကြေး ခွဲခြမ်းစိတ်ဖြာမှု")
bp, tp = parse_line(body_str), parse_line(total_str)
odds_rows = []
if bp:
    bg, badj = bp
    fav_home = fav_team == home_team
    fw = sum(p for h, a, p in matrix if ((h - a) if fav_home else (a - h)) > bg)
    ex = sum(p for h, a, p in matrix if ((h - a) if fav_home else (a - h)) == bg)
    dw = 1.0 - fw - ex
    fev = fw + ex * badj - dw
    dog_team = away_team if fav_home else home_team
    odds_rows.append({
        "Market": f"ဘော်ဒီ ({fav_team} {body_str.strip()})",
        "Side A": f"{fav_team}: EV {fev * 100:+.1f}% (နိုင် {fw * 100:.1f}%)",
        "Exact %": f"{ex * 100:.1f}%",
        "Side B": f"{dog_team}: EV {-fev * 100:+.1f}% (နိုင် {dw * 100:.1f}%)",
        "Pick": f"{fav_team} (အပေါ်)" if fev >= 0 else f"{dog_team} (အောက်)",
    })
else:
    st.warning("ဘော်ဒီကြေး ပုံစံမှားနေပါသည်။ `=`, `1-50` သို့မဟုတ် `1+30` ဟု ရိုက်ပါ။")

if tp:
    tg, tadj = tp
    ow = sum(p for h, a, p in matrix if (h + a) > tg)
    tex = sum(p for h, a, p in matrix if (h + a) == tg)
    uw = 1.0 - ow - tex
    oev = ow + tex * tadj - uw
    odds_rows.append({
        "Market": f"ဂိုးပေါင်း ({total_str.strip()})",
        "Side A": f"ဂိုးပေါ်: EV {oev * 100:+.1f}% (နိုင် {ow * 100:.1f}%)",
        "Exact %": f"{tex * 100:.1f}%",
        "Side B": f"ဂိုးအောက်: EV {-oev * 100:+.1f}% (နိုင် {uw * 100:.1f}%)",
        "Pick": "ဂိုးပေါ် (Over)" if oev >= 0 else "ဂိုးအောက် (Under)",
    })
else:
    st.warning("ဂိုးပေါင်းကြေး ပုံစံမှားနေပါသည်။ `2+60` သို့မဟုတ် `3-40` ဟု ရိုက်ပါ။")

if odds_rows:
    st.table(odds_rows)

