import streamlit as st
import pandas as pd
import numpy as np
import requests
from scipy.stats import poisson

st.set_page_config(page_title="Football AI Predictor", page_icon="⚽", layout="centered")
st.title("⚽ AI Football Match & Market Analyzer")
st.write("football-data.org v4 API နှင့် The Odds API တို့ကို ပေါင်းစပ်၍ Poisson နှင့် ကြေးအတက်အကျ သုံးသပ်ပေးသည့်စနစ်")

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
def load_data(competition: str, season: int) -> pd.DataFrame:
    token = st.secrets["FOOTBALL_DATA_API_TOKEN"]
    url = f"https://football-data.org{competition}/matches"
    headers = {"X-Auth-Token": token}
    params = {"season": season, "status": "FINISHED"}
    response = requests.get(url, headers=headers, params=params, timeout=15)
    response.raise_for_status()
    matches = response.json().get("matches", [])

    rows = []
    for m in matches:
        ft = m.get("score", {}).get("fullTime", {})
        if ft.get("home") is not None and ft.get("away") is not None:
            rows.append({
                "HomeTeam": m["homeTeam"]["name"],
                "AwayTeam": m["awayTeam"]["name"],
                "FTHG": ft["home"],
                "FTAG": ft["away"],
            })
    return pd.DataFrame(rows)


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
    df = load_data(competition_code, season_year)
except KeyError:
    st.error("Streamlit Secrets ထဲတွင် FOOTBALL_DATA_API_TOKEN မထည့်ရသေးပါ။")
    st.stop()
except Exception as e:
    st.error(f"API မှ အချက်အလက် ရယူရာတွင် အမှားဖြစ်နေပါသည်: {e}")
    st.stop()

if df.empty:
    st.warning("ရွေးချယ်ထားသော လိဂ်နှင့် ရာသီအတွက် ပြီးဆုံးပြီးသော ပွဲစဉ်အချက်အလက် မရှိသေးပါ။")
    st.stop()

avg_home_goals = df["FTHG"].mean()
avg_away_goals = df["FTAG"].mean()

home_stats = df.groupby("HomeTeam").agg(
    home_scored=("FTHG", "mean"),
    home_conceded=("FTAG", "mean"),
)
away_stats = df.groupby("AwayTeam").agg(
    away_scored=("FTAG", "mean"),
    away_conceded=("FTAG", "mean"),
)

teams = sorted(set(home_stats.index).intersection(set(away_stats.index)))

col1, col2 = st.columns(2)
with col1:
    home_team = st.selectbox("အိမ်ရှင်အသင်း (Home Team)", teams, index=0, key=f"home_{competition_code}_{season_year}")
with col2:
    away_team = st.selectbox("ဧည့်သည်အသင်း (Away Team)", teams, index=1, key=f"away_{competition_code}_{season_year}")

live_odds = None
try:
    market_events = load_market_odds(odds_sport_key)
    live_odds = extract_live_odds(market_events, home_team, away_team)
except Exception:
    live_odds = None

with st.expander("💹 အဖွင့်ကြေး / လက်ရှိကြေး (Decimal Odds) ချိန်ညှိရန်", expanded=(live_odds is None)):
    default_h = round(live_odds["home"], 2) if live_odds else 2.10
    default_d = round(live_odds["draw"], 2) if live_odds else 3.40
    default_a = round(live_odds["away"], 2) if live_odds else 3.30
    oc1, oc2, oc3 = st.columns(3)
    with oc1:
        open_h = st.number_input("အိမ်ရှင် အဖွင့်ကြေး", min_value=1.01, value=default_h, step=0.05)
        curr_h = st.number_input("အိမ်ရှင် လက်ရှိကြေး", min_value=1.01, value=default_h, step=0.05)
    with oc2:
        open_d = st.number_input("သရေ အဖွင့်ကြေး", min_value=1.01, value=default_d, step=0.05)
        curr_d = st.number_input("သရေ လက်ရှိကြေး", min_value=1.01, value=default_d, step=0.05)
    with oc3:
        open_a = st.number_input("ဧည့်သည် အဖွင့်ကြေး", min_value=1.01, value=default_a, step=0.05)
        curr_a = st.number_input("ဧည့်သည် လက်ရှိကြေး", min_value=1.01, value=default_a, step=0.05)

