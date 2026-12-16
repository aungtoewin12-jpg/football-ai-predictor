import math
import os
import re
import requests
import streamlit as st

st.set_page_config(page_title="Football AI Predictor", layout="wide")
st.title("Football Match AI Predictor (Poisson + မြန်မာကြေး)")

DEFAULT_LEAGUES = {
    "Europe — Premier League (PL)": "PL",
    "Europe — Championship (ELC)": "ELC",
    "Europe — La Liga (PD)": "PD",
    "Europe — Serie A (SA)": "SA",
    "Europe — Bundesliga (BL1)": "BL1",
    "Europe — Ligue 1 (FL1)": "FL1",
    "Europe — Eredivisie (DED)": "DED",
    "Europe — Primeira Liga (PPL)": "PPL",
    "Europe — Champions League (CL)": "CL",
    "Europe — European Championship (EC)": "EC",
    "South America — Brazil Serie A (BSA)": "BSA",
    "International — FIFA World Cup (WC)": "WC",
}


def get_saved_token() -> str:
    keys = ("FOOTBALL_DATA_API_TOKEN", "FOOTBALL_DATA_TOKEN", "API_TOKEN")
    try:
        for key in keys:
            if key in st.secrets:
                return str(st.secrets[key]).strip()
    except Exception:
        pass
    for key in keys:
        val = os.environ.get(key)
        if val:
            return val.strip()
    return ""


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_finished_matches(token: str, code: str, season_year: int) -> list:
    scheme = "https://"
    host = "api." + "football-data" + ".org"
    path = f"/v4/competitions/{code.upper()}/matches"
    url = scheme + host + path
    headers = {"X-Auth-Token": token}
    params = {"season": int(season_year), "status": "FINISHED"}
    response = requests.get(url, headers=headers, params=params, timeout=(5, 10))
    response.raise_for_status()
    return response.json().get("matches", [])


with st.sidebar:
    st.header("ချိန်ညှိချက်များ (Settings)")
    saved_token = get_saved_token()
    api_token = st.text_input(
        "football-data.org API Token",
        value=saved_token,
        type="password",
        help="Secrets ထဲတွင် FOOTBALL_DATA_API_TOKEN သို့မဟုတ် FOOTBALL_DATA_TOKEN ဖြင့် သိမ်းထားပါက အလိုအလျောက် ဖြည့်ပေးပါမည်။",
    ).strip()

    league_label = st.selectbox("လိဂ် / ပြိုင်ပွဲ ရွေးချယ်ပါ", list(DEFAULT_LEAGUES.keys()))
    custom_code = st.text_input(
        "သို့မဟုတ် Custom League Code (Paid Plan အတွက်)",
        value="",
        placeholder="ဥပမာ: BSA, DED, PPL",
    ).strip().upper()
    league_code = custom_code if custom_code else DEFAULT_LEAGUES[league_label]
    season = st.number_input("ရာသီ (Season)", min_value=2020, max_value=2030, value=2026, step=1)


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
    matrix = []

    for h in range(max_goals + 1):
        ph = poisson_pmf(h, lam_home)
        for a in range(max_goals + 1):
            pa = poisson_pmf(a, lam_away)
            p = ph * pa
            matrix.append((h, a, p))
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
        matrix = [(h, a, p / total) for h, a, p in matrix]
        home_win /= total
        draw /= total
        away_win /= total
        over_25 /= total
        btts /= total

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
        "matrix": matrix,
    }


def parse_myanmar_line(text: str):
    cleaned = text.strip().replace(" ", "")
    if cleaned in ("=", "0", "0=", "သရေ"):
        return 0, 0.0
    match = re.fullmatch(r"(\d+)([+-])(\d{1,3})", cleaned)
    if not match:
        return None
    goals = int(match.group(1))
    sign = 1.0 if match.group(2) == "+" else -1.0
    pct = int(match.group(3))
    if pct > 100:
        return None
    return goals, sign * (pct / 100.0)


