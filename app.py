import math
import os
import requests
import streamlit as st

st.set_page_config(page_title="Football AI Predictor", layout="wide")
st.title("Football Match AI Predictor (Poisson Model)")

LEAGUES = {
    "Premier League (PL)": "PL",
    "La Liga (PD)": "PD",
    "Serie A (SA)": "SA",
    "Bundesliga (BL1)": "BL1",
    "Ligue 1 (FL1)": "FL1",
}


def get_saved_token() -> str:
    try:
        if "FOOTBALL_DATA_TOKEN" in st.secrets:
            return str(st.secrets["FOOTBALL_DATA_TOKEN"]).strip()
        if "API_TOKEN" in st.secrets:
            return str(st.secrets["API_TOKEN"]).strip()
    except Exception:
        pass
    return (
        os.environ.get("FOOTBALL_DATA_TOKEN")
        or os.environ.get("API_TOKEN")
        or ""
    ).strip()


with st.sidebar:
    st.header("ချိန်ညှိချက်များ (Settings)")
    saved_token = get_saved_token()
    api_token = st.text_input(
        "football-data.org API Token",
        value=saved_token,
        type="password",
        help="Streamlit Secrets သို့မဟုတ် Environment Variable တွင် ထည့်ထားပါက အလိုအလျောက် ဖြည့်ပေးပါမည်။",
    ).strip()
    league_label = st.selectbox("လိဂ် ရွေးချယ်ပါ", list(LEAGUES.keys()))
    league_code = LEAGUES[league_label]
    season = st.number_input("ရာသီ (Season)", min_value=2020, max_value=2030, value=2026, step=1)


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_finished_matches(token: str, code: str, season_year: int) -> list:
    host = "api." + "football-data.org"
    url = f"https://{host}/v4/competitions/{code.upper()}/matches"
    headers = {"X-Auth-Token": token}
    params = {"season": int(season_year), "status": "FINISHED"}
    response = requests.get(url, headers=headers, params=params, timeout=15)
    response.raise_for_status()
    return response.json().get("matches", [])


def poisson_pmf(k: int, lam: float) -> float:
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def build_team_ratings(matches: list):
    stats = {}
    total_home_goals = 0
    total_away_goals = 0
    played = 0

    for match in matches:
        score = match.get("score", {}).get("fullTime", {})
        hg = score.get("home")
        ag = score.get("away")
        home_name = match.get("homeTeam", {}).get("name")
        away_name = match.get("awayTeam", {}).get("name")
        if hg is None or ag is None or not home_name or not away_name:
            continue

        played += 1
        total_home_goals += hg
        total_away_goals += ag

        for name in (home_name, away_name):
            if name not in stats:
                stats[name] = {"hg": 0, "hga": 0, "hp": 0, "ag": 0, "aga": 0, "ap": 0}

        stats[home_name]["hg"] += hg
        stats[home_name]["hga"] += ag
        stats[home_name]["hp"] += 1

        stats[away_name]["ag"] += ag
        stats[away_name]["aga"] += hg
        stats[away_name]["ap"] += 1

    if played == 0:
        return None, 0.0, 0.0

    avg_home = max(total_home_goals / played, 0.2)
    avg_away = max(total_away_goals / played, 0.2)

    ratings = {}
    for team, s in stats.items():
        home_attack = (s["hg"] / s["hp"]) / avg_home if s["hp"] > 0 else 1.0
        home_defense = (s["hga"] / s["hp"]) / avg_away if s["hp"] > 0 else 1.0
        away_attack = (s["ag"] / s["ap"]) / avg_away if s["ap"] > 0 else 1.0
        away_defense = (s["aga"] / s["ap"]) / avg_home if s["ap"] > 0 else 1.0
        ratings[team] = {
            "home_attack": max(home_attack, 0.2),
            "home_defense": max(home_defense, 0.2),
            "away_attack": max(away_attack, 0.2),
            "away_defense": max(away_defense, 0.2),
        }

    return ratings, avg_home, avg_away


def predict_match(lam_home: float, lam_away: float, max_goals: int = 8):
    home_win = 0.0
    draw = 0.0
    away_win = 0.0
    over_25 = 0.0
    btts = 0.0
    best_score = (0, 0)
    best_prob = -1.0

    for h in range(max_goals + 1):
        ph = poisson_pmf(h, lam_home)
        for a in range(max_goals + 1):
            pa = poisson_pmf(a, lam_away)
            p = ph * pa
            if p > best_prob:
                best_prob = p
                best_score = (h, a)
            if h > a:
                home_win += p
            elif h == a:
                draw += p
            else:
                away_win += p
            if h + a > 2:
                over_25 += p
            if h > 0 and a > 0:
                btts += p

    total = home_win + draw + away_win
    if total > 0:
        home_win /= total
        draw /= total
        away_win /= total

    return {
        "home_win": home_win,
        "draw": draw,
        "away_win": away_win,
        "over_25": over_25,
        "under_25": max(0.0, 1.0 - over_25),
        "btts_yes": btts,
        "btts_no": max(0.0, 1.0 - btts),
        "best_score": best_score,
        "best_prob": best_prob,
    }


