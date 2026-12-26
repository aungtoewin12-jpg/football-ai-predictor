import difflib, math, os, re, requests, streamlit as st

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

ODDS_SPORTS = {
    "PL": "soccer_epl", "ELC": "soccer_efl_champ", "PD": "soccer_spain_la_liga",
    "BL1": "soccer_germany_bundesliga", "SA": "soccer_italy_serie_a", "FL1": "soccer_france_ligue_one",
    "DED": "soccer_netherlands_eredivisie", "PPL": "soccer_portugal_primeira_liga", "CL": "soccer_uefa_champs_league",
    "BSA": "soccer_brazil_campeonato", "EC": "soccer_uefa_european_championship", "WC": "soccer_fifa_world_cup",
}

def _read_secret(keys):
    for k in keys:
        try:
            if k in st.secrets:
                val = str(st.secrets[k]).strip().strip('"').strip("'")
                if len(val) >= 15: return val
        except Exception: pass
        val = os.environ.get(k, "").strip().strip('"').strip("'")
        if len(val) >= 15: return val
    return ""

def get_token(): return _read_secret(("FOOTBALL_DATA_API_TOKEN", "FOOTBALL_DATA_TOKEN", "API_TOKEN"))
def get_odds_token(): return _read_secret(("ODDS_API_KEY", "THE_ODDS_API_KEY", "ODDS_TOKEN"))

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
    if not odds_key or not sport: return []
    host = ".".join(["api", "the-odds-api", "com"])
    r = requests.get(f"https://{host}/v4/sports/{sport}/odds", params={"apiKey": odds_key, "regions": "eu,uk", "markets": "h2h,spreads,totals", "oddsFormat": "decimal"}, timeout=15)
    r.raise_for_status()
    return r.json()

def _norm_team(name):
    s = re.sub(r"\b(fc|cf|afc|sc|ac|as|ssc|rcd|cd|ud|sd|ca|club|de|del|la|the)\b", "", name.lower())
    return re.sub(r"[^a-z0-9]", "", s)

def match_bookie_odds(events, ht, at):
    if not events: return {}
    nh, na = _norm_team(ht), _norm_team(at)
    best_ev, best_score = None, 0.0
    for ev in events:
        eh, ea = _norm_team(ev.get("home_team", "")), _norm_team(ev.get("away_team", ""))
        sc = (difflib.SequenceMatcher(None, nh, eh).ratio() + difflib.SequenceMatcher(None, na, ea).ratio()) / 2.0
        if sc > best_score: best_score, best_ev = sc, ev
    if not best_ev or best_score < 0.52: return {}
    bks = best_ev.get("bookmakers", [])
    if not bks: return {}
    bk = next((b for b in bks if b.get("key") in ("pinnacle", "betfair_ex_eu", "williamhill", "unibet_eu")), bks[0])
    out = {"bookmaker": bk.get("title", "Bookmaker"), "h2h": None, "spread": None, "total": None}
    eh_raw, ea_raw = best_ev.get("home_team", ""), best_ev.get("away_team", "")
    for mkt in bk.get("markets", []):
        k, outcomes = mkt.get("key"), mkt.get("outcomes", [])
        if k == "h2h" and len(outcomes) >= 3:
            oh = next((o["price"] for o in outcomes if o["name"] == eh_raw), None)
            oa = next((o["price"] for o in outcomes if o["name"] == ea_raw), None)
            od = next((o["price"] for o in outcomes if o["name"].lower() == "draw"), None)
            if oh and od and oa: out["h2h"] = (float(oh), float(od), float(oa))
        elif k == "spreads" and len(outcomes) >= 2:
            ho = next((o for o in outcomes if o["name"] == eh_raw), None)
            ao = next((o for o in outcomes if o["name"] == ea_raw), None)
            if ho and ao and "point" in ho: out["spread"] = (float(ho["point"]), float(ho["price"]), float(ao["price"]))
        elif k == "totals" and len(outcomes) >= 2:
            ov = next((o for o in outcomes if o["name"].lower() == "over"), None)
            un = next((o for o in outcomes if o["name"].lower() == "under"), None)
            if ov and un and "point" in ov: out["total"] = (float(ov["point"]), float(ov["price"]), float(un["price"]))
    return out

def ah_to_mm(fav_line, fav_odds, dog_odds):
    g = int(abs(fav_line) + 1e-6)
    frac = round(abs(fav_line) - g, 2)
    edge_pct = int(round(((1.0 / fav_odds) - (1.0 / dog_odds)) * 100))
    if frac == 0.0: adj = max(-90, min(90, edge_pct))
    elif frac == 0.25: adj = max(-90, min(-10, -35 + edge_pct))
    elif frac == 0.50: adj = max(-90, min(-10, -65 + edge_pct))
    else:
        g += 1
        adj = max(10, min(90, 45 + edge_pct))
    return format_mm(g, adj / 100.0)

