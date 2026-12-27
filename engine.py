import difflib, math, os, re, requests, streamlit as st
from datetime import datetime

LEAGUES = {"England — Premier League (PL)": "PL", "England — Championship (ELC)": "ELC", "Spain — La Liga (PD)": "PD", "Germany — Bundesliga (BL1)": "BL1", "Italy — Serie A (SA)": "SA", "France — Ligue 1 (FL1)": "FL1", "Netherlands — Eredivisie (DED)": "DED", "Portugal — Primeira Liga (PPL)": "PPL", "UEFA — Champions League (CL)": "CL", "Brazil — Serie A (BSA)": "BSA", "UEFA — European Championship (EC)": "EC", "FIFA — World Cup (WC)": "WC"}
ODDS_SPORTS = {"PL": "soccer_epl", "ELC": "soccer_efl_champ", "PD": "soccer_spain_la_liga", "BL1": "soccer_germany_bundesliga", "SA": "soccer_italy_serie_a", "FL1": "soccer_france_ligue_one", "DED": "soccer_netherlands_eredivisie", "PPL": "soccer_portugal_primeira_liga", "CL": "soccer_uefa_champs_league", "BSA": "soccer_brazil_campeonato", "EC": "soccer_uefa_european_championship", "WC": "soccer_fifa_world_cup"}
ASIAN_PRIORITY = ("pinnacle", "sbobet", "188bet", "dafabet", "1xbet", "betfair_ex_eu", "marathonbet", "unibet_eu", "williamhill")

def _read_secret(keys):
    for k in keys:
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

def get_token():
    return _read_secret(("FOOTBALL_DATA_API_TOKEN", "FOOTBALL_DATA_TOKEN", "API_TOKEN"))

def get_odds_token():
    return _read_secret(("ODDS_API_KEY", "THE_ODDS_API_KEY", "ODDS_TOKEN"))

@st.cache_data(ttl=3600, show_spinner=False)
def get_matches(token, code, season):
    host = ".".join(["api", "football-data", "org"])
    r = requests.get(f"https://{host}/v4/competitions/{code}/matches", headers={"X-Auth-Token": token}, params={"season": season}, timeout=15)
    r.raise_for_status()
    return r.json().get("matches", [])

@st.cache_data(ttl=86400, show_spinner=False)
def get_h2h(token, match_id):
    host = ".".join(["api", "football-data", "org"])
    r = requests.get(f"https://{host}/v4/matches/{match_id}/head2head", headers={"X-Auth-Token": token}, params={"limit": 30}, timeout=15)
    r.raise_for_status()
    return r.json().get("matches", [])

@st.cache_data(ttl=1800, show_spinner=False)
def get_live_odds_events(odds_key, code):
    sport = ODDS_SPORTS.get(code)
    if not odds_key or not sport:
        return []
    host = ".".join(["api", "the-odds-api", "com"])
    r = requests.get(f"https://{host}/v4/sports/{sport}/odds", params={"apiKey": odds_key, "regions": "eu,uk,au", "markets": "h2h,spreads,totals", "oddsFormat": "decimal"}, timeout=15)
    r.raise_for_status()
    return r.json()

@st.cache_data(ttl=1800, show_spinner=False)
def fetch_asianbookie_html():
    hdrs = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
    for path in ("", "index.cfm", "tips.cfm"):
        try:
            host = ".".join(["www", "asianbookie", "com"])
            r = requests.get(f"https://{host}/{path}", headers=hdrs, timeout=12)
            if r.status_code == 200 and len(r.text) > 1500 and ("vs" in r.text.lower() or "tipsters pick" in r.text.lower()):
                return r.text
        except Exception:
            pass
    return ""

def _norm_team(name):
    s = re.sub(r"\b(fc|cf|afc|sc|ac|as|ssc|rcd|cd|ud|sd|ca|club|de|del|la|the|utd|united)\b", "", name.lower())
    return re.sub(r"[^a-z0-9]", "", s)

def parse_asianbookie_tips(raw_text):
    if not raw_text:
        return []
    txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " | ", raw_text))
    tips = []
    for m in re.finditer(r"([A-Za-z0-9 .'\-]{3,32})\s+(?:vs\.?|v)\s+([A-Za-z0-9 .'\-]{3,32})(.{0,160})", txt, re.I):
        ht, at, tail = m.group(1).strip(" |:-"), m.group(2).strip(" |:-"), m.group(3)
        pick_side = ""
        if re.search(r"\b(over|ov)\b", tail, re.I):
            pick_side = "Over"
        elif re.search(r"\b(under|un)\b", tail, re.I):
            pick_side = "Under"
        elif re.search(r"\b(draw|x)\b", tail, re.I):
            pick_side = "Draw"
        else:
            nh, na = _norm_team(ht), _norm_team(at)
            for tok in re.findall(r"[A-Za-z0-9 .'\-]{3,30}", tail):
                nt = _norm_team(tok)
                if len(nt) >= 3:
                    if difflib.SequenceMatcher(None, nt, nh).ratio() >= 0.65:
                        pick_side = ht
                        break
                    if difflib.SequenceMatcher(None, nt, na).ratio() >= 0.65:
                        pick_side = at
                        break
        if pick_side:
            tips.append({"home": ht, "away": at, "pick": pick_side, "raw": tail.strip()[:55]})
    for m in re.finditer(r"([A-Za-z0-9 .'\-]{3,28})\s*\|\s*([A-Za-z0-9 .'\-]{3,28})(?:.{0,120}?)\b(\d{2}%)\s+of\s+tipsters\s+pick\s+([A-Za-z0-9 .'\-]{3,28})", txt, re.I):
        ht, at, pct, pk = m.group(1).strip(), m.group(2).strip(), m.group(3), m.group(4).strip()
        if "over" in pk.lower():
            pk_clean = "Over"
        elif "under" in pk.lower():
            pk_clean = "Under"
        else:
            pk_clean = pk
        tips.append({"home": ht, "away": at, "pick": pk_clean, "raw": f"{pct} tipsters: {pk}"})
    return tips