if not api_token:
    st.info(
        "ဘယ်ဘက် Sidebar ရှိ API Token အကွက်တွင် သင့် football-data.org token ကို ထည့်ပါ "
        "(သို့မဟုတ် Streamlit Cloud Secrets ထဲတွင် FOOTBALL_DATA_TOKEN အမည်ဖြင့် သိမ်းထားပါ)။"
    )
    st.stop()

try:
    with st.spinner("API မှ ပွဲစဉ်အချက်အလက်များ ရယူနေပါသည်..."):
        matches = fetch_finished_matches(api_token, league_code, int(season))
except requests.exceptions.HTTPError as exc:
    status_code = exc.response.status_code if exc.response is not None else "Unknown"
    st.error(f"API HTTP အမှား ({status_code}): API Token သို့မဟုတ် ရွေးချယ်ထားသော လိဂ်/ရာသီကို ပြန်စစ်ပါ။")
    st.stop()
except requests.exceptions.RequestException as exc:
    st.error(f"API ချိတ်ဆက်မှု အမှားဖြစ်နေပါသည်: {exc}")
    st.stop()

ratings, avg_home, avg_away = build_team_ratings(matches)
if not ratings:
    st.warning(f"{league_code} ({int(season)}) အတွက် ပြီးဆုံးပြီးသော ပွဲစဉ်အချက်အလက် မတွေ့သေးပါ။ ဘယ်ဘက်တွင် Season ကို 2025 ပြောင်း၍ စမ်းကြည့်ပါ။")
    st.stop()

teams = sorted(ratings.keys())
st.success(f"{league_code} ({int(season)}) မှ ပြီးဆုံးပြီးသော ပွဲစဉ် {len(matches)} ပွဲကို ရယူတွက်ချက်ထားပါသည်။")

col1, col2 = st.columns(2)
with col1:
    home_team = st.selectbox("အိမ်ကွင်းအသင်း (Home Team)", teams, index=0)
with col2:
    away_index = 1 if len(teams) > 1 else 0
    away_team = st.selectbox("အဝေးကွင်းအသင်း (Away Team)", teams, index=away_index)

if home_team == away_team:
    st.warning("မတူညီသော အသင်းနှစ်သင်းကို ရွေးချယ်ပါ။")
    st.stop()

lam_home = ratings[home_team]["home_attack"] * ratings[away_team]["away_defense"] * avg_home
lam_away = ratings[away_team]["away_attack"] * ratings[home_team]["home_defense"] * avg_away
pred = predict_match(lam_home, lam_away)

st.subheader("ပွဲစဉ် ခန့်မှန်းချက် (Model Probabilities)")
m1, m2, m3, m4 = st.columns(4)
m1.metric(f"{home_team} နိုင်ခြေ", f"{pred['home_win'] * 100:.1f}%")
m2.metric("သရေကျခြေ", f"{pred['draw'] * 100:.1f}%")
m3.metric(f"{away_team} နိုင်ခြေ", f"{pred['away_win'] * 100:.1f}%")
m4.metric("အဖြစ်နိုင်ဆုံး ရလဒ်", f"{pred['best_score'][0]} - {pred['best_score'][1]} ({pred['best_prob'] * 100:.1f}%)")

g1, g2, g3, g4 = st.columns(4)
g1.metric("Over 2.5 Goals", f"{pred['over_25'] * 100:.1f}%")
g2.metric("Under 2.5 Goals", f"{pred['under_25'] * 100:.1f}%")
g3.metric("BTTS (Yes)", f"{pred['btts_yes'] * 100:.1f}%")
g4.metric("BTTS (No)", f"{pred['btts_no'] * 100:.1f}%")

st.caption(f"မျှော်မှန်းဂိုး (Expected Goals): {home_team} {lam_home:.2f} - {lam_away:.2f} {away_team}")

st.subheader("Market Odds နှိုင်းယှဉ်ချက် (Implied Probability & Edge)")
o1, o2, o3 = st.columns(3)
with o1:
    open_h = st.number_input("Home Opening Odds", min_value=1.01, value=2.10, step=0.05)
    curr_h = st.number_input("Home Current Odds", min_value=1.01, value=2.00, step=0.05)
with o2:
    open_d = st.number_input("Draw Opening Odds", min_value=1.01, value=3.40, step=0.05)
    curr_d = st.number_input("Draw Current Odds", min_value=1.01, value=3.50, step=0.05)
with o3:
    open_a = st.number_input("Away Opening Odds", min_value=1.01, value=3.60, step=0.05)
    curr_a = st.number_input("Away Current Odds", min_value=1.01, value=3.75, step=0.05)

raw_implied = [1.0 / curr_h, 1.0 / curr_d, 1.0 / curr_a]
overround = sum(raw_implied)
fair_implied = [p / overround for p in raw_implied]

rows = [
    ("Home Win", pred["home_win"], fair_implied[0], open_h, curr_h),
    ("Draw", pred["draw"], fair_implied[1], open_d, curr_d),
    ("Away Win", pred["away_win"], fair_implied[2], open_a, curr_a),
]

st.table(
    [
        {
            "Outcome": label,
            "Model %": f"{mp * 100:.1f}%",
            "Market Fair %": f"{ip * 100:.1f}%",
            "Model Edge": f"{(mp - ip) * 100:+.1f}%",
            "Odds Move": f"{oo:.2f} -> {co:.2f} ({co - oo:+.2f})",
        }
        for label, mp, ip, oo, co in rows
    ]
)








