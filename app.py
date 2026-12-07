import streamlit as st
import pandas as pd
import numpy as np
import requests
import io
from scipy.stats import poisson

# ဝက်ဘ်ဆိုက် စာမျက်နှာ ပြင်ဆင်ခြင်း
st.set_page_config(page_title="Football AI Predictor", page_icon="⚽", layout="centered")
st.title("⚽ AI Football Match Predictor")
st.write("သမိုင်းဝင် ဘောလုံးပွဲအချက်အလက်များကို Poisson AI Model ဖြင့် တွက်ချက်ခန့်မှန်းပေးသည့် စနစ်")

# ၁။ Browser ပုံစံ User-Agent ထည့်သွင်းပြီး အချက်အလက် ရယူခြင်း
@st.cache_data
def df = pd.read_csv("E0.csv")
    url = "https://football-data.co.uk"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    response = requests.get(url, headers=headers, timeout=15)
    response.raise_for_status()
    df = pd.read_csv(io.StringIO(response.text))
    df = df[['HomeTeam', 'AwayTeam', 'FTHG', 'FTAG']].dropna()
    return df

try:
    df = df = pd.read_csv("E0.csv")
except Exception as e:
    st.error(f"အမှားအယွင်း အသေးစိတ်: {e}")
    st.stop()

import streamlit as st
import pandas as pd
import numpy as np
from scipy.stats import poisson

# ဝက်ဘ်ဆိုက် စာမျက်နှာ ပြင်ဆင်ခြင်း
st.set_page_config(page_title="Football AI Predictor", page_icon="⚽", layout="centered")
st.title("⚽ AI Football Match Predictor")
st.write("သမိုင်းဝင် ဘောလုံးပွဲအချက်အလက်များကို Poisson AI Model ဖြင့် တွက်ချက်ခန့်မှန်းပေးသည့် စနစ်")

# ၁။ Football-Data.co.uk မှ နောက်ဆုံးရ ပရီးမီးယားလိဂ် အချက်အလက်များကို တိုက်ရိုက်ရယူခြင်း
@st.cache_data
def load_data():
    url = "https://football-data.co.uk"
    df = pd.read_csv(url)
    df = df[['HomeTeam', 'AwayTeam', 'FTHG', 'FTAG']].dropna()
    return df

try:
    df = load_data()
except Exception as e:
    st.error("အချက်အလက် ရယူရာတွင် အမှားအယွင်းရှိနေပါသည်။ အင်တာနက်လိုင်းကို စစ်ဆေးပါ။")
    st.stop()

# ၂။ AI Engine တွက်ချက်မှု (Team Strength Calculation)
avg_home_goals = df['FTHG'].mean()
avg_away_goals = df['FTAG'].mean()

home_stats = df.groupby('HomeTeam').agg(
    home_scored=('FTHG', 'mean'),
    home_conceded=('FTAG', 'mean')
)
away_stats = df.groupby('AwayTeam').agg(
    away_scored=('FTAG', 'mean'),
    away_conceded=('FTHG', 'mean')
)

teams = sorted(df['HomeTeam'].unique())

# ၃။ User Interface (အသင်းရွေးချယ်ရန်)
col1, col2 = st.columns(2)
with col1:
    home_team = st.selectbox("အိမ်ရှင်အသင်း (Home Team)", teams, index=0)
with col2:
    away_team = st.selectbox("ဧည့်သည်အသင်း (Away Team)", teams, index=1)

if home_team == away_team:
    st.warning("မတူညီသော အသင်းနှစ်သင်းကို ရွေးချယ်ပေးပါ။")
else:
    if st.button("AI ဖြင့် ရလဒ်ခန့်မှန်းမည်", type="primary", use_container_width=True):
        # မျှော်မှန်းဂိုး (Expected Goals - xG) တွက်ချက်ခြင်း
        home_attack = home_stats.loc[home_team, 'home_scored'] / avg_home_goals
        away_defense = away_stats.loc[away_team, 'away_conceded'] / avg_home_goals
        home_xg = home_attack * away_defense * avg_home_goals

        away_attack = away_stats.loc[away_team, 'away_scored'] / avg_away_goals
        home_defense = home_stats.loc[home_team, 'home_conceded'] / avg_away_goals
        away_xg = away_attack * home_defense * avg_away_goals

        # ဂိုးရလဒ် ဖြစ်နိုင်ခြေ ဇယား (0 ဂိုး မှ 5 ဂိုးအထိ)
        max_goals = 6
        prob_matrix = np.zeros((max_goals, max_goals))
        for i in range(max_goals):
            for j in range(max_goals):
                prob_matrix[i, j] = poisson.pmf(i, home_xg) * poisson.pmf(j, away_xg)

        home_win_prob = np.sum(np.tril(prob_matrix, -1)) * 100
        draw_prob = np.sum(np.diag(prob_matrix)) * 100
        away_win_prob = np.sum(np.triu(prob_matrix, 1)) * 100

        # အဖြစ်နိုင်ဆုံး ဂိုးရလဒ်ရှာဖွေခြင်း
        max_idx = np.unravel_index(np.argmax(prob_matrix), prob_matrix.shape)
        most_likely_score = f"{max_idx[0]} - {max_idx[1]}"
        most_likely_prob = prob_matrix[max_idx] * 100

        # ရလဒ်များ ဖော်ပြခြင်း
        st.subheader("📊 AI ခန့်မှန်းချက် ရလဒ်များ")
        
        m1, m2, m3 = st.columns(3)
        m1.metric(f"{home_team} နိုင်ခြေ", f"{home_win_prob:.1f}%")
        m2.metric("သရေကျနိုင်ခြေ", f"{draw_prob:.1f}%")
        m3.metric(f"{away_team} နိုင်ခြေ", f"{away_win_prob:.1f}%")

        st.info(f"🎯 **အဖြစ်နိုင်ဆုံး ဂိုးရလဒ်:** {home_team} **{most_likely_score}** {away_team} (ဖြစ်နိုင်ခြေ {most_likely_prob:.1f}%)")
        
        st.write(f"**မျှော်မှန်းဂိုး (Expected Goals):** {home_team} ({home_xg:.2f}) - {away_team} ({away_xg:.2f})")
