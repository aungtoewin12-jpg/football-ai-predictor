import difflib, math, os, re, requests, streamlit as st
from datetime import datetime, timezone, timedelta

LEAGUES = {
    "England — Premier League (PL)": "PL",
    "England — Championship (ELC)": "ELC",
    "England — League One (E2)": "E2",
    "England — League Two (E3)": "E3",
    "Spain — La Liga (PD)": "PD",
    "Spain — Segunda División (SP2)": "SP2",
    "Germany — Bundesliga (BL1)": "BL1",
    "Italy — Serie A (SA)": "SA",
    "Italy — Serie B (I2)": "I2",
    "France — Ligue 1 (FL1)": "FL1",
    "Netherlands — Eredivisie (DED)": "DED",
    "Portugal — Primeira Liga (PPL)": "PPL",
    "Scotland — Premiership (SC0)": "SC0",
    "Belgium — Pro League (B1)": "B1",
    "Turkey — Super Lig (T1)": "T1",
    "Greece — Super League (G1)": "G1",
    "UEFA — Champions League (CL)": "CL",
    "Brazil — Serie A (BSA)": "BSA",
    "UEFA — European Championship (EC)": "EC",
    "FIFA — World Cup (WC)": "WC",
}

ODDS_SPORTS = {"PL": "soccer_epl", "ELC": "soccer_efl_champ", "PD": "soccer_spain_la_liga", "BL1": "soccer_germany_bundesliga", "SA": "soccer_italy_serie_a", "FL1": "soccer_france_ligue_one", "DED": "soccer_netherlands_eredivisie", "PPL": "soccer_portugal_primeira_liga", "CL": "soccer_uefa_champs_league", "BSA": "soccer_brazil_campeonato", "EC": "soccer_uefa_european_championship", "SC0": "soccer_spl", "B1": "soccer_belgium_first_div", "T1": "soccer_turkey_super_league", "G1": "soccer_greece_super_league", "WC": "soccer_fifa_world_cup"}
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

@st.cache_data(ttl=3601, show_spinner=False)
def get_team_history(token, team_id):
    if not team_id: return []
    r = requests.get(f"https://football-data.org{team_id}/matches", headers={"X-Auth-Token": token}, params={"status": "FINISHED", "limit": 100}, timeout=15)
    return r.json().get("matches", []) if r.status_code == 200 else []

@st.cache_data(ttl=1800, show_spinner=False)
def get_live_odds_events(odds_key, code):
    sport = ODDS_SPORTS.get(code)
    if not odds_key or not sport:
        return []
    host = ".".join(["api", "the-odds-api", "com"])
    r = requests.get(f"https://{host}/v4/sports/{sport}/odds", params={"apiKey": odds_key, "regions": "eu,uk,au", "markets": "h2h,spreads,totals", "oddsFormat": "decimal"}, timeout=15)
    r.raise_for_status()
    return r.json()

@st.cache_data(ttl=600)
def fetch_asianbookie_html():
    hdrs = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9"
    }
    host = ".".join(["asianbookie", "com"])
    for scheme in ("https", "http"):
        for path in ("", "tips"):
            try:
                url = f"{scheme}://{host}/{path}".rstrip("/")
                r = requests.get(url, headers=hdrs, timeout=12)
                txt_low = r.text.lower()
                if r.status_code == 200 and len(r.text) > 1500 and any(k in txt_low for k in ("hot picks", "tipsters pick", "asian handicap", "vs")):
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

    for m in re.finditer(r"\b(\d{2}%)\s+of\s+tipsters\s+pick\s+([A-Za-z0-9 .'\-]{3,32})", txt, re.I):
        pct, pk = m.group(1), m.group(2).strip(" |:-")
        pre = txt[max(0, m.start() - 220):m.start()]
        clean_pre = re.sub(r"\$[\d.,]+M\s+staked|\d+\s+bets|@\s*[\d.]+|[+-]\d+(?:\.\d+)?|\d{2}%|\b\d{1,2}\s+[A-Z]{3}\b|\b\d{2}:\d{2}\b|Over\s+[\d.]+\s+Goals|Under\s+[\d.]+\s+Goals", " | ", pre, flags=re.I)
        parts = [p.strip(" |:-") for p in clean_pre.split("|") if len(p.strip(" |:-")) >= 3 and not re.search(r"staked|bets|pick|hot|see all|season|day", p, re.I)]
        ht = parts[-2] if len(parts) >= 2 else pk
        at = parts[-1] if len(parts) >= 2 else ""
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
        h_obj = m.get("homeTeam", {}) or {}
        a_obj = m.get("awayTeam", {}) or {}
        ht, at = h_obj.get("name"), a_obj.get("name")
        utc_str = str(m.get("utcDate", ""))
        date_mmt, time_mmt = utc_str[:10], utc_str[11:16]
        try:
            dt_utc = datetime.strptime(utc_str[:19], "%Y-%m-%dT%H:%M:%S")
            dt_mmt = dt_utc + timedelta(hours=6, minutes=30)
            date_mmt = dt_mmt.strftime("%Y-%m-%d")
            time_mmt = dt_mmt.strftime("%H:%M")
        except Exception:
            pass
        if ht and at:
            res.append({
                "id": m.get("id"),
                "utc": utc_str,
                "date": date_mmt,
                "time_mmt": time_mmt,
                "status": m.get("status", ""),
                "md": m.get("matchday", "-"),
                "comp": m.get("competition", {}).get("name", ""),
                "hid": h_obj.get("id"),
                "aid": a_obj.get("id"),
                "home": ht,
                "away": at,
                "hg": int(ft["home"]) if ft.get("home") is not None else None,
                "ag": int(ft["away"]) if ft.get("away") is not None else None
            })
    res.sort(key=lambda x: x["utc"])
    return res

EXTRA_LEAGUES_MAP = {
    "SC0": ("Scottish Premiership", "sco.1"),
    "B1": ("Belgian Pro League", "bel.1"),
    "T1": ("Turkish Super Lig", "tur.1"),
    "G1": ("Greek Super League", "gre.1"),
    "E2": ("English League One", "eng.3"),
    "E3": ("English League Two", "eng.4"),
    "SP2": ("Spanish Segunda División", "esp.2"),
    "I2": ("Italian Serie B", "ita.2"),
}

def _fetch_csv_rows(url):
    import csv, io
    hdrs = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept": "text/csv,text/plain,*/*",
        "Referer": "https://football-data.co.uk"
    }
    try:
        r = requests.get(url, headers=hdrs, timeout=12)
        if r.status_code != 200 or not r.text or "<html" in r.text.lower()[:300]:
            return []
        return list(csv.DictReader(io.StringIO(r.text.lstrip("\ufeff"))))
    except Exception:
        return []

def _fetch_espn_events(slug, days_back=60, days_ahead=14):
    espn_host = ".".join(["site", "api", "espn", "com"])
    base_url = "/".join([f"https://{espn_host}", "apis", "site", "v2", "sports", "soccer", slug, "scoreboard"])
    now_utc = datetime.utcnow()
    start_s = (now_utc - timedelta(days=days_back)).strftime("%Y%m%d")
    end_s = (now_utc + timedelta(days=days_ahead)).strftime("%Y%m%d")
    hdrs = {"User-Agent": "Mozilla/5.0"}
    try:
        r = requests.get(base_url, params={"dates": f"{start_s}-{end_s}", "limit": 300}, headers=hdrs, timeout=15)
        if r.status_code == 200:
            evs = r.json().get("events") or []
            if evs:
                return evs
        r2 = requests.get(base_url, headers=hdrs, timeout=15)
        if r2.status_code == 200:
            return r2.json().get("events") or []
    except Exception:
        pass
    return []


def load_extra_csv_league(code, season):
    comp_name, espn_slug = EXTRA_LEAGUES_MAP.get(code, (code, ""))
    base_uk = ".".join(["www", "football-data", "co", "uk"])
    fix_url = "/".join([f"https://{base_uk}", "fixtures.csv"])
    all_m, done, seen_keys = [], [], set()

    def parse_dt_mmt(d_raw, t_raw):
        t_clean = (t_raw or "15:00").strip()[:5] or "15:00"
        for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%y %H:%M", "%Y-%m-%d %H:%M"):
            try:
                dt_utc = datetime.strptime(f"{d_raw.strip()} {t_clean}", fmt)
                dt_mmt = dt_utc + timedelta(hours=6, minutes=30)
                return dt_mmt.strftime("%Y-%m-%d"), dt_mmt.strftime("%H:%M"), dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
            except Exception:
                pass
        return d_raw.strip(), t_clean, d_raw.strip()

    for yr in (season, season - 1):
        yr_short = f"{str(yr)[-2:]}{str(yr + 1)[-2:]}"
        hist_url = "/".join([f"https://{base_uk}", "mmz4281", yr_short, f"{code}.csv"])
        rows = _fetch_csv_rows(hist_url)
        if not rows:
            continue
        for idx, row in enumerate(rows):
            ht = (row.get("HomeTeam") or "").strip()
            at = (row.get("AwayTeam") or "").strip()
            d_raw = (row.get("Date") or "").strip()
            if not ht or not at or not d_raw:
                continue
            d_str, t_str, u_str = parse_dt_mmt(d_raw, row.get("Time"))
            hg_s, ag_s = (row.get("FTHG") or "").strip(), (row.get("FTAG") or "").strip()
            hg = int(hg_s) if hg_s.isdigit() else None
            ag = int(ag_s) if ag_s.isdigit() else None
            item = {
                "id": 800000 + idx, "utc": u_str, "date": d_str, "time_mmt": t_str,
                "status": "FINISHED" if hg is not None else "SCHEDULED",
                "md": "-", "comp": comp_name, "hid": None, "aid": None,
                "home": ht, "away": at, "hg": hg, "ag": ag
            }
            all_m.append(item)
            seen_keys.add((d_str, ht.lower()[:5], at.lower()[:5]))
            if hg is not None and ag is not None:
                done.append(item)
        if done:
            break

    for idx, row in enumerate(_fetch_csv_rows(fix_url)):
        if (row.get("Div") or "").strip().upper() != code:
            continue
        ht = (row.get("HomeTeam") or "").strip()
        at = (row.get("AwayTeam") or "").strip()
        d_raw = (row.get("Date") or "").strip()
        if not ht or not at or not d_raw:
            continue
        d_str, t_str, u_str = parse_dt_mmt(d_raw, row.get("Time"))
        k = (d_str, ht.lower()[:5], at.lower()[:5])
        if k in seen_keys:
            continue
        seen_keys.add(k)
        all_m.append({
            "id": 900000 + idx, "utc": u_str, "date": d_str, "time_mmt": t_str,
            "status": "SCHEDULED", "md": "-", "comp": comp_name, "hid": None, "aid": None,
            "home": ht, "away": at, "hg": None, "ag": None
        })

    if espn_slug:
        for idx, ev in enumerate(_fetch_espn_events(espn_slug)):
            comps = (ev.get("competitions") or [{}])[0]
            competitors = comps.get("competitors") or []
            if len(competitors) < 2:
                continue
            h_c = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
            a_c = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])
            ht = (h_c.get("team") or {}).get("shortDisplayName") or (h_c.get("team") or {}).get("name") or ""
            at = (a_c.get("team") or {}).get("shortDisplayName") or (a_c.get("team") or {}).get("name") or ""
            u_raw = str(ev.get("date") or "")
            try:
                dt_utc = datetime.strptime(u_raw[:16], "%Y-%m-%dT%H:%M")
                dt_mmt = dt_utc + timedelta(hours=6, minutes=30)
                d_str, t_str = dt_mmt.strftime("%Y-%m-%d"), dt_mmt.strftime("%H:%M")
                u_str = dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
            except Exception:
                d_str, t_str, u_str = u_raw[:10], u_raw[11:16], u_raw
            k = (d_str, ht.lower()[:5], at.lower()[:5])
            if not ht or not at or k in seen_keys:
                continue
            seen_keys.add(k)
            st_obj = ((ev.get("status") or {}).get("type") or {})
            is_fin = bool(st_obj.get("completed"))
            hg = int(h_c["score"]) if is_fin and str(h_c.get("score", "")).isdigit() else None
            ag = int(a_c["score"]) if is_fin and str(a_c.get("score", "")).isdigit() else None
            item = {
                "id": 950000 + idx, "utc": u_str, "date": d_str, "time_mmt": t_str,
                "status": "FINISHED" if is_fin else "SCHEDULED",
                "md": "-", "comp": comp_name, "hid": None, "aid": None,
                "home": ht, "away": at, "hg": hg, "ag": ag
            }
            all_m.append(item)
            if is_fin and hg is not None and ag is not None:
                done.append(item)

    all_m.sort(key=lambda x: x["utc"])
    done.sort(key=lambda x: x["utc"])
    return all_m, done, season

def load_auto(token, code, season):
    if code in EXTRA_LEAGUES_MAP:
        return load_extra_csv_league(code, season)
    all_m = clean_list(get_matches(token, code, season))
    done = [m for m in all_m if m["status"] == "FINISHED" and m["hg"] is not None]
    if not done and season > 2020:
        alt_m = clean_list(get_matches(token, code, season - 1))
        alt_done = [m for m in alt_m if m["status"] == "FINISHED" and m["hg"] is not None]
        if alt_done:
            return alt_m, alt_done, season - 1
    return all_m, done, season
 
def parse_mm(text):
    s = text.strip().replace(" ", "")
    if s in ("=", "0", "0="):
        return (0, 0.0)
    m = re.fullmatch(r"(\d+)([+-])(\d{1,3})", s)
    return (int(m.group(1)), (1 if m.group(2) == "+" else -1) * (int(m.group(3)) / 100.0)) if m and int(m.group(3)) <= 100 else None

def format_mm(g, adj):
    pct = int(round(abs(adj) * 100))
    return ("0=" if g == 0 else f"{g}=") if pct == 0 else f"{g}{'+' if adj > 0 else '-'}{pct}"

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
    for g, adj in [(0, 0.0)] + [(0, -k / 100.0) for k in range(10, 100, 10)] + [(g, k / 100.0) for g in range(1, 6) for k in range(90, -100, -10)]:
        ev = abs(mm_stats(mat, g, adj, body, fh)["ev"])
        if ev < best_abs:
            best_abs, best_str = ev, format_mm(g, adj)
    return best_str

def ai_verdict(mat, fav, dog, fh, fair_b, bk_b, fair_t, bk_t):
    cbp, ctp = parse_mm(bk_b), parse_mm(bk_t)
    b_pick, b_ev, b_msg = "N/A", 0.0, "ကြေးပုံစံ မှားယွင်းနေပါသည်"
    if cbp:
        ev_fav = mm_stats(mat, cbp[0], cbp[1], True, fh)["ev"]
        if ev_fav >= 0.06:
            b_pick, b_ev, b_msg = f"{fav} (အပေါ်)", ev_fav, f"STRONG VALUE: {fav} (အပေါ်) ကို ရွေးသင့်သည် — Fair ({fair_b}) ထက် Asian Bookie ({bk_b}) သက်သာသည် (EV {ev_fav*100:+.1f}%)"
        elif ev_fav >= 0.02:
            b_pick, b_ev, b_msg = f"{fav} (အပေါ်)", ev_fav, f"SLIGHT EDGE: {fav} (အပေါ်) အနည်းငယ် အားသာသည် — Fair ({fair_b}) vs Bookie ({bk_b}) (EV {ev_fav*100:+.1f}%)"
        elif ev_fav <= -0.06:
            b_pick, b_ev, b_msg = f"{dog} (အောက်)", -ev_fav, f"STRONG VALUE: {dog} (အောက်) ကို ရွေးသင့်သည် — Asian Bookie က {fav} ကို ကြေးပြင်း ({bk_b} vs Fair {fair_b}) ဖွင့်ထားသည် (EV {-ev_fav*100:+.1f}%)"
        elif ev_fav <= -0.02:
            b_pick, b_ev, b_msg = f"{dog} (အောက်)", -ev_fav, f"SLIGHT EDGE: {dog} (အောက်) အနည်းငယ် အားသာသည် — Bookie ({bk_b}) က Fair ({fair_b}) ထက် မာနေသည် (EV {-ev_fav*100:+.1f}%)"
        else:
            b_pick, b_ev, b_msg = "SKIP (မျှခြေ)", abs(ev_fav), f"NO EDGE / SKIP: ဘော်ဒီကြေး မျှခြေနီးပါး ဖြစ်နေသည် (Fair {fair_b} vs Bookie {bk_b} | EV {ev_fav*100:+.1f}%)"
    t_pick, t_ev, t_msg = "N/A", 0.0, "ဂိုးပေါင်းကြေး မှားယွင်းနေပါသည်"
    if ctp:
        ev_ov = mm_stats(mat, ctp[0], ctp[1], False, True)["ev"]
        if ev_ov >= 0.04:
            t_pick, t_ev, t_msg = "Over (ဂိုးပေါ်)", ev_ov, f"VALUE OVER: ဂိုးပေါ် (Over {bk_t}) ကို ရွေးသင့်သည် — Fair ({fair_t}) ထက် သက်သာနေသည် (EV {ev_ov*100:+.1f}%)"
        elif ev_ov <= -0.04:
            t_pick, t_ev, t_msg = "Under (ဂိုးအောက်)", -ev_ov, f"VALUE UNDER: ဂိုးအောက် (Under {bk_t}) ကို ရွေးသင့်သည် — Bookie ({bk_t}) က Fair ({fair_t}) ထက် မြင့်နေသည် (EV {-ev_ov*100:+.1f}%)"
        else:
            t_pick, t_ev, t_msg = "SKIP (မျှခြေ)", abs(ev_ov), f"NO EDGE: ဂိုးပေါင်း မျှခြေဖြစ်နေသည် (Fair {fair_t} vs Bookie {bk_t} | EV {ev_ov*100:+.1f}%)"
    return {"b_pick": b_pick, "b_ev": b_ev, "b_msg": b_msg, "t_pick": t_pick, "t_ev": t_ev, "t_msg": t_msg}

def eval_ah(mat, line, odds, is_home=True):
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

@st.cache_data(ttl=86400, show_spinner=False)
def get_team_history(token, team_id):
    if not team_id:
        return []
    host = ".".join(["api", "football-data", "org"])
    r = requests.get(
        f"https://{host}/v4/teams/{team_id}/matches",
        headers={"X-Auth-Token": token},
        params={"status": "FINISHED", "limit": 100},
        timeout=15
    )
    if r.status_code != 200:
        return []
    return r.json().get("matches", [])

@st.cache_data(ttl=1200, show_spinner=False)
def get_team_history(token, team_id):
    if not team_id:
        return [], "No Team ID"
    host = ".".join(["api", "football-data", "org"])
    try:
        r = requests.get(
            f"https://{host}/v4/teams/{team_id}/matches",
            headers={"X-Auth-Token": token},
            timeout=15
        )
        if r.status_code == 200:
            return r.json().get("matches", []), "OK"
        return [], f"HTTP {r.status_code}"
    except Exception as e:
        return [], str(e)

def get_h2h_list(token, code, used_yr, prev_yr, all_m, done, ht, at):
    nh, na = _norm_team(ht), _norm_team(at)

    hid = next((m.get("hid") for m in all_m if _norm_team(m["home"]) == nh and m.get("hid")), None)
    if not hid:
        hid = next((m.get("aid") for m in all_m if _norm_team(m["away"]) == nh and m.get("aid")), None)

    aid = next((m.get("aid") for m in all_m if _norm_team(m["away"]) == na and m.get("aid")), None)
    if not aid:
        aid = next((m.get("hid") for m in all_m if _norm_team(m["home"]) == na and m.get("hid")), None)

    def _is_pair(m):
        if hid and aid and m.get("hid") and m.get("aid"):
            return {m["hid"], m["aid"]} == {hid, aid}
        mh, ma = _norm_team(m["home"]), _norm_team(m["away"])
        return {mh, ma} == {nh, na}

    hmap = {m["id"] or f"{m['date']}_{m['home']}": m for m in done if _is_pair(m)}

    # 1. အသင်း၏ ပွဲစဉ်အားလုံး (parameter မပါဘဲ) ဆွဲထုတ်စစ်ဆေးခြင်း
    for tid in (hid, aid):
        if tid and len(hmap) < 2:
            raw_hist, _ = get_team_history(token, tid)
            for m in clean_list(raw_hist):
                if m["status"] == "FINISHED" and m["hg"] is not None and _is_pair(m):
                    hmap[m["id"] or f"{m['date']}_{m['home']}"] = m

    # 2. ယခင်ရာသီ (Previous Seasons) မှ ထပ်မံရှာဖွေခြင်း
    if len(hmap) < 2:
        for y in range(used_yr - 1, used_yr - max(int(prev_yr), 2) - 1, -1):
            try:
                for m in clean_list(get_matches(token, code, y)):
                    if m["status"] == "FINISHED" and m["hg"] is not None and _is_pair(m):
                        hmap[m["id"] or f"{m['date']}_{m['home']}"] = m
            except Exception:
                pass

    return sorted(hmap.values(), key=lambda x: x["date"], reverse=True)


    # 1. H2H Endpoint မှ တိုက်ရိုက်စမ်းသပ်ခြင်း
    pid = next((m["id"] for m in all_m if _is_pair(m) and m["id"]), None)
    if pid:
        try:
            for m in clean_list(get_h2h(token, pid)):
                if m["status"] == "FINISHED" and m["hg"] is not None:
                    hmap[m["id"] or f"{m['date']}_{m['home']}"] = m
        except Exception:
            pass

    # 2. အသင်း၏ နောက်ဆုံး ပွဲ ၁၀၀ သမိုင်းကြောင်းမှ Team ID ဖြင့် တိုက်ရိုက်စစ်ထုတ်ခြင်း
    for tid in (hid, aid):
        if tid and len(hmap) < 2:
            try:
                for m in clean_list(get_team_history(token, tid)):
                    if m["status"] == "FINISHED" and m["hg"] is not None and _is_pair(m):
                        hmap[m["id"] or f"{m['date']}_{m['home']}"] = m
            except Exception:
                pass

    return sorted(hmap.values(), key=lambda x: x["date"], reverse=True)


def _time_weight(date_str, ref_dt, decay=0.0045):
    try:
        dt = datetime.strptime(date_str[:10], "%Y-%m-%d")
        return math.exp(-decay * max((ref_dt - dt).days, 0))
    except Exception:
        return 0.6

def _w_avg(vals, weights, fallback):
    tw = sum(weights)
    return sum(v * w for v, w in zip(vals, weights)) / tw if tw > 1e-6 else fallback

def compute_model(done, ht, at, form_n=5, h2h=None, wf=0.45, wh=0.08, home_boost=1.08, rho=-0.06, bk_odds=None):
    try:
        ref_dt = datetime.strptime(done[-1]["date"][:10], "%Y-%m-%d") if done else datetime.utcnow()
    except Exception:
        ref_dt = datetime.utcnow()

    d_weights = [_time_weight(m["date"], ref_dt, 0.005) for m in done]
    avg_h = max(_w_avg([m["hg"] for m in done], d_weights, 1.45), 0.25)
    avg_a = max(_w_avg([m["ag"] for m in done], d_weights, 1.15), 0.25)

    def raw_rates(t):
        hm = [m for m in done if m["home"] == t]
        am = [m for m in done if m["away"] == t]
        hw_l = [_time_weight(m["date"], ref_dt, 0.009) for m in hm]
        aw_l = [_time_weight(m["date"], ref_dt, 0.009) for m in am]
        k_shrink = 3.0
        ha_raw = (_w_avg([m["hg"] for m in hm], hw_l, avg_h) / avg_h) if hm else 1.0
        hd_raw = (_w_avg([m["ag"] for m in hm], hw_l, avg_a) / avg_a) if hm else 1.0
        aa_raw = (_w_avg([m["ag"] for m in am], aw_l, avg_a) / avg_a) if am else 1.0
        ad_raw = (_w_avg([m["hg"] for m in am], aw_l, avg_h) / avg_h) if am else 1.0
        ha = (ha_raw * len(hm) + 1.0 * k_shrink) / (len(hm) + k_shrink)
        hd = (hd_raw * len(hm) + 1.0 * k_shrink) / (len(hm) + k_shrink)
        aa = (aa_raw * len(am) + 1.0 * k_shrink) / (len(am) + k_shrink)
        ad = (ad_raw * len(am) + 1.0 * k_shrink) / (len(am) + k_shrink)
        return ha, hd, aa, ad

    team_set = {m["home"] for m in done} | {m["away"] for m in done}
    strengths = {t: raw_rates(t) for t in team_set}

    def st_team(t):
        ha, hd, aa, ad = strengths.get(t, (1.0, 1.0, 1.0, 1.0))
        rec = [m for m in done if m["home"] == t or m["away"] == t][-form_n:]
        rw = [0.78 ** (len(rec) - 1 - idx) for idx in range(len(rec))]
        adj_gf, adj_ga = [], []
        for m in rec:
            is_h = (m["home"] == t)
            opp = m["away"] if is_h else m["home"]
            o_ha, o_hd, o_aa, o_ad = strengths.get(opp, (1.0, 1.0, 1.0, 1.0))
            gf_m = m["hg"] if is_h else m["ag"]
            ga_m = m["ag"] if is_h else m["hg"]
            opp_def = o_ad if is_h else o_hd
            opp_att = o_aa if is_h else o_ha
            adj_gf.append(gf_m / max(0.55, min(1.65, opp_def)))
            adj_ga.append(ga_m / max(0.55, min(1.65, opp_att)))
        gf = _w_avg(adj_gf, rw, 1.25)
        ga = _w_avg(adj_ga, rw, 1.25)
        return ha, hd, aa, ad, gf, ga, rec

    h_ha, h_hd, _, _, h_gf, h_ga, h_rec = st_team(ht)
    _, _, a_aa, a_ad, a_gf, a_ga, a_rec = st_team(at)

    bh = h_ha * a_ad * avg_h * home_boost
    ba = a_aa * h_hd * avg_a
    fh = ((h_gf * a_ad) + (a_ga * h_ha)) / 2.0 * (home_boost ** 0.5)
    fa = ((a_gf * h_hd) + (h_ga * a_aa)) / 2.0 / (home_boost ** 0.3)

    if h2h:
        wb = max(0.0, 1.0 - wf - wh)
        h2h_w = [_time_weight(m["date"], ref_dt, 0.0025) for m in h2h]
        hh = _w_avg([m["hg"] if m["home"] == ht else m["ag"] for m in h2h], h2h_w, bh)
        ha_g = _w_avg([m["ag"] if m["home"] == ht else m["hg"] for m in h2h], h2h_w, ba)
        lh = max(0.22, wb * bh + wf * fh + wh * hh)
        la = max(0.22, wb * ba + wf * fa + wh * ha_g)
    else:
        wb = max(0.0, 1.0 - wf)
        lh = max(0.22, wb * bh + wf * fh)
        la = max(0.22, wb * ba + wf * fa)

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
    hw, dr, aw = hw / tp, dr / tp, aw / tp
    norm_mat = [(h, a, p / tp) for h, a, p in mat]

    if bk_odds and isinstance(bk_odds, dict) and bk_odds.get("h2h"):
        oh, od, oa = bk_odds["h2h"]
        inv_sum = (1.0 / oh) + (1.0 / od) + (1.0 / oa)
        if inv_sum > 0:
            imp_h, imp_d, imp_a = (1.0 / oh) / inv_sum, (1.0 / od) / inv_sum, (1.0 / oa) / inv_sum
            hw = 0.70 * hw + 0.30 * imp_h
            dr = 0.70 * dr + 0.30 * imp_d
            aw = 0.70 * aw + 0.30 * imp_a

    return {"hw": hw, "dr": dr, "aw": aw, "o25": o25 / tp, "btts": btts / tp, "bsc": bsc, "bp": bp / tp, "lh": lh, "la": la, "mat": norm_mat, "h_gf": h_gf, "h_ga": h_ga, "a_gf": a_gf, "a_ga": a_ga, "h_rec": h_rec, "a_rec": a_rec}


def diagnose_miss(rd, pred_code, pred_p, hg, ag):
    act_code = "1" if hg > ag else ("X" if hg == ag else "2")
    if pred_code == act_code:
        return "မှန်ကန်သည် (Correct)"
    exp_tot, act_tot = rd["lh"] + rd["la"], hg + ag
    if pred_p >= 0.60:
        return "Upset / Overconfidence (60%+ နိုင်ခြေပေးသော်လည်း ရှုံး/သရေကျ)"

def convert_to_mm_odds(line, dec_odds, is_goal=False):
    abs_line = abs(line)
    rem = round(abs_line % 1, 2)
    base_int = int(abs_line)
    
    if rem == 0.0:
        mm_val = base_int
        pct = round((dec_odds - 2.0) * 100)
    elif rem == 0.5:
        mm_val = base_int
        pct = round((dec_odds - 2.0) * 100)
    elif rem == 0.25:
        mm_val = base_int
        pct = round(((dec_odds - 1.0) / 2.0 - 1.0) * 100)
    elif rem == 0.75:
        mm_val = base_int + 1
        pct = round((1.0 - (0.5 / max(dec_odds - 1.0, 0.1))) * 100)
    else:
        return f"Line {abs_line} ({dec_odds})"

    sign = "+" if pct > 0 else ""
    pct_str = "အပြည့်" if pct == 0 else f"{sign}{pct}"
    
    if is_goal:
        return f"{mm_val} ဂိုး ({pct_str})"
    if mm_val == 0 and rem in [0.0, 0.25]:
        return f"ဒဲ့ / သရေ ({pct_str})"
    if mm_val == 0 and rem == 0.5:
        return f"သရေရှုံး ({pct_str})"
    return f"{mm_val} လုံး ({pct_str})"

def analyze_odds_movement(open_line, open_odds, close_line, close_odds, is_goal=False):
    mm_open = convert_to_mm_odds(open_line, open_odds, is_goal)
    mm_close = convert_to_mm_odds(close_line, close_odds, is_goal)
    
    # Calculate true implied probability shift
    open_prob = (1.0 / open_odds) * 100
    close_prob = (1.0 / close_odds) * 100
    line_diff = abs(close_line) - abs(open_line)
    odds_diff = close_odds - open_odds
    
    if line_diff > 0 or (line_diff == 0 and odds_diff <= -0.08):
        signal = "🔥 Sharp Money Inflow (အပေါ်ကြေး/ဂိုးပေါ် ကြေးတက်)"
        verdict = "အပေါ်သင်း (သို့) ဂိုးပေါ်ဘက်သို့ ငွေကြေးအလုံးအရင်း စီးဝင်နေပြီး Bookie မှ အလျော်လျှော့ချထားသည်။"
    elif line_diff < 0 or (line_diff == 0 and odds_diff >= 0.08):
        signal = "⚠️ Reverse Movement (ကြေးပြန်ကျ / အောက်သင်းအားသာ)"
        verdict = "အပေါ်ကြေး လျော့ကျသွားသဖြင့် အောက်သင်း (သို့) ဂိုးအောက်ဘက်တွင် Value ရှိနေသည်။"
    else:
        signal = "⚖️ Stable Market (ကြေးငြိမ်နေသည်)"
        verdict = "ဖွင့်ကြေးနှင့် ပိတ်ကြေး သိသာစွာ ကွာဟမှုမရှိဘဲ ဈေးကွက်ပုံမှန်အတိုင်း ရှိနေသည်။"
        
    return {
        "mm_open": mm_open,
        "mm_close": mm_close,
        "prob_shift": round(close_prob - open_prob, 1),
        "signal": signal,
        "verdict": verdict
    }

def convert_to_mm_odds(line, dec_odds, is_goal=False):
    abs_line = abs(line)
    rem = round(abs_line % 1, 2)
    base_int = int(abs_line)
    
    if rem == 0.0:
        mm_val = base_int
        pct = round((dec_odds - 2.0) * 100)
    elif rem == 0.5:
        mm_val = base_int
        pct = round((dec_odds - 2.0) * 100)
    elif rem == 0.25:
        mm_val = base_int
        pct = round(((dec_odds - 1.0) / 2.0 - 1.0) * 100)
    elif rem == 0.75:
        mm_val = base_int + 1
        pct = round((1.0 - (0.5 / max(dec_odds - 1.0, 0.1))) * 100)
    else:
        return f"Line {abs_line} ({dec_odds})"

    sign = "+" if pct > 0 else ""
    pct_str = "အပြည့်" if pct == 0 else f"{sign}{pct}"
    
    if is_goal:
        return f"{mm_val} ဂိုး ({pct_str})"
    if mm_val == 0 and rem in [0.0, 0.25]:
        return f"ဒဲ့ / သရေ ({pct_str})"
    if mm_val == 0 and rem == 0.5:
        return f"သရေရှုံး ({pct_str})"
    return f"{mm_val} လုံး ({pct_str})"

def analyze_odds_movement(open_line, open_odds, close_line, close_odds, is_goal=False):
    mm_open = convert_to_mm_odds(open_line, open_odds, is_goal)
    mm_close = convert_to_mm_odds(close_line, close_odds, is_goal)
    
    open_prob = (1.0 / open_odds) * 100
    close_prob = (1.0 / close_odds) * 100
    line_diff = abs(close_line) - abs(open_line)
    odds_diff = close_odds - open_odds
    
    if line_diff > 0 or (line_diff == 0 and odds_diff <= -0.08):
        signal = "🔥 Sharp Money Inflow (အပေါ်ကြေး/ဂိုးပေါ် ကြေးတက်)"
        verdict = "အပေါ်သင်း (သို့) ဂိုးပေါ်ဘက်သို့ ငွေကြေးအလုံးအရင်း စီးဝင်နေပြီး Bookie မှ အလျော်လျှော့ချထားသည်။"
    elif line_diff < 0 or (line_diff == 0 and odds_diff >= 0.08):
        signal = "⚠️ Reverse Movement (ကြေးပြန်ကျ / အောက်သင်းအားသာ)"
        verdict = "အပေါ်ကြေး လျော့ကျသွားသဖြင့် အောက်သင်း (သို့) ဂိုးအောက်ဘက်တွင် Value ရှိနေသည်။"
    else:
        signal = "⚖️ Stable Market (ကြေးငြိမ်နေသည်)"
        verdict = "ဖွင့်ကြေးနှင့် ပိတ်ကြေး သိသာစွာ ကွာဟမှုမရှိဘဲ ဈေးကွက်ပုံမှန်အတိုင်း ရှိနေသည်။"
        
    return {
        "mm_open": mm_open,
        "mm_close": mm_close,
        "prob_shift": round(close_prob - open_prob, 1),
        "signal": signal,
        "verdict": verdict
    }

def extract_live_mm_inputs(event):
    ah_line, ah_odds = -0.50, 1.95
    ou_line, ou_odds = 2.50, 1.95
    home = event.get("home_team", "Home")
    
    for bm in event.get("bookmakers", []):
        for m in bm.get("markets", []):
            if m.get("key") == "spreads":
                for out in m.get("outcomes", []):
                    if out.get("name") == home and "point" in out:
                        ah_line = float(out["point"])
                        ah_odds = float(out.get("price", 1.95))
                        break
            elif m.get("key") == "totals":
                for out in m.get("outcomes", []):
                    if out.get("name") == "Over" and "point" in out:
                        ou_line = float(out["point"])
                        ou_odds = float(out.get("price", 1.95))
                        break
        if ah_odds != 1.95 or ou_odds != 1.95:
            break
    return ah_line, ah_odds, ou_line, ou_odds

def extract_live_mm_inputs(event):
    ah_line, ah_odds = -0.50, 1.95
    ou_line, ou_odds = 2.50, 1.95
    home = event.get("home_team", "Home")
    
    for bm in event.get("bookmakers", []):
        for m in bm.get("markets", []):
            if m.get("key") == "spreads":
                for out in m.get("outcomes", []):
                    if out.get("name") == home and "point" in out:
                        ah_line = float(out["point"])
                        ah_odds = float(out.get("price", 1.95))
                        break
            elif m.get("key") == "totals":
                for out in m.get("outcomes", []):
                    if out.get("name") == "Over" and "point" in out:
                        ou_line = float(out["point"])
                        ou_odds = float(out.get("price", 1.95))
                        break
        if ah_odds != 1.95 or ou_odds != 1.95:
            break
    return ah_line, ah_odds, ou_line, ou_odds

def filter_top_daily_picks(all_matches_list, top_n=15):
    # Sort matches descending by highest confidence percentage
    sorted_list = sorted(
        all_matches_list,
        key=lambda x: float(x.get("conf", 0)),
        reverse=True
    )
    return sorted_list[:top_n]

def compute_session_accuracy(saved_picks):
    total = len(saved_picks)
    settled = [p for p in saved_picks if p.get("result") in ["Win", "Loss"]]
    wins = sum(1 for p in settled if p.get("result") == "Win")
    losses = sum(1 for p in settled if p.get("result") == "Loss")
    pending = total - len(settled)
    
    acc_pct = round((wins / len(settled)) * 100, 1) if settled else 0.0
    
    # Calculate average confidence of winning vs losing picks
    avg_win_conf = round(sum(p.get("conf", 0) for p in settled if p.get("result") == "Win") / wins, 1) if wins else 0.0
    avg_loss_conf = round(sum(p.get("conf", 0) for p in settled if p.get("result") == "Loss") / losses, 1) if losses else 0.0
    
    return {
        "total": total,
        "settled": len(settled),
        "wins": wins,
        "losses": losses,
        "pending": pending,
        "accuracy": acc_pct,
        "avg_win_conf": avg_win_conf,
        "avg_loss_conf": avg_loss_conf
    }