def total_to_mm(pt, over_odds, under_odds):
    g = int(pt + 1e-6)
    frac = round(pt - g, 2)
    edge_pct = int(round(((1.0 / over_odds) - (1.0 / under_odds)) * 100))
    if frac == 0.0: adj = max(-90, min(90, edge_pct))
    elif frac == 0.25: adj = max(10, min(90, 45 + edge_pct))
    elif frac == 0.50: adj = max(10, min(90, 75 + edge_pct))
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
    if not done and season > 2020:
        alt_m = clean_list(get_matches(token, code, season - 1))
        alt_done = [m for m in alt_m if m["status"] == "FINISHED" and m["hg"] is not None]
        if alt_done: return alt_m, alt_done, season - 1
    return all_m, done, season

def parse_mm(text):
    s = text.strip().replace(" ", "")
    if s in ("=", "0", "0="): return (0, 0.0)
    m = re.fullmatch(r"(\d+)([+-])(\d{1,3})", s)
    return (int(m.group(1)), (1 if m.group(2) == "+" else -1) * (int(m.group(3)) / 100.0)) if m and int(m.group(3)) <= 100 else None

def format_mm(g, adj):
    pct = int(round(abs(adj) * 100))
    if pct == 0: return "0=" if g == 0 else f"{g}="
    return f"{g}{'+' if adj > 0 else '-'}{pct}"

def mm_stats(mat, g, adj, body=True, fh=True):
    w = sum(p for h, a, p in mat if (((h - a) if fh else (a - h)) if body else (h + a)) > g)
    ex = sum(p for h, a, p in mat if (((h - a) if fh else (a - h)) if body else (h + a)) == g)
    l = max(0.0, 1.0 - w - ex)
    ev = w + ex * adj - l
    var = w * ((1.0 - ev) ** 2) + ex * ((adj - ev) ** 2) + l * ((-1.0 - ev) ** 2)
    q_kelly = max(0.0, min(0.10, 0.25 * (ev / var))) if var > 1e-6 and ev > 0 else 0.0
    return {"ev": ev, "win_full": w, "win_half": ex if adj > 0 else 0.0, "push": ex if adj == 0 else 0.0, "lose_half": ex if adj < 0 else 0.0, "lose_full": l, "kelly": q_kelly}

def fair_mm_line(mat, body=True, fh=True):
    best_str, best_abs = "0=", 999.0
    candidates = [(0, 0.0)] + [(0, -k / 100.0) for k in range(10, 100, 10)] + [(g, k / 100.0) for g in range(1, 6) for k in range(90, -100, -10)]
    for g, adj in candidates:
        ev = abs(mm_stats(mat, g, adj, body, fh)["ev"])
        if ev < best_abs: best_abs, best_str = ev, format_mm(g, adj)
    return best_str

def ai_verdict(mat, fav, dog, fh, fair_b, bk_b, fair_t, bk_t):
    cbp, ctp = parse_mm(bk_b), parse_mm(bk_t)
    b_pick, b_ev, b_msg = "N/A", 0.0, "ကြေးပုံစံ မှားယွင်းနေပါသည်"
    if cbp:
        st_b = mm_stats(mat, cbp[0], cbp[1], True, fh)
        ev_fav = st_b["ev"]
        if ev_fav >= 0.06:
            b_pick, b_ev = f"{fav} (အပေါ်)", ev_fav
            b_msg = f"STRONG VALUE: {fav} (အပေါ်) ကို ရွေးချယ်သင့်သည် — မော်ဒယ် Fair Line ({fair_b}) ထက် Bookie ကြေး ({bk_b}) က ပိုသက်သာနေသည် (EV {ev_fav*100:+.1f}%)"
        elif ev_fav >= 0.02:
            b_pick, b_ev = f"{fav} (အပေါ်)", ev_fav
            b_msg = f"SLIGHT EDGE: {fav} (အပေါ်) အနည်းငယ် အားသာသည် — Fair Line ({fair_b}) vs Bookie ({bk_b}) (EV {ev_fav*100:+.1f}%)"
        elif ev_fav <= -0.06:
            b_pick, b_ev = f"{dog} (အောက်)", -ev_fav
            b_msg = f"STRONG VALUE: {dog} (အောက်) ကို ရွေးချယ်သင့်သည် — Bookie က {fav} ကို ကြေးအလွန်ပြင်း ({bk_b} vs Fair {fair_b}) ဖွင့်ထားသည် (EV {-ev_fav*100:+.1f}%)"
        elif ev_fav <= -0.02:
            b_pick, b_ev = f"{dog} (အောက်)", -ev_fav
            b_msg = f"SLIGHT EDGE: {dog} (အောက်) အနည်းငယ် အားသာသည် — Bookie ကြေး ({bk_b}) က Fair ({fair_b}) ထက် မာနေသည် (EV {-ev_fav*100:+.1f}%)"
        else:
            b_pick, b_ev = "SKIP (မျှခြေ)", abs(ev_fav)
            b_msg = f"NO EDGE / SKIP: ဘော်ဒီကြေး မျှခြေနီးပါး ဖြစ်နေသည် (Fair {fair_b} vs Bookie {bk_b} | EV {ev_fav*100:+.1f}%)"

    t_pick, t_ev, t_msg = "N/A", 0.0, "ဂိုးပေါင်းကြေး မှားယွင်းနေပါသည်"
    if ctp:
