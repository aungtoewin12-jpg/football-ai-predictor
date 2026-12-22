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
    r = requests.get(
        f"https://{host}/v4/competitions/{code}/matches",
        headers={"X-Auth-Token": token},
        params={"season": season},
        timeout=15,
    )
    r.raise_for_status()
    return r.json().get("matches", [])


@st.cache_data(ttl=86400, show_spinner=False)
def get_h2h(token: str, match_id: int) -> list:
    host = ".".join(["api", "football-data", "org"])
    r = requests.get(
        f"https://{host}/v4/matches/{match_id}/head2head",
        headers={"X-Auth-Token": token},
        params={"limit": 30},
        timeout=15,
    )
    r.raise_for_status()
    return r.json().get("matches", [])


def clean_list(raw: list) -> list:
    res = []
    for m in raw:
        ft = m.get("score", {}).get("fullTime", {})
        ht, at = m.get("homeTeam", {}).get("name"), m.get("awayTeam", {}).get("name")
        if ht and at:
            res.append(
                {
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
                }
            )
    res.sort(key=lambda x: x["utc"])
    return res


def parse_mm(text: str):
    s = text.strip().replace(" ", "")
    if s in ("=", "0", "0="):
        return 0, 0.0
    m = re.fullmatch(r"(\d+)([+-])(\d{1,3})", s)
    if m and int(m.group(3)) <= 100:
        return int(m.group(1)), (1 if m.group(2) == "+" else -1) * (int(m.group(3)) / 100.0)
    return None


def compute_model(done: list, home_team: str, away_team: str, form_n: int = 5, h2h: list = None, h_adj: float = 0.0, a_adj: float = 0.0):
    avg_h = max(sum(m["hg"] for m in done) / len(done), 0.2)
    avg_a = max(sum(m["ag"] for m in done) / len(done), 0.2)

    def stats(t):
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

    h_ha, h_hd, _, _, h_gf, h_ga, h_rec = stats(home_team)
    _, _, a_aa, a_ad, a_gf, a_ga, a_rec = stats(away_team)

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
    return {
        "hw": hw / tot_p,
        "dr": dr / tot_p,
        "aw": aw / tot_p,
        "o25": o25 / tot_p,
        "btts": btts / tot_p,
        "best_sc": best_sc,
        "best_p": best_p / tot_p,
        "lam_h": lam_h,
        "lam_a": lam_a,
        "matrix": matrix,
        "h_gf": h_gf,
        "h_ga": h_ga,
        "a_gf": a_gf,
        "a_ga": a_ga,
        "h_rec": h_rec,
        "a_rec": a_rec,
    }


def eval_mm_body(matrix: list, fav_is_home: bool, goals: int, adj: float):
    fw = sum(p for h, a, p in matrix if ((h - a) if fav_is_home else (a - h)) > goals)
    ex = sum(p for h, a, p in matrix if ((h - a) if fav_is_home else (a - h)) == goals)
    dw = 1.0 - fw - ex
    return fw + ex * adj - dw, fw, ex, dw


def eval_mm_total(matrix: list, goals: int, adj: float):
    ow = sum(p for h, a, p in matrix if (h + a) > goals)
    ex = sum(p for h, a, p in matrix if (h + a) == goals)
    uw = 1.0 - ow - ex
    return ow + ex * adj - uw, ow, ex, uw


with st.sidebar:
    st.header("Dashboard Settings")
    token = st.text_input("API Token", value=get_token(), type="password").strip()
    season = st.number_input("Season", 2020, 2030, 2026, 1)
    form_n = st.slider("Current Form Games", 3, 10, 5)
    prev_yr = st.slider("H2H Past Seasons", 0, 3, 2)

if not token:
    st.info("ဘယ်ဘက် Sidebar (>> ခလုတ်) ကိုဖွင့်ပြီး API Token ထည့်ပါ သို့မဟုတ် Secrets ထဲတွင် ထည့်ထားပါ။")
    st.stop()

tab_daily, tab_single = st.tabs(["Daily Top Picks (League 6 ခု စုစည်းမှု)", "Single Match & Odds Movement (ကြေးပြောင်း Analysis)"])

with tab_daily:
    st.subheader("League 6 ခုလုံး တစ်နေ့စာ နိုင်ခြေအမြင့်ဆုံး ပွဲစဉ်များ (Daily Summary)")
    d_col1, d_col2 = st.columns([1, 1])
    target_date = d_col1.date_input("ရက်စွဲ ရွေးချယ်ပါ (Date)", value=datetime.date.today())
    min_prob = d_col2.slider("အနည်းဆုံး နိုင်ခြေ % စစ်ထုတ်ရန်", 40, 80, 50, 5)

    if st.button("League 6 ခုလုံး စကင်ဖတ်ပြီး အကောင်းဆုံးပွဲများ တွက်ချက်မည်", type="primary"):
        daily_picks = []
        prog = st.progress(0)
        league_items = list(LEAGUES.items())
        for idx, (l_name, l_code) in enumerate(league_items):
            try:
                raw_l = get_matches(token, l_code, int(season))
                all_l = clean_list(raw_l)
                done_l = [m for m in all_l if m["status"] == "FINISHED" and m["hg"] is not None]
                day_m = [m for m in all_l if m["date"] == str(target_date)]
                if done_l and day_m:
                    for m in day_m:
                        res = compute_model(done_l, m["home"], m["away"], form_n=form_n)
                        probs = [(f"{m['home']} (Home)", res["hw"]), ("Draw", res["dr"]), (f"{m['away']} (Away)", res["aw"])]
                        top_pick, top_p = max(probs, key=lambda x: x[1])
                        if top_p * 100 >= min_prob:
                            daily_picks.append(
                                {
                                    "League": l_code,
                                    "Time (UTC)": m["utc"][11:16],
                                    "Status": m["status"],
                                    "Match": f"{m['home']} vs {m['away']}",
                                    "Top Pick": top_pick,
                                    "Win Prob %": round(top_p * 100, 1),
                                    "xG": f"{res['lam_h']:.2f} - {res['lam_a']:.2f}",
                                    "Over 2.5 %": f"{res['o25'] * 100:.1f}%",
                                    "BTTS %": f"{res['btts'] * 100:.1f}%",
                                    "Best Score": f"{res['best_sc'][0]}-{res['best_sc'][1]}",
                                }
                            )
            except Exception as exc:
                st.caption(f"{l_code}: {exc}")
            prog.progress((idx + 1) / len(league_items))
            time.sleep(0.2)

        if daily_picks:
            daily_picks.sort(key=lambda x: x["Win Prob %"], reverse=True)
            st.success(f"{target_date} အတွက် နိုင်ခြေ {min_prob}% အထက် ပွဲစဉ် {len(daily_picks)} ပွဲ တွေ့ရှိပါသည်။")
            st.table(daily_picks)
        else:
            st.warning(f"{target_date} ရက်စွဲတွင် ကိုက်ညီသော ပွဲစဉ် မတွေ့သေးပါ။ ရက်စွဲ သို့မဟုတ် % Slider ကို ပြောင်းကြည့်ပါ။")

with tab_single:
    league_name = st.selectbox("Select League", list(LEAGUES.keys()))
    code = LEAGUES[league_name]

    try:
        with st.spinner("Fetching league data..."):
            all_m = clean_list(get_matches(token, code, int(season)))
    except Exception as e:
        st.error(f"API Error: {e}")
        st.stop()

