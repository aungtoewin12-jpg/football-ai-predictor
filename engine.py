import math
import os
import re
import requests
import streamlit as st

LEAGUES = {
    "England — Premier League (PL)": "PL",
    "England — Championship (ELC)": "ELC",
    "Spain — La Liga (PD)": "PD",
    "Germany — Bundesliga (BL1)": "BL1",
    "Italy — Serie A (SA)": "SA",
    "France — Ligue 1 (FL1)": "FL1",
    "Netherlands — Eredivisie (DED)": "DED",
    "Portugal — Primeira Liga (PPL)": "PPL",
    "UEFA — Champions League (CL)": "CL",
    "Brazil — Serie A (BSA)": "BSA",
    "UEFA — European Championship (EC)": "EC",
    "FIFA — World Cup (WC)": "WC",
}

def get_token():
    for k in ("FOOTBALL_DATA_API_TOKEN", "FOOTBALL_DATA_TOKEN", "API_TOKEN"):
        try:
            if k in st.secrets:
                val = str(st.secrets[k]).strip().strip('"').strip("'")
                if len(val) >= 15:
                    return val
        except Exception:
            pass
        val = os.environ.get(k, "").strip().strip('"').strip("'")
        if len(val) >= 15:
            return val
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

def load_auto(token: str, code: str, season: int):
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
    return (int(m.group(1)), (1 if m.group(2) == "+" else -1) * (int(m.group(3)) / 100.0)) if m and int(m.group(3)) <= 100 else None

def format_mm(g: int, adj: float) -> str:
    pct = int(round(abs(adj) * 100))
    if pct == 0:
        return "0=" if g == 0 else f"{g}="
    sign = "+" if adj > 0 else "-"
    return f"{g}{sign}{pct}"

def mm_stats(mat: list, g: int, adj: float, body: bool = True, fh: bool = True) -> dict:
    w = sum(p for h, a, p in mat if (((h - a) if fh else (a - h)) if body else (h + a)) > g)
    ex = sum(p for h, a, p in mat if (((h - a) if fh else (a - h)) if body else (h + a)) == g)
    l = max(0.0, 1.0 - w - ex)
    ev = w + ex * adj - l
    var = w * ((1.0 - ev) ** 2) + ex * ((adj - ev) ** 2) + l * ((-1.0 - ev) ** 2)
    q_kelly = max(0.0, min(0.10, 0.25 * (ev / var))) if var > 1e-6 and ev > 0 else 0.0
    return {"ev": ev, "win_full": w, "win_half": ex if adj > 0 else 0.0, "push": ex if adj == 0 else 0.0, "lose_half": ex if adj < 0 else 0.0, "lose_full": l, "kelly": q_kelly}

def fair_mm_line(mat: list, body: bool = True, fh: bool = True) -> str:
    best_str, best_abs = "0=", 999.0
    candidates = [(0, 0.0)] + [(0, -k / 100.0) for k in range(10, 100, 10)]
    for g in range(1, 6):
        for k in range(90, -100, -10):
            candidates.append((g, k / 100.0))
    for g, adj in candidates:
        ev = abs(mm_stats(mat, g, adj, body, fh)["ev"])
        if ev < best_abs:
            best_abs = ev
            best_str = format_mm(g, adj)
    return best_str

def eval_ah(mat: list, line: float, odds: float, is_home: bool = True) -> dict:
    net = 0.0
    for h, a, p in mat:
        diff = ((h - a) if is_home else (a - h)) + line
        if diff >= 0.5:
            net += p * (odds - 1.0)
        elif abs(diff - 0.25) < 1e-6:
            net += p * 0.5 * (odds - 1.0)
        elif abs(diff + 0.25) < 1e-6:
            net -= p * 0.5
        elif diff <= -0.5:
            net -= p
    return {"ev": net}

def get_h2h_list(token: str, code: str, used_yr: int, prev_yr: int, all_m: list, done: list, ht: str, at: str) -> list:
    hmap = {m["id"] or f"{m['date']}_{m['home']}": m for m in done if {m["home"], m["away"]} == {ht, at}}
    pid = next((m["id"] for m in all_m if {m["home"], m["away"]} == {ht, at} and m["id"]), None)
    if pid:
        try:
            hmap.update({m["id"] or f"{m['date']}_{m['home']}": m for m in clean_list(get_h2h(token, pid)) if m["status"] == "FINISHED" and m["hg"] is not None})
        except Exception:
            pass
    for y in range(used_yr - 1, used_yr - int(prev_yr) - 1, -1):
        try:
            hmap.update({m["id"] or f"{m['date']}_{m['home']}": m for m in clean_list(get_matches(token, code, y)) if m["status"] == "FINISHED" and m["hg"] is not None and {m["home"], m["away"]} == {ht, at}})
        except Exception:
            pass
    return sorted(hmap.values(), key=lambda x: x["date"])

