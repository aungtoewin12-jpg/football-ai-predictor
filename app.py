import math
import os
import re
import xml.etree.ElementTree as ET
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
    host = ".".join(["api", "football-data", "org"])
    path = f"/v4/competitions/{code.upper()}/matches"
    url = scheme + host + path
    headers = {"X-Auth-Token": token}
    params = {"season": int(season_year), "status": "FINISHED"}
    response = requests.get(url, headers=headers, params=params, timeout=15)
    response.raise_for_status()
    return response.json().get("matches", [])


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_team_news(home_team: str, away_team: str) -> list:
    scheme = "https://"
    host = ".".join(["feeds", "bbci", "co", "uk"])
    path = "/sport/football/rss.xml"
    rss_url = scheme + host + path
    try:
        resp = requests.get(rss_url, timeout=8)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        items = root.findall(".//item")
        ignore = {"fc", "cf", "ac", "sc", "united", "city"}
        h_words = [w.lower() for w in home_team.split() if len(w) > 3 and w.lower() not in ignore]
        a_words = [w.lower() for w in away_team.split() if len(w) > 3 and w.lower() not in ignore]
        if not h_words:
            h_words = [home_team.lower()]
        if not a_words:
            a_words = [away_team.lower()]

        matched = []
        for item in items:
            title = item.findtext("title", "")
            desc = item.findtext("description", "")
            pub = item.findtext("pubDate", "")[:16]
            text_blob = f"{title} {desc}".lower()
            if any(w in text_blob for w in h_words + a_words):
                matched.append({"Date": pub, "Headline": title, "Summary": desc[:140] + "..."})
            if len(matched) >= 6:
                break
        return matched
    except Exception:
        return []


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
        home_name, away_name, hg, ag = m["home"], m["away"], m["hg"], m["ag"]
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

    gf_total, ga_total, points = 0, 0, 0
    badges, rows = [], []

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
        rows.append({"Date": m["date"], "Venue": venue, "Opponent": opp, "Score": f"{gf} - {ga}", "Result": res})

    count = len(recent)
    return {
        "games": rows,
        "summary": " ".join(badges),
        "gf_avg": gf_total / count,
        "ga_avg": ga_total / count,
        "points": points,
    }


def analyze_h2h(cleaned_matches: list, home_team: str, away_team: str):
    h2h_games = [m for m in cleaned_matches if {m["home"], m["away"]} == {home_team, away_team}]
    if not h2h_games:
        return [], 0.0, 0.0

    h_goals, a_goals = 0, 0
    rows = []
    for m in reversed(h2h_games):
        if m["home"] == home_team:
            h_goals += m["hg"]
            a_goals += m["ag"]
        else:
            h_goals += m["ag"]
            a_goals += m["hg"]
        rows.append({"Date": m["date"], "Home": m["home"], "Score": f"{m['hg']} - {m['ag']}", "Away": m["away"]})

    n = len(h2h_games)
    return rows, h_goals / n, a_goals / n


def predict_match(lam_home: float, lam_away: float, max_goals: int = 8):
    home_win, draw, away_win, over_25, btts = 0.0, 0.0, 0.0, 0.0, 0.0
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
    fav_full_win, exact_push, fav_full_loss = 0.0, 0.0, 0.0
    for h, a, p in matrix:
        margin = (h - a) if fav_is_home else (a - h)
        if margin > goals:
            fav_full_win += p
        elif margin == goals:
            exact_push += p
        else:
            fav_full_loss += p

    fav_ev = fav_full_win * 1.0 + exact_push * adj - fav_full_loss * 1.0
    return {
        "fav_full_win": fav_full_win,
        "exact": exact_push,
        "dog_full_win": fav_full_loss,
        "fav_ev": fav_ev,
        "dog_ev": -fav_ev,
    }


def eval_myanmar_total(matrix: list, goals: int, adj: float):
    over_full_win, exact_push, under_full_win = 0.0, 0.0, 0.0
    for h, a, p in matrix:
        tot = h + a
        if tot > goals:
            over_full_win += p
        elif tot == goals:
            exact_push += p
        else:
            under_full_win += p

    over_ev = over_full_win * 1.0 + exact_push * adj - under_full_win * 1.0
    return {
        "over_full_win": over_full_win,
        "exact": exact_push,
        "under_full_win": under_full_win,
        "over_ev": over_ev,
        "under_ev": -over_ev,
    }


with st.sidebar:
    st.header("ချိန်ညှိချက်များ (Settings)")
    saved_token = get_saved_token()









