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

def ev_mm(mat: list, g: int, adj: float, body: bool = True, fh: bool = True) -> float:
    w = sum(p for h, a, p in mat if (((h - a) if fh else (a - h)) if body else (h + a)) > g)
    ex = sum(p for h, a, p in mat if (((h - a) if fh else (a - h)) if body else (h + a)) == g)
    return w + ex * adj - (1.0 - w - ex)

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

def compute_model(done: list, ht: str, at: str, form_n: int = 5, h2h: list = None, wf: float = 0.30, wh: float = 0.15) -> dict:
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
    bh, ba = h_ha * a_ad * avg_h, a_aa * h_hd * avg_a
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
