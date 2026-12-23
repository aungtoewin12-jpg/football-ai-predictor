import math
import os
import re
import requests
import streamlit as st

def get_token():
    for k in ("API_FOOTBALL_KEY", "API_SPORTS_KEY", "FOOTBALL_API_KEY", "FOOTBALL_DATA_API_TOKEN"):
        try:
            if k in st.secrets:
                val = str(st.secrets[k]).strip().strip('"').strip("'")
                if len(val) >= 20:
                    return val
        except Exception:
            pass
        val = os.environ.get(k, "").strip().strip('"').strip("'")
        if len(val) >= 20:
            return val
    return ""


def _api_get(token: str, path: str, params: dict) -> list:
    host = ".".join(["v3", "football", "api-sports", "io"])
    r = requests.get(f"https://{host}/{path}", headers={"x-apisports-key": token}, params=params, timeout=15)
    r.raise_for_status()
    data = r.json()
    errs = data.get("errors")
    if errs:
        msg = ", ".join(f"{k}: {v}" for k, v in errs.items()) if isinstance(errs, dict) else str(errs)
        raise RuntimeError(msg)
    return data.get("response", [])

@st.cache_data(ttl=86400, show_spinner=False)
def get_leagues(token: str) -> list:
    raw = _api_get(token, "leagues", {})
    out = []
    for item in raw:
        lg = item.get("league", {})
        ct = item.get("country", {})
        seasons = [s.get("year") for s in item.get("seasons", []) if s.get("year")]
        if lg.get("id") and lg.get("name"):
            out.append({
                "id": int(lg["id"]),
                "name": lg["name"],
                "type": lg.get("type", ""),
                "country": ct.get("name") or "World",
                "seasons": sorted(seasons, reverse=True) if seasons else list((2026, 2025)),
            })
    out.sort(key=lambda x: (x["country"], x["name"]))
    return out

def clean_fixtures(raw: list) -> list:
    res = []
    done_st = {"FT", "AET", "PEN"}
    live_st = {"NS", "TBD", "1H", "HT", "2H", "ET", "P", "LIVE"}
    for item in raw:
        fx = item.get("fixture", {})
        lg = item.get("league", {})
        tm = item.get("teams", {})
        gl = item.get("goals", {})
        st_short = fx.get("status", {}).get("short", "")
        ht = tm.get("home", {}).get("name")
        at = tm.get("away", {}).get("name")
        if ht and at:
            hg, ag = gl.get("home"), gl.get("away")
            res.append({
                "id": fx.get("id"),
                "utc": str(fx.get("date", "")),
                "date": str(fx.get("date", ""))[:10],
                "status": st_short,
                "done": st_short in done_st and hg is not None and ag is not None,
                "upcoming": st_short in live_st,
                "round": lg.get("round", "-"),
                "league_id": lg.get("id"),
                "league": lg.get("name", ""),
                "country": lg.get("country", ""),
                "season": lg.get("season"),
                "home_id": tm.get("home", {}).get("id"),
                "away_id": tm.get("away", {}).get("id"),
                "home": ht,
                "away": at,
                "hg": int(hg) if hg is not None else None,
                "ag": int(ag) if ag is not None else None,
            })
    res.sort(key=lambda x: x["utc"])
    return res

@st.cache_data(ttl=3600, show_spinner=False)
def get_league_fixtures(token: str, league_id: int, season: int) -> list:
    return clean_fixtures(_api_get(token, "fixtures", {"league": league_id, "season": season}))

@st.cache_data(ttl=3600, show_spinner=False)
def get_date_fixtures(token: str, date_str: str) -> list:
    return clean_fixtures(_api_get(token, "fixtures", {"date": date_str}))

@st.cache_data(ttl=86400, show_spinner=False)
def get_h2h_fixtures(token: str, h_id: int, a_id: int) -> list:
    return [m for m in clean_fixtures(_api_get(token, "fixtures/headtohead", {"h2h": f"{h_id}-{a_id}", "last": 20})) if m["done"]]

@st.cache_data(ttl=1800, show_spinner=False)
def get_fixture_odds(token: str, fixture_id: int) -> dict:
    raw = _api_get(token, "odds", {"fixture": fixture_id})
    if not raw:
        return {}
    bks = raw[0].get("bookmakers", [])
    if not bks:
        return {}
    out = {"bookmaker": bks[0].get("name", "Market")}
    for bet in bks[0].get("bets", []):
        if bet.get("id") == 1 or "Match Winner" in str(bet.get("name", "")):
            vals = {v.get("value"): float(v.get("odd")) for v in bet.get("values", []) if v.get("odd")}
            if {"Home", "Draw", "Away"} <= vals.keys():
                out["1x2"] = (vals["Home"], vals["Draw"], vals["Away"])
                break
    return out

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