def compute_model(done: list, ht: str, at: str, form_n: int = 5, h2h: list = None, wf: float = 0.30, wh: float = 0.15, home_boost: float = 1.03, rho: float = -0.05) -> dict:
    avg_h = max(sum(m["hg"] for m in done) / len(done), 0.2)
    avg_a = max(sum(m["ag"] for m in done) / len(done), 0.2)

    def st_team(t):
        hg = [m["hg"] for m in done if m["home"] == t]
        hga = [m["ag"] for m in done if m["home"] == t]
        ag = [m["ag"] for m in done if m["away"] == t]
        aga = [m["hg"] for m in done if m["away"] == t]
        rec = [m for m in done if m["home"] == t or m["away"] == t][-form_n:]
        gf = sum(m["hg"] if m["home"] == t else m["ag"] for m in rec) / max(len(rec), 1)
        ga = sum(m["ag"] if m["home"] == t else m["hg"] for m in rec) / max(len(rec), 1)
        return (sum(hg)/len(hg)/avg_h if hg else 1.0), (sum(hga)/len(hga)/avg_a if hga else 1.0), (sum(ag)/len(ag)/avg_a if ag else 1.0), (sum(aga)/len(aga)/avg_h if aga else 1.0), gf, ga, rec

    h_ha, h_hd, _, _, h_gf, h_ga, h_rec = st_team(ht)
    _, _, a_aa, a_ad, a_gf, a_ga, a_rec = st_team(at)
    bh, ba = h_ha * a_ad * avg_h * home_boost, a_aa * h_hd * avg_a
    fh, fa = (h_gf + a_ga) / 2.0, (a_gf + h_ga) / 2.0

    if h2h:
        wb = max(0.0, 1.0 - wf - wh)
        hh = sum(m["hg"] if m["home"] == ht else m["ag"] for m in h2h) / len(h2h)
        ha = sum(m["ag"] if m["home"] == ht else m["hg"] for m in h2h) / len(h2h)
        lh = max(0.2, wb * bh + wf * fh + wh * hh)
        la = max(0.2, wb * ba + wf * fa + wh * ha)
    else:
        wb = max(0.0, 1.0 - wf)
        lh = max(0.2, wb * bh + wf * fh)
        la = max(0.2, wb * ba + wf * fa)

    mat, hw, dr, aw, o25, btts, bsc, bp = [], 0.0, 0.0, 0.0, 0.0, 0.0, (0, 0), -1.0
    for h in range(9):
        ph = math.exp(-lh) * (lh ** h) / math.factorial(h)
        for a in range(9):
            p = ph * math.exp(-la) * (la ** a) / math.factorial(a)
            if (h, a) == (0, 0):
                p *= max(0.1, 1.0 - lh * la * rho)
            elif (h, a) == (1, 0):
                p *= max(0.1, 1.0 + la * rho)
            elif (h, a) == (0, 1):
                p *= max(0.1, 1.0 + lh * rho)
            elif (h, a) == (1, 1):
                p *= max(0.1, 1.0 - rho)
            mat.append((h, a, p))
            if p > bp:
                bsc, bp = (h, a), p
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

    tp = hw + dr + aw
    return {
        "hw": hw / tp, "dr": dr / tp, "aw": aw / tp,
        "o25": o25 / tp, "btts": btts / tp, "bsc": bsc, "bp": bp / tp,
        "lh": lh, "la": la, "mat": [(h, a, p / tp) for h, a, p in mat],
        "h_gf": h_gf, "h_ga": h_ga, "a_gf": a_gf, "a_ga": a_ga,
        "h_rec": h_rec, "a_rec": a_rec,
    }

def diagnose_miss(rd: dict, pred_code: str, pred_p: float, hg: int, ag: int) -> str:
    act_code = "1" if hg > ag else ("X" if hg == ag else "2")
    if pred_code == act_code:
        return "မှန်ကန်သည် (Correct)"
    exp_tot = rd["lh"] + rd["la"]
    act_tot = hg + ag
    if pred_p >= 0.60:
        return "Upset / Overconfidence (60%+ နိုင်ခြေပေးသော်လည်း ရှုံး/သရေကျ)"
    if act_code == "X" and abs(rd["hw"] - rd["aw"]) < 0.18:
        return "Draw Trap (ခြေစွမ်းနီးစပ်ပြီး သရေကျသွားခြင်း)"
    if act_tot == 0 and exp_tot >= 2.4:
        return "Finishing Variance (xG မြင့်သော်လည်း ဂိုးမသွင်းနိုင်ခြင်း)"
    if abs(act_tot - exp_tot) >= 2.5:
        return "High Score Swing (မျှော်မှန်းဂိုးထက် ဂိုးအရေအတွက် အလွန်ကွာဟခြင်း)"
    if pred_code == "2" and act_code == "1":
        return "Home Resilience (အိမ်ကွင်းအားသာချက်ကို လျှော့တွက်မိခြင်း)"
    return "Form / Tactical Shift (လတ်တလော ခြေစွမ်းနှင့် ကွဲလွဲခြင်း)"