def eval_myanmar_body(matrix: list, fav_is_home: bool, goals: int, adj: float):
    fav_full_win = 0.0
    exact_push = 0.0
    fav_full_loss = 0.0

    for h, a, p in matrix:
        margin = (h - a) if fav_is_home else (a - h)
        if margin > goals:
            fav_full_win += p
        elif margin == goals:
            exact_push += p
        else:
            fav_full_loss += p

    fav_ev = fav_full_win * 1.0 + exact_push * adj - fav_full_loss * 1.0
    dog_ev = -fav_ev
    return {
        "fav_full_win": fav_full_win,
        "exact": exact_push,
        "dog_full_win": fav_full_loss,
        "fav_ev": fav_ev,
        "dog_ev": dog_ev,
    }


def eval_myanmar_total(matrix: list, goals: int, adj: float):
    over_full_win = 0.0
    exact_push = 0.0
    under_full_win = 0.0

    for h, a, p in matrix:
        tot = h + a
        if tot > goals:
            over_full_win += p
        elif tot == goals:
            exact_push += p
        else:
            under_full_win += p

    over_ev = over_full_win * 1.0 + exact_push * adj - under_full_win * 1.0
    under_ev = -over_ev
    return {
        "over_full_win": over_full_win,
        "exact": exact_push,
        "under_full_win": under_full_win,
        "over_ev": over_ev,
        "under_ev": under_ev,
    }


if not api_token:
    st.info(
        "ဘယ်ဘက် Sidebar ရှိ API Token အကွက်တွင် သင့် football-data.org token ကို ထည့်ပါ "
        "(သို့မဟုတ် Streamlit Cloud Secrets ထဲတွင် FOOTBALL_DATA_API_TOKEN အမည်ဖြင့် သိမ်းထားပါ)။"
    )
    st.stop()

try:
    api_token.encode("latin-1")
except UnicodeEncodeError:
    st.error("API Token ထဲတွင် အင်္ဂလိပ်အက္ခရာ/ဂဏန်း မဟုတ်သော စာလုံး ပါဝင်နေပါသည်။ စာလုံး ၃၂ လုံးပါ token အစစ်ကို ပြန်ထည့်ပါ။")
    st.stop()

try:
    with st.spinner(f"{league_code} ({int(season)}) အချက်အလက်များ ရယူနေပါသည်..."):
        matches = fetch_finished_matches(api_token, league_code, int(season))
except requests.exceptions.HTTPError as exc:
    status_code = exc.response.status_code if exc.response is not None else "Unknown"
    if status_code == 403:
        st.error(
            f"HTTP 403: လက်ရှိ Free Tier တွင် '{league_code}' ကို ခွင့်မပြုပါ။ "
            "PL, ELC, PD, SA, BL1, FL1, DED, PPL, CL, EC, BSA, WC တို့ကိုသာ ရွေးချယ်ပါ။"
        )
    elif status_code == 429:
        st.error("HTTP 429: တစ်မိနစ်လျှင် ခေါ်ယူခွင့် (၁၀ ကြိမ်) ပြည့်သွားပါသည်။ ၁ မိနစ်ခန့် စောင့်ပြီး ပြန်စမ်းပါ။")
    else:
        st.error(f"API HTTP အမှား ({status_code}): Token သို့မဟုတ် လိဂ်/ရာသီကို ပြန်စစ်ပါ။")
    st.stop()
except requests.exceptions.RequestException as exc:
    st.error(f"API ချိတ်ဆက်မှု အချိန်ကျော်/အမှားဖြစ်နေပါသည်: {exc}")
    st.stop()

ratings, avg_home, avg_away = build_team_ratings(matches)
if not ratings:
    st.warning(f"{league_code} ({int(season)}) အတွက် ပြီးဆုံးပြီးသော ပွဲစဉ် မတွေ့သေးပါ။ ဘယ်ဘက်တွင် Season ကို 2025 ပြောင်း၍ စမ်းကြည့်ပါ။")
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




