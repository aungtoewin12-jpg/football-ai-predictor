import datetime
import math
import os
import re
import time
import requests
import streamlit as st

st.set_page_config(page_title="Football Pro Analysis Dashboard", layout="wide")
st.title("Football Pro Analysis & Odds Movement Dashboard")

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


def load_season_auto(token: str, code: str, season: int):
    all_m = clean_list(get_matches(token, code, season))
    done = [m for m in all_m if m["status"] == "FINISHED" and m["hg"] is not None]
    if not done and season > 2020:
        alt_m = clean_list(get_matches(token, code, season - 1))
        alt_done = [m for m in alt_m if m["status"] == "FINISHED" and m["hg"] is not None]
        if alt_done:
            return alt_m, alt_done, season - 1
    return all_m, done, season


def parse_mm(text: str):
    s = text.strip().replace(" ", "")
    if s in ("=", "0", "0="):
        return (0, 0.0)
    m = re.fullmatch(r"(\d+)([+-])(\d{1,3})", s)
    if m and int(m.group(3)) <= 100:
        return (int(m.group(1)), (1 if m.group(2) == "+" else -1) * (int(m.group(3)) / 100.0))
    return None


def team_stats(done: list, t: str, form_n: int, avg_h: float, avg_a: float):
    hg = [m["hg"] for m in done if m["home"] == t]
    hga = [m["ag"] for m in done if m["home"] == t]
    ag = [m["ag"] for m in done if m["away"] == t]
    aga = [m["hg"] for m in done if m["away"] == t]
    rec = [m for m in done if m["home"] == t or m["away"] == t][-form_n:]
    gf = sum(m["hg"] if m["home"] == t else m["ag"] for m in rec) / max(len(rec), 1)
    ga = sum(m["ag"] if m["home"] == t else m["hg"] for m in rec) / max(len(rec), 1)
    ha = sum(hg) / len(hg) / avg_h if hg else 1.0
    hd = sum(hga) / len(hga) / avg_a if hga else 1.0
    aa = sum(ag) / len(ag) / avg_a if ag else 1.0
    ad = sum(aga) / len(aga) / avg_h if aga else 1.0
    return ha, hd, aa, ad, gf, ga, rec


def compute_model(done: list, home_team: str, away_team: str, form_n: int = 5, h2h: list = None, h_adj: float = 0.0, a_adj: float = 0.0):
    avg_h = max(sum(m["hg"] for m in done) / len(done), 0.2)
    avg_a = max(sum(m["ag"] for m in done) / len(done), 0.2)
    h_ha, h_hd, _, _, h_gf, h_ga, h_rec = team_stats(done, home_team, form_n, avg_h, avg_a)
    _, _, a_aa, a_ad, a_gf, a_ga, a_rec = team_stats(done, away_team, form_n, avg_h, avg_a)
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
    return {"hw": hw / tot_p, "dr": dr / tot_p, "aw": aw / tot_p, "o25": o25 / tot_p, "btts": btts / tot_p, "best_sc": best_sc, "best_p": best_p / tot_p, "lam_h": lam_h, "lam_a": lam_a, "matrix": matrix, "h_gf": h_gf, "h_ga": h_ga, "a_gf": a_gf, "a_ga": a_ga, "h_rec": h_rec, "a_rec": a_rec}


def eval_mm_body(matrix: list, fav_is_home: bool, goals: int, adj: float) -> float:
    fw = sum(p for h, a, p in matrix if ((h - a) if fav_is_home else (a - h)) > goals)
    ex = sum(p for h, a, p in matrix if ((h - a) if fav_is_home else (a - h)) == goals)
    return fw + ex * adj - (1.0 - fw - ex)


def eval_mm_total(matrix: list, goals: int, adj: float) -> float:
    ow = sum(p for h, a, p in matrix if (h + a) > goals)
    ex = sum(p for h, a, p in matrix if (h + a) == goals)
    return ow + ex * adj - (1.0 - ow - ex)