def match_ab_tip(tips, ht, at):
    if not tips:
        return None
    nh, na = _norm_team(ht), _norm_team(at)
    best, bsc = None, 0.0
    for t in tips:
        sc = (difflib.SequenceMatcher(None, nh, _norm_team(t["home"])).ratio() + difflib.SequenceMatcher(None, na, _norm_team(t["away"])).ratio()) / 2.0
        if sc > bsc:
            bsc, best = sc, t
    return best if bsc >= 0.55 else None

def _parse_bk_markets(bk, eh_raw, ea_raw):
    item = {"key": bk.get("key", ""), "bookmaker": bk.get("title", "Bookmaker"), "h2h": None, "spread": None, "total": None}
    for mkt in bk.get("markets", []):
        k, outcomes = mkt.get("key"), mkt.get("outcomes", [])
        if k == "h2h" and len(outcomes) >= 3:
            oh = next((o["price"] for o in outcomes if o["name"] == eh_raw), None)
            oa = next((o["price"] for o in outcomes if o["name"] == ea_raw), None)
            od = next((o["price"] for o in outcomes if o["name"].lower() == "draw"), None)
            if oh and od and oa:
                item["h2h"] = (float(oh), float(od), float(oa))
        elif k == "spreads" and len(outcomes) >= 2:
            ho = next((o for o in outcomes if o["name"] == eh_raw), None)
            ao = next((o for o in outcomes if o["name"] == ea_raw), None)
            if ho and ao and "point" in ho:
                item["spread"] = (float(ho["point"]), float(ho["price"]), float(ao["price"]))
        elif k == "totals" and len(outcomes) >= 2:
            ov = next((o for o in outcomes if o["name"].lower() == "over"), None)
            un = next((o for o in outcomes if o["name"].lower() == "under"), None)
            if ov and un and "point" in ov:
                item["total"] = (float(ov["point"]), float(ov["price"]), float(un["price"]))
    return item

def match_bookie_odds(events, ht, at):
    if not events:
        return {}
    nh, na = _norm_team(ht), _norm_team(at)
    best_ev, best_score = None, 0.0
    for ev in events:
        eh, ea = _norm_team(ev.get("home_team", "")), _norm_team(ev.get("away_team", ""))
        sc = (difflib.SequenceMatcher(None, nh, eh).ratio() + difflib.SequenceMatcher(None, na, ea).ratio()) / 2.0
        if sc > best_score:
            best_score, best_ev = sc, ev
    if not best_ev or best_score < 0.52:
        return {}
    bks = best_ev.get("bookmakers", [])
    if not bks:
        return {}
    eh_raw, ea_raw = best_ev.get("home_team", ""), best_ev.get("away_team", "")
    parsed = [_parse_bk_markets(b, eh_raw, ea_raw) for b in bks]
    parsed.sort(key=lambda x: ASIAN_PRIORITY.index(x["key"]) if x["key"] in ASIAN_PRIORITY else 99)
    primary = dict(parsed[0])
    primary["all_bookies"] = parsed
    return primary

def ah_to_mm(fav_line, fav_odds, dog_odds):
    g = int(abs(fav_line) + 1e-6)
    frac = round(abs(fav_line) - g, 2)
    edge_pct = int(round(((1.0 / fav_odds) - (1.0 / dog_odds)) * 100))
    if frac == 0.0:
        adj = max(-90, min(90, edge_pct))
    elif frac == 0.25:
        adj = max(-90, min(-10, -35 + edge_pct))
    elif frac == 0.50:
        adj = max(-90, min(-10, -65 + edge_pct))
    else:
        g += 1
        adj = max(10, min(90, 45 + edge_pct))
    return format_mm(g, adj / 100.0)

def total_to_mm(pt, over_odds, under_odds):
    g = int(pt + 1e-6)
    frac = round(pt - g, 2)
    edge_pct = int(round(((1.0 / over_odds) - (1.0 / under_odds)) * 100))
    if frac == 0.0:
        adj = max(-90, min(90, edge_pct))
    elif frac == 0.25:
        adj = max(10, min(90, 45 + edge_pct))
    elif frac == 0.50:
        adj = max(10, min(90, 75 + edge_pct))
    else:
        g += 1
        adj = max(-90, min(-10, -45 + edge_pct))
    return format_mm(g, adj / 100.0)

def clean_list(raw):
    res = []
    for m in raw:
        ft = m.get("score", {}).get("fullTime", {})
        ht, at = m.get("homeTeam", {}).get("name"), m.get("awayTeam", {}).get("name")
        if ht and at:
            res.append({"id": m.get("id"), "utc": str(m.get("utcDate", "")), "date": str(m.get("utcDate", ""))[:10], "status": m.get("status", ""), "md": m.get("matchday", "-"), "comp": m.get("competition", {}).get("name", ""), "home": ht, "away": at, "hg": int(ft["home"]) if ft.get("home") is not None else None, "ag": int(ft["away"]) if ft.get("away") is not None else None})
    res.sort(key=lambda x: x["utc"])
    return res

def load_auto(token, code, season):
    all_m = clean_list(get_matches(token, code, season))
    done = [m for m in all_m if m["status"] == "FINISHED" and m["hg"] is not None]


def parse_mm(text):
    s = text.strip().replace(" ", "")
