import streamlit as st
import pandas as pd
import numpy as np
import requests
from scipy.stats import poisson

st.set_page_config(page_title="Football AI Predictor", page_icon="⚽", layout="centered")
st.title("⚽ AI Football Match Predictor")
st.write("football-data.org v4 API မှ ပွဲစဉ်ရလဒ်များကို တိုက်ရိုက်ဆွဲယူ၍ Poisson Model ဖြင့် ခန့်မှန်းသည့်စနစ်")

LEAGUES = {
    "Premier League (England)": "PL",
    "La Liga (Spain)": "PD",
    "Serie A (Italy)": "SA",
    "Bundesliga (Germany)": "BL1",
    "Ligue 1 (France)": "FL1",
}

c_league, c_season = st.columns([2, 1])
with c_league:
    selected_league_name = st.selectbox("လိဂ် ရွေးချယ်ပါ (League)", list(LEAGUES.keys()), index=0)
    competition_code = LEAGUES[selected_league_name]
with c_season:
    season_year = st.selectbox("ရာသီစတင်နှစ် (Season)", [2026, 2025, 2024], index=0)

@st.cache_data(ttl=3600)
def load_data(competition: str, season: int) -> pd.DataFrame:
    token = st.secrets["FOOTBALL_DATA_API_TOKEN"]
    url = f"https://api.football-data.org/v4/competitions/{competition}/matches"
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

if len(teams) < 2:
    st.warning("ခန့်မှန်းရန် အိမ်ကွင်းနှင့် အဝေးကွင်း ပွဲစဉ်အချက်အလက် မလုံလောက်သေးပါ။")
    st.stop()

col1, col2 = st.columns(2)
with col1:
    home_team = st.selectbox("အိမ်ရှင်အသင်း (Home Team)", teams, index=0, key=f"home_{competition_code}_{season_year}")
with col2:
    away_team = st.selectbox("ဧည့်သည်အသင်း (Away Team)", teams, index=1, key=f"away_{competition_code}_{season_year}")

if home_team == away_team:
    st.warning("မတူညီသော အသင်းနှစ်သင်းကို ရွေးချယ်ပေးပါ။")
elif st.button("AI ဖြင့် ရလဒ်ခန့်မှန်းမည်", type="primary", use_container_width=True):
    home_attack = home_stats.loc[home_team, "home_scored"] / avg_home_goals
    away_defense = away_stats.loc[away_team, "away_conceded"] / avg_home_goals
    home_xg = home_attack * away_defense * avg_home_goals

    away_attack = away_stats.loc[away_team, "away_scored"] / avg_away_goals
    home_defense = home_stats.loc[home_team, "home_conceded"] / avg_away_goals
    away_xg = away_attack * home_defense * avg_away_goals

    max_goals = 6
    prob_matrix = np.zeros((max_goals, max_goals))
    for i in range(max_goals):
        for j in range(max_goals):
            prob_matrix[i, j] = poisson.pmf(i, home_xg) * poisson.pmf(j, away_xg)

    home_win_prob = np.sum(np.tril(prob_matrix, -1)) * 100
    draw_prob = np.sum(np.diag(prob_matrix)) * 100
    away_win_prob = np.sum(np.triu(prob_matrix, 1)) * 100

    max_idx = np.unravel_index(np.argmax(prob_matrix), prob_matrix.shape)
    most_likely_score = f"{max_idx[0]} - {max_idx[1]}"
    most_likely_prob = prob_matrix[max_idx] * 100

    st.subheader(f"📊 {selected_league_name} AI ခန့်မှန်းချက်")
    m1, m2, m3 = st.columns(3)
    m1.metric(f"{home_team} နိုင်ခြေ", f"{home_win_prob:.1f}%")
    m2.metric("သရေကျနိုင်ခြေ", f"{draw_prob:.1f}%")
    m3.metric(f"{away_team} နိုင်ခြေ", f"{away_win_prob:.1f}%")
    st.info(f"🎯 **အဖြစ်နိုင်ဆုံး ဂိုးရလဒ်:** {home_team} **{most_likely_score}** {away_team} (ဖြစ်နိုင်ခြေ {most_likely_prob:.1f}%)")
    st.write(f"**မျှော်မှန်းဂိုး (Expected Goals):** {home_team} ({home_xg:.2f}) - {away_team} ({away_xg:.2f})")
    st.caption(f"တွက်ချက်မှုတွင် အသုံးပြုထားသော ပြီးဆုံးပြီးပွဲစဉ် အရေအတွက် - {len(df)} ပွဲ")
