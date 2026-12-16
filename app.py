import math
import os
import requests
import streamlit as st

st.set_page_config(page_title="Football AI Predictor", layout="wide")
st.title("Football Match AI Predictor (Poisson + Form Analysis)")

LEAGUES = {
    "Premier League (PL)": "PL",
    "La Liga (PD)": "PD",
    "Serie A (SA)": "SA",
    "Bundesliga (BL1)": "BL1",
    "Ligue 1 (FL1)": "FL1",
}


def get_saved_token() -> str:
    try:
        if "FOOTBALL_DATA_API_TOKEN" in st.secrets:
            return str(st.secrets["FOOTBALL_DATA_API_TOKEN"]).strip()
        if "FOOTBALL_DATA_TOKEN" in st.secrets:
            return str(st.secrets["FOOTBALL_DATA_TOKEN"]).strip()
        if "API_TOKEN" in st.secrets:
            return str(st.secrets["API_TOKEN"]).strip()
    except Exception:
        pass
    return (
        os.environ.get("FOOTBALL_DATA_API_TOKEN")
        or os.environ.get("FOOTBALL_DATA_TOKEN")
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
    form_window = st.slider("လတ်တလော ခြေစွမ်းကြည့်မည့် ပွဲအရေအတွက်", min_value=3, max_value=10, value=5)
    form_weight = st.slider("လတ်တလော ခြေစွမ်း အလေးချိန် (%)", min_value=0, max_value=60, value=30, step=5)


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


def extract_clean_matches(matches: list) -> list:
    cleaned = []
    for match in matches:
        score = match.get("score", {}).get("fullTime", {})
        hg = score.get("home")
        ag = score.get("away")
        home_name = match.get("homeTeam", {}).get("name")
        away_name = match.get("awayTeam", {}).get("name")
        if hg is None or ag is None or not home_name or not away_name:
            continue
        cleaned.append(
            {
                "date": str(match.get("utcDate", ""))[:10],
                "home": home_name,
                "away": away_name,
                "hg": int(hg),
                "ag": int(ag),
            }
        )
    cleaned.sort(key=lambda m: m["date"])
    return cleaned


def build_team_ratings(cleaned_matches: list):
    stats = {}
    total_home_goals = 0
    total_away_goals = 0
    played = 0

    for m in cleaned_matches:
        home_name = m["home"]
        away_name = m["away"]
        hg = m["hg"]
        ag = m["ag"]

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


def analyze_recent_form(cleaned_matches: list, team_name: str, window: int):
    team_games = [m for m in cleaned_matches if m["home"] == team_name or m["away"] == team_name]
    recent = team_games[-window:]
    if not recent:
        return {"games": [], "summary": "-", "gf_avg": 1.2, "ga_avg": 1.2, "points": 0}

    gf_total = 0
    ga_total = 0
    points = 0
    badges = []
    rows = []

    for m in reversed(recent):
        is_home = m["home"] == team_name
        gf = m["hg"] if is_home else m["ag"]
        ga = m["ag"] if is_home else m["hg"]
        opp = m["away"] if is_home else m["home"]
        venue = "H" if is_home else "A"

        gf_total += gf
        ga_total += ga
        if gf > ga:
            res = "W"
            points += 3
        elif gf == ga:
            res = "D"
            points += 1
        else:
            res = "L"

        badges.append(res)
        rows.append(
            {
                "Date": m["date"],
                "Venue": venue,
                "Opponent": opp,
                "Score": f"{gf} - {ga}",
                "Result": res,
            }
        )

    count = len(recent)
    return {
        "games": rows,
        "summary": " ".join(badges),
        "gf_avg": gf_total / count,
        "ga_avg": ga_total / count,
        "points": points,
    }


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

cleaned_matches = extract_clean_matches(matches)
ratings, avg_home, avg_away = build_team_ratings(cleaned_matches)
if not ratings:
    st.warning(f"{league_code} ({int(season)}) အတွက် ပြီးဆုံးပြီးသော ပွဲစဉ်အချက်အလက် မတွေ့သေးပါ။ ဘယ်ဘက်တွင် Season ကို 2025 ပြောင်း၍ စမ်းကြည့်ပါ။")
    st.stop()

teams = sorted(ratings.keys())
latest_date = cleaned_matches[-1]["date"]
st.success(
    f"{league_code} ({int(season)}) မှ ပြီးဆုံးပြီးသော ပွဲစဉ် {len(cleaned_matches)} ပွဲ "
    f"(နောက်ဆုံးရက်စွဲ: {latest_date}) ကို ရယူတွက်ချက်ထားပါသည်။"
)

col1, col2 = st.columns(2)
with col1:
    home_team = st.selectbox("အိမ်ကွင်းအသင်း (Home Team)", teams, index=0)
with col2:
    away_index = 1 if len(teams) > 1 else 0
    away_team = st.selectbox("အဝေးကွင်းအသင်း (Away Team)", teams, index=away_index)

if home_team == away_team:
    st.warning("မတူညီသော အသင်းနှစ်သင်းကို ရွေးချယ်ပါ။")
    st.stop()

home_form = analyze_recent_form(cleaned_matches, home_team, form_window)
away_form = analyze_recent_form(cleaned_matches, away_team, form_window)

base_home = ratings[home_team]["home_attack"] * ratings[away_team]["away_defense"] * avg_home
base_away = ratings[away_team]["away_attack"] * ratings[home_team]["home_defense"] * avg_away

form_home_xg = max((home_form["gf_avg"] + away_form["ga_avg"]) / 2.0, 0.2)
form_away_xg = max((away_form["gf_avg"] + home_form["ga_avg"]) / 2.0, 0.2)

w = form_weight / 100.0
lam_home = (1.0 - w) * base_home + w * form_home_xg
lam_away = (1.0 - w) * base_away + w * form_away_xg
pred = predict_match(lam_home, lam_away)

st.subheader("ပွဲစဉ် ခန့်မှန်းချက် (Season + Recent Form Model)")
m1, m2, m3, m4 = st.columns(4)
m1.metric(f"{home_team} နိုင်ခြေ", f"{pred['home_win'] * 100:.1f}%")
m2.metric("သရေကျခြေ", f"{pred['draw'] * 100:.1f}%")
m3.metric(f"{away_team} နိုင်ခြေ", f"{pred['away_win'] * 100:.1f}%")
m4.metric("အဖြစ်နိုင်ဆုံး ရလဒ်", f"{pred['best_score'][0]} - {pred['best_score'][1]} ({pred['best_prob'] * 100:.1f}%)")

g1, g2, g3, g4 = st.columns(4)
g1.metric("Over 2.5 Goals", f"{pred['over_25'] * 100:.1f}%")
g2.metric("Under 2.5 Goals", f"{pred['under_25'] * 100:.1f}%")