def show_odds_tables(res: dict, home_team: str, away_team: str):
    st.subheader("3. ကြေးအတက်အကျ ခွဲခြမ်းစိတ်ဖြာမှု (Odds Movement Analysis Table)")
    fav_team = st.radio("Favorite (အပေါ်သင်း)", [home_team, away_team], horizontal=True)
    dog_team = away_team if fav_team == home_team else home_team
    fh = fav_team == home_team

    mc1, mc2, mc3, mc4 = st.columns(4)
    open_body = mc1.text_input("ဘော်ဒီ ဖွင့်ကြေး (Opening)", "1-50")
    curr_body = mc2.text_input("ဘော်ဒီ လက်ရှိကြေး (Current)", "1+20")
    open_tot = mc3.text_input("ဂိုးပေါင်း ဖွင့်ကြေး (Opening)", "2+50")
    curr_tot = mc4.text_input("ဂိုးပေါင်း လက်ရှိကြေး (Current)", "3-40")

    move_rows = []
    ob_p, cb_p = parse_mm(open_body), parse_mm(curr_body)
    if ob_p and cb_p:
        oev_b = eval_mm_body(res["matrix"], fh, ob_p[0], ob_p[1])
        cev_b = eval_mm_body(res["matrix"], fh, cb_p[0], cb_p[1])
        diff_b = (cb_p[0] + cb_p[1]) - (ob_p[0] + ob_p[1])
        trend_b = f"ကြေးမာလာ (Money on {fav_team})" if diff_b > 0 else (f"ကြေးပျော့သွား (Money on {dog_team})" if diff_b < 0 else "ကြေးငြိမ်")
        move_rows.append({"Market": f"ဘော်ဒီ ({fav_team})", "Opening -> Current": f"{open_body.strip()} -> {curr_body.strip()}", "ကြေးလားရာ": trend_b, "အပေါ် EV ပြောင်းလဲမှု": f"{oev_b * 100:+.1f}% -> {cev_b * 100:+.1f}%", "အောက် EV ပြောင်းလဲမှု": f"{-oev_b * 100:+.1f}% -> {-cev_b * 100:+.1f}%", "Model Pick": f"{fav_team} (အပေါ်)" if cev_b >= 0 else f"{dog_team} (အောက်)"})

    ot_p, ct_p = parse_mm(open_tot), parse_mm(curr_tot)
    if ot_p and ct_p:
        oev_t = eval_mm_total(res["matrix"], ot_p[0], ot_p[1])
        cev_t = eval_mm_total(res["matrix"], ct_p[0], ct_p[1])
        diff_t = (ct_p[0] + ct_p[1]) - (ot_p[0] + ot_p[1])
        trend_t = "ဂိုးပေါ်ကြေးတက် (Over)" if diff_t > 0 else ("ဂိုးပေါ်ကြေးကျ (Under)" if diff_t < 0 else "ကြေးငြိမ်")
        move_rows.append({"Market": "ဂိုးပေါင်း (Total)", "Opening -> Current": f"{open_tot.strip()} -> {curr_tot.strip()}", "ကြေးလားရာ": trend_t, "အပေါ် EV ပြောင်းလဲမှု": f"{oev_t * 100:+.1f}% -> {cev_t * 100:+.1f}%", "အောက် EV ပြောင်းလဲမှု": f"{-oev_t * 100:+.1f}% -> {-cev_t * 100:+.1f}%", "Model Pick": "ဂိုးပေါ် (Over)" if cev_t >= 0 else "ဂိုးအောက် (Under)"})

    st.table(move_rows if move_rows else [{"Warning": "မြန်မာကြေး ပုံစံမှားနေပါသည်။ (=, 1-50, 1+20, 2+50 ပုံစံ ရိုက်ပါ)"}])

    st.markdown("**နိုင်ငံတကာ 1X2 Odds Movement Table**")
    oc1, oc2, oc3 = st.columns(3)
    oh = oc1.number_input("Home Open Odds", 1.01, 50.0, 2.15, 0.05)
    ch = oc1.number_input("Home Current Odds", 1.01, 50.0, 1.95, 0.05)
    od = oc2.number_input("Draw Open Odds", 1.01, 50.0, 3.40, 0.05)
    cd = oc2.number_input("Draw Current Odds", 1.01, 50.0, 3.55, 0.05)
    oa = oc3.number_input("Away Open Odds", 1.01, 50.0, 3.50, 0.05)
    ca = oc3.number_input("Away Current Odds", 1.01, 50.0, 3.90, 0.05)

    imp_o = [1.0 / oh, 1.0 / od, 1.0 / oa]
    fo_h, fo_d, fo_a = [x / sum(imp_o) for x in imp_o]
    imp_c = [1.0 / ch, 1.0 / cd, 1.0 / ca]
    fc_h, fc_d, fc_a = [x / sum(imp_c) for x in imp_c]

    st.table([
        {"Outcome": f"{home_team} (1)", "Odds Move": f"{oh:.2f} -> {ch:.2f} ({ch - oh:+.2f})", "Market Implied %": f"{fo_h * 100:.1f}% -> {fc_h * 100:.1f}%", "Model %": f"{res['hw'] * 100:.1f}%", "Model Edge": f"{(res['hw'] - fc_h) * 100:+.1f}%"},
