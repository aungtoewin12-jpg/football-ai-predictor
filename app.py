import streamlit as st
import pandas as pd
import numpy as np
import requests
from datetime import datetime, timedelta, timezone
from scipy.stats import poisson

st.set_page_config(page_title="Football AI Predictor", page_icon="⚽", layout="wide")
st.title("⚽ AI Football Match & Statistic Dashboard")
st.write("football-data.org v4 API နှင့် The Odds API တို့ကို ပေါင်းစပ်၍ Poisson နှင့် ဈေးကွက်သုံးသပ်ပေးသည့်စနစ်")

LEAGUES = {
    "Premier League (England)": {"fd": "PL", "odds": "soccer_epl"},
    "La Liga (Spain)": {"fd": "PD", "odds": "soccer_spain_la_liga"},
    "Serie A (Italy)": {"fd": "SA", "odds": "soccer_italy_serie_a"},
    "Bundesliga (Germany)": {"fd": "BL1", "odds": "soccer_germany_bundesliga"},
    "Ligue 1 (France)": {"fd": "FL1", "odds": "soccer_france_ligue_one"},
}

c_league, c_season = st.columns([2, 1])
with c_league:
    selected_league_name = st.selectbox("လိဂ် ရွေးချယ်ပါ (League)", list(LEAGUES.keys()), index=0)
    competition_code = LEAGUES[selected_league_name]["fd"]
    odds_sport_key = LEAGUES[selected_league_name]["odds"]
with c_season:
    season_year = st.selectbox("ရာသီစတင်နှစ် (Season)", [2026, 2025, 2024], index=0)


@st.cache_data(ttl=3600)
def load_all_matches(competition: str, season: int):
    token = st.secrets["FOOTBALL_DATA_API_TOKEN"]
    url = f"https://football-data.org{competition}/matches"
    headers = {"X-Auth-Token": token}
    params = {"season": season}
    response = requests.get(url, headers=headers, params=params, timeout=15)
    response.raise_for_status()
    matches = response.json().get("matches", [])

    finished_rows = []
    upcoming_rows = []

    for m in matches:
        status = m.get("status")
        home_name = m.get("homeTeam", {}).get("name")
        away_name = m.get("awayTeam", {}).get("name")
        utc_date = m.get("utcDate")
        if not home_name or not away_name:
            continue

        if status == "FINISHED":
            ft = m.get("score", {}).get("fullTime", {})
            if ft.get("home") is not None and ft.get("away") is not None:
                finished_rows.append({
                    "HomeTeam": home_name,
                    "AwayTeam": away_name,
                    "FTHG": ft["home"],
                    "FTAG": ft["away"],
                })
        elif status in ("SCHEDULED", "TIMED"):
            upcoming_rows.append({
                "utcDate": utc_date,
                "HomeTeam": home_name,
                "AwayTeam": away_name,
            })

    return pd.DataFrame(finished_rows), pd.DataFrame(upcoming_rows)


@st.cache_data(ttl=1800)
def load_market_odds(sport_key: str) -> list:
    api_key = st.secrets.get("ODDS_API_KEY", "").strip()
    if not api_key:
        return []
    url = f"https://the-odds-api.com{sport_key}/odds"
    params = {
        "apiKey": api_key,
        "regions": "eu",
        "markets": "h2h,totals",
        "oddsFormat": "decimal",
    }
    response = requests.get(url, params=params, timeout=15)
    response.raise_for_status()
    return response.json()


def predict_match(home_team: str, away_team: str, home_stats: pd.DataFrame, away_stats: pd.DataFrame, avg_home: float, avg_away: float):
    home_attack = home_stats.loc[home_team, "home_scored"] / avg_home
    away_defense = away_stats.loc[away_team, "away_conceded"] / avg_home
    home_xg = home_attack * away_defense * avg_home

    away_attack = away_stats.loc[away_team, "away_scored"] / avg_away
    home_defense = home_stats.loc[home_team, "home_conceded"] / avg_away
    away_xg = away_attack * home_defense * avg_away

    max_goals = 9
    prob_matrix = np.zeros((max_goals, max_goals))
    for i in range(max_goals):
        for j in range(max_goals):
            prob_matrix[i, j] = poisson.pmf(i, home_xg) * poisson.pmf(j, away_xg)
    prob_matrix = prob_matrix / np.sum(prob_matrix)

    home_win_prob = float(np.sum(np.tril(prob_matrix, -1)) * 100)
    draw_prob = float(np.sum(np.diag(prob_matrix)) * 100)
    away_win_prob = float(np.sum(np.triu(prob_matrix, 1)) * 100)

    under_25_prob = float(sum(
        prob_matrix[i, j]
        for i in range(max_goals)
        for j in range(max_goals)
        if i + j <= 2
    ) * 100)
    over_25_prob = 100.0 - under_25_prob

    btts_yes_prob = float(sum(
        prob_matrix[i, j]
        for i in range(1, max_goals)
        for j in range(1, max_goals)
    ) * 100)
    btts_no_prob = 100.0 - btts_yes_prob

    max_idx = np.unravel_index(np.argmax(prob_matrix), prob_matrix.shape)
    most_likely_score = f"{max_idx[0]} - {max_idx[1]}"
    most_likely_prob = float(prob_matrix[max_idx] * 100)

    return {
        "home_xg": home_xg,
        "away_xg": away_xg,
        "home_win": home_win_prob,
        "draw": draw_prob,
        "away_win": away_win_prob,
        "over_25": over_25_prob,
        "under_25": under_25_prob,
        "btts_yes": btts_yes_prob,
        "btts_no": btts_no_prob,
        "score": most_likely_score,
        "score_prob": most_likely_prob,
    }


def match_team_name(fd_name: str, odds_name: str) -> bool:
    stop_words = {"fc", "afc", "cf", "sc", "ac", "ssc", "as", "rc", "rcd", "ud", "cd", "club", "de"}
    tokens_a = {t for t in fd_name.lower().replace("&", " ").split() if t not in stop_words and len(t) > 2}
    tokens_b = {t for t in odds_name.lower().replace("&", " ").split() if t not in stop_words and len(t) > 2}
    return bool(tokens_a and tokens_b and (tokens_a & tokens_b))


def extract_live_odds(events: list, home_team: str, away_team: str):
    for ev in events:
        if match_team_name(home_team, ev.get("home_team", "")) and match_team_name(away_team, ev.get("away_team", "")):
            h_prices, d_prices, a_prices, o25_prices, u25_prices = [], [], [], [], []
            for bm in ev.get("bookmakers", []):
                for mk in bm.get("markets", []):
                    if mk.get("key") == "h2h":
                        for out in mk.get("outcomes", []):
                            name = out.get("name", "")
                            if name == ev.get("home_team"):
                                h_prices.append(out["price"])
                            elif name == ev.get("away_team"):
                                a_prices.append(out["price"])
                            elif name.lower() == "draw":
                                d_prices.append(out["price"])
                    elif mk.get("key") == "totals":
                        for out in mk.get("outcomes", []):
                            if out.get("point") == 2.5:
                                if out.get("name") == "Over":
                                    o25_prices.append(out["price"])
                                elif out.get("name") == "Under":
                                    u25_prices.append(out["price"])
            if h_prices and d_prices and a_prices:
                return {
                    "home": float(np.mean(h_prices)),
                    "draw": float(np.mean(d_prices)),
                    "away": float(np.mean(a_prices)),
                    "over25": float(np.mean(o25_prices)) if o25_prices else None,
                    "under25": float(np.mean(u25_prices)) if u25_prices else None,
                    "books": len(h_prices),
                }
    return None


def no_vig_shares(odds_list: list) -> list:
    inv = [1.0 / o for o in odds_list]
    total = sum(inv)
    return [(x / total) * 100.0 for x in inv]


def odds_trend_label(open_odd: float, curr_odd: float) -> str:
    diff = curr_odd - open_odd
    if diff <= -0.05:
        return f"ကျဆင်း ({diff:+.2f} - ငွေဝင်အားကောင်း)"
    if diff >= 0.05:
        return f"မြင့်တက် ({diff:+.2f} - ဝယ်လိုအားလျော့)"
    return f"တည်ငြိမ် ({diff:+.2f})"


try:
    df_finished, df_upcoming = load_all_matches(competition_code, season_year)
except KeyError:
    st.error("Streamlit Secrets ထဲတွင် FOOTBALL_DATA_API_TOKEN မထည့်ရသေးပါ။")
    st.stop()
except Exception as e:
    st.error(f"API မှ အချက်အလက် ရယူရာတွင် အမှားဖြစ်နေပါသည်: {e}")
    st.stop()

if df_finished.empty:
    st.warning("ရွေးချယ်ထားသော လိဂ်နှင့် ရာသီအတွက် ပြီးဆုံးပြီးသော ပွဲစဉ်အချက်အလက် မရှိသေးပါ။")
    st.stop()

avg_home_goals = df_finished["FTHG"].mean()
avg_away_goals = df_finished["FTAG"].mean()

home_stats = df_finished.groupby("HomeTeam").agg(
    home_scored=("FTHG", "mean"),
    home_conceded=("FTAG", "mean"),
)
away_stats = df_finished.groupby("AwayTeam").agg(
    away_scored=("FTAG", "mean"),
    away_conceded=("FTHG", "mean"),
)

valid_teams = sorted(set(home_stats.index).intersection(set(away_stats.index)))

tab_dash, tab_single = st.tabs(["📈 ဒီတစ်ပတ် ပွဲစဉ် Statistic Dashboard", "🔍 တစ်ပွဲချင်း ခန့်မှန်းမှု & ကြေးသုံးသပ်ချက်"])

# ==========================================
# TAB 1: WEEKLY STATISTIC DASHBOARD
# ==========================================
with tab_dash:
    st.subheader(f"📅 {selected_league_name} - လာမည့်ပွဲစဉ်များ စာရင်းအင်းချုပ်")
    days_ahead = st.slider("ကြည့်ရှုလိုသည့် ရက်အပိုင်းအခြား (လာမည့် ရက်ပေါင်း)", min_value=3, max_value=14, value=7)

    if df_upcoming.empty:
        st.info("လက်ရှိ ရွေးချယ်ထားသော ရာသီအတွက် ကစားရန်ကျန်ရှိသည့် ပွဲစဉ်ဇယား မတွေ့ရသေးပါ။")
    else:
        df_up = df_upcoming.copy()
        df_up["dt"] = pd.to_datetime(df_up["utcDate"], utc=True, errors="coerce")
        now_utc = datetime.now(timezone.utc)
        cutoff_utc = now_utc + timedelta(days=days_ahead)

        weekly_df = df_up[(df_up["dt"] >= now_utc - timedelta(hours=3)) & (df_up["dt"] <= cutoff_utc)].sort_values("dt")
        if weekly_df.empty:
            weekly_df = df_up.sort_values("dt").head(10)
            st.caption("လာမည့်ရက်ပိုင်းအတွင်း ပွဲစဉ်မရှိသဖြင့် အနီးစပ်ဆုံး ကစားမည့် ပွဲစဉ် ၁၀ ပွဲကို ပြသထားပါသည်။")

        dash_rows = []
        mmt_tz = timezone(timedelta(hours=6, minutes=30))

        for _, row in weekly_df.iterrows():
            ht = row["HomeTeam"]
            at = row["AwayTeam"]