if home_team == away_team:
    st.warning("မတူညီသော အသင်းနှစ်သင်းကို ရွေးချယ်ပေးပါ။")
elif st.button("AI နှင့် ဈေးကွက်သုံးသပ်ချက် တွက်ချက်မည်", type="primary", use_container_width=True):
    home_attack = home_stats.loc[home_team, "home_scored"] / avg_home_goals
    away_defense = away_stats.loc[away_team, "away_conceded"] / avg_home_goals
    home_xg = home_attack * away_defense * avg_home_goals

    away_attack = away_stats.loc[away_team, "away_scored"] / avg_away_goals
    home_defense = home_stats.loc[home_team, "home_conceded"] / avg_away_goals
    away_xg = away_attack * home_defense * avg_away_goals

    # ဂိုးရလဒ် 0 မှ 8 အထိ Poisson Probability Matrix တွက်ချက်ခြင်း
    max_goals = 9
    prob_matrix = np.zeros((max_goals, max_goals))
    for i in range(max_goals):
        for j in range(max_goals):
            prob_matrix[i, j] = poisson.pmf(i, home_xg) * poisson.pmf(j, away_xg)
    prob_matrix = prob_matrix / np.sum(prob_matrix)

    home_win_prob = np.sum(np.tril(prob_matrix, -1)) * 100
    draw_prob = np.sum(np.diag(prob_matrix)) * 100
    away_win_prob = np.sum(np.triu(prob_matrix, 1)) * 100

    # Over / Under 2.5 ဂိုး နှင့် BTTS တွက်ချက်ခြင်း
    under_25_prob = sum(
        prob_matrix[i, j]
        for i in range(max_goals)
        for j in range(max_goals)
        if i + j <= 2
    ) * 100
    over_25_prob = 100.0 - under_25_prob

    btts_yes_prob = sum(
        prob_matrix[i, j]
        for i in range(1, max_goals)
        for j in range(1, max_goals)
    ) * 100
    btts_no_prob = 100.0 - btts_yes_prob

    max_idx = np.unravel_index(np.argmax(prob_matrix), prob_matrix.shape)
    most_likely_score = f"{max_idx[0]} - {max_idx[1]}"
    most_likely_prob = prob_matrix[max_idx] * 100

    st.subheader(f"📊 {selected_league_name} AI ခန့်မှန်းချက်")
    m1, m2, m3 = st.columns(3)
    m1.metric(f"{home_team} နိုင်ခြေ", f"{home_win_prob:.1f}%")
    m2.metric("သရေကျနိုင်ခြေ", f"{draw_prob:.1f}%")
    m3.metric(f"{away_team} နိုင်ခြေ", f"{away_win_prob:.1f}%")

    g1, g2, g3, g4 = st.columns(4)
    g1.metric("Over 2.5 ဂိုး", f"{over_25_prob:.1f}%")
    g2.metric("Under 2.5 ဂိုး", f"{under_25_prob:.1f}%")
    g3.metric("BTTS (Yes)", f"{btts_yes_prob:.1f}%")
    g4.metric("BTTS (No)", f"{btts_no_prob:.1f}%")

    st.info(f"🎯 **အဖြစ်နိုင်ဆုံး ဂိုးရလဒ်:** {home_team} **{most_likely_score}** {away_team} (ဖြစ်နိုင်ခြေ {most_likely_prob:.1f}%)")
    st.write(f"**မျှော်မှန်းဂိုး (Expected Goals):** {home_team} ({home_xg:.2f}) - {away_team} ({away_xg:.2f})")








