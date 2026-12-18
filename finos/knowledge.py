"""What the AI tutor is told about FinOS itself and about the market the learner is looking at.

Kept small on purpose: local models (Ollama defaults to a 4k context) choke on a full dump, so only the
current page, pages matching the question, and the instruments the question names are included."""

import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from flask import g

from .concepts import CONCEPTS
from .content import ASSETS, MARKET_STAGES
from .db import get_db
from .help import BASICS, HELP, PAGE
from .indicators import calculate
from .insights import overview_data
from .lessons import LESSONS
from .market_series import daily_bars, session_change

ABOUT = ("FinOS is a paper-trading terminal for learning how markets work without risking money. Learners start with "
         "$10,000 of virtual cash. Synthetic mode uses simulated prices. Historical replay uses imported bars. Real-market paper trading uses sourced, potentially delayed quotes in a separate wallet. Each trading day has "
         "four sessions (Opening, Rally, Pullback, Recovery); the learner presses Advance market to move on, then closes "
         "the day and starts the next. The app teaches by doing: place orders, watch what happens, review results, "
         "and take short lessons and quizzes. It supports market, limit, stop and bracket orders, depth orders, short "
         "selling, options, IPOs, price alerts, backtests, Monte Carlo, a journal, goals and reports. "
         "Nothing in it is real money or real investment advice.")
WORDS = re.compile(r"[a-z0-9']{3,}")
STOP = {"the", "and", "how", "what", "does", "this", "that", "with", "for", "can", "you", "are", "was", "why", "from", "have", "has", "not", "get", "app", "finos", "use", "using", "work", "works"}
ROOT = Path(__file__).resolve().parent.parent
DOCS = ("README.md", "docs/PROJECT_GUIDE.md")      # shipped docs; missing files are skipped
CHUNK = 700


SYNONYMS = {"purchase": "buy", "bought": "buy", "sold": "sell", "selling": "sell", "stoploss": "stop", "profit": "pnl", "loss": "pnl",
            "earnings": "pnl", "gain": "pnl", "return": "pnl", "price": "quote", "cost": "fee", "commission": "fee", "charges": "fee",
            "money": "cash", "balance": "cash", "funds": "cash", "deposit": "funding", "withdraw": "funding", "delete": "remove",
            "reset": "start", "restart": "start", "login": "sign", "password": "sign", "diversify": "diversification",
            "volatile": "volatility", "risky": "risk", "dividends": "dividend", "learn": "lesson", "course": "lesson", "teach": "lesson"}


PHRASES = [({"limit", "pnl"}, {"stop", "bracket"}), ({"protect"}, {"stop", "bracket"}), ({"add", "cash"}, {"deposit", "funding"}),
           ({"more", "cash"}, {"deposit", "funding"}), ({"borrow"}, {"short"}), ({"bet", "fall"}, {"short"})]


def stem(word):
    word = SYNONYMS.get(word, word)
    for suffix in ("ing", "ed", "es", "ly", "ion", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[:-len(suffix)]
            break
    return SYNONYMS.get(word, word)


def words(text):
    return {stem(w) for w in WORDS.findall(text.lower()) if w not in STOP}


def split_doc(name, text):
    out, title, buf = [], name, []
    for line in text.splitlines() + ["# end"]:
        if line.startswith("#"):
            body = " ".join(buf).strip()
            while body:
                out.append((f"{name} / {title}", body[:CHUNK]))
                body = body[CHUNK:]
            title, buf = line.lstrip("# ").strip(), []
        else:
            buf.append(line.strip())
    return out


@lru_cache(maxsize=1)
def corpus():
    """Every piece of in-app documentation as (source, text): page help, lessons, README and the project guide."""
    chunks = [(f"Page help: {t}", " ".join([summary, *steps, *(f"{k}: {v}" for k, v in terms)])) for t, summary, steps, terms in HELP.values()]
    chunks += [("Basics", f"{t}: {d}") for t, d in BASICS]
    chunks += [(f"Finance concept: {k}", v) for k, v in CONCEPTS.items()]
    for lesson in LESSONS:
        chunks.append((f"Lesson: {lesson[1]}", lesson[6] + " " + " ".join(f"{h}: {t}" for h, t in lesson[7])))
    for name in DOCS:
        try:
            chunks += split_doc(name, (ROOT / name).read_text(encoding="utf-8"))
        except OSError:
            pass
    sets = [words(src + " " + text) for src, text in chunks]
    df = Counter(w for ws in sets for w in ws)
    return chunks, sets, {w: math.log(1 + len(chunks) / n) for w, n in df.items()}


def search(message, limit=5):
    chunks, sets, idf = corpus()
    # Preserve the phrasal verb before the tokenizer drops two-letter words.
    want = words(re.sub(r"\bback\s+up\b", "backup", message, flags=re.I))
    for trigger, extra in PHRASES:       # common ways learners ask for a feature without naming it
        if trigger <= want:
            want |= extra

    def points(ws):
        total = sum(idf[w] for w in want & ws)
        # a long word also matches another that starts with it (hedge/hedging, strad/straddle)
        total += 0.5 * sum(idf.get(w, 1) for w in want - ws if len(w) >= 5 and any(o.startswith(w) or w.startswith(o) for o in ws if len(o) >= 5))
        return total
    def boosted(i):
        return points(sets[i]) * (1.3 if chunks[i][0].startswith("Finance concept") else 1)
    scored = sorted(((boosted(i), i) for i in range(len(sets))), reverse=True)
    return [{"source": chunks[i][0], "text": chunks[i][1]} for score, i in scored[:limit] if score > 0]


def guide(page_endpoint, message):
    """The app's own documentation: the current page in full, the best matches for the question from everything
    written about FinOS, and a one-line summary of every page so 'what can it do' questions have an answer."""
    here = PAGE.get(page_endpoint)
    title, summary, steps, terms = HELP[here] if here else ("", "", [], [])
    return {"about_finos": ABOUT,
            "current_page": {"page": title, "what_it_is": summary, "how_to": steps, "terms": {t: d for t, d in terms}} if here else None,
            "best_matches_for_question": search(message),
            "everything_the_app_can_do": {v[0]: v[1] for v in HELP.values()}}


def mentioned(message, path):
    found = []
    for word in re.findall(r"[A-Za-z0-9.^=-]+", message):
        if word.upper() in ASSETS:
            found.append(word.upper())
    low = message.lower()
    found += [a.symbol for a in ASSETS.values() if len(a.name) > 3 and a.name.lower() in low]
    page = re.match(r"/markets/([^/]+)$", path)
    if page and page.group(1) in ASSETS:
        found.append(page.group(1))
    return list(dict.fromkeys(f for f in found if ASSETS[f].listed(g.user["stage"])))[:3]


def instrument(symbol):
    asset, stage = ASSETS[symbol], g.user["stage"]
    bars = daily_bars(asset, stage)
    last = bars[-20:]
    closes = [b["close"] / 100 for b in last]
    latest = (calculate(bars) or [{}])[-1].get("indicators", {})
    keep = ("rsi", "macd", "histogram", "roc", "sma", "ema", "band_low", "band_high", "atr")
    ind = {k: round(latest[k] / 100 if k in ("sma", "ema", "band_low", "band_high", "atr", "macd", "histogram") else latest[k], 2)
           for k in keep if latest.get(k) is not None}
    rows = get_db().execute("SELECT side, units, price FROM trades WHERE user_id = ? AND symbol = ? ORDER BY id", (g.user["id"], symbol)).fetchall()
    bought = [(r["units"], r["price"]) for r in rows if r["side"] == "buy"]
    held = sum(r["units"] if r["side"] == "buy" else -r["units"] for r in rows) / 1000
    out = {"symbol": symbol, "name": asset.name, "type": asset.kind, "sector": asset.sector, "about": asset.about,
           "price_usd": asset.price(stage) / 100, "change_since_last_session_pct": round(session_change(asset, stage), 2),
           "last_20_daily_closes_usd": closes, "range_20d_usd": [min(b["low"] for b in last) / 100, max(b["high"] for b in last) / 100],
           "move_over_20d_pct": round(100 * (closes[-1] - closes[0]) / closes[0], 2), "indicators": ind}
    if held > 0 and bought:
        avg = sum(u * p for u, p in bought) / sum(u for u, _ in bought) / 100
        out["learner_position"] = {"units": held, "average_buy_usd": round(avg, 2), "unrealized_pnl_usd": round((out["price_usd"] - avg) * held, 2)}
    return out


def market(message, path):
    stage = g.user["stage"]
    data = overview_data(stage)
    return {"session": MARKET_STAGES[stage], "instruments_asked_about": [instrument(s) for s in mentioned(message, path)],
            "top_gainers": [(a.symbol, round(c, 2)) for a, c in data["gainers"][:3]],
            "top_losers": [(a.symbol, round(c, 2)) for a, c in data["losers"][:3]],
            "sectors_pct": [(n, round(c, 2)) for n, c in data["sectors"][:5]],
            "headlines": [n["text"] for n in data["news"][:4]]}


def instruments():
    """One row per tradable instrument so questions like 'which tech stocks are up' have something to read."""
    stage = g.user["stage"]
    return [[a.symbol, a.kind, a.sector or "-", a.price(stage) / 100, round(session_change(a, stage), 1)]
            for a in ASSETS.values() if a.listed(stage)]


def money(cents):
    return round(cents / 100, 2)


def account():
    """The signed-in learner's own activity: trades, open orders, P&L, watchlist, alerts, goals, lessons and more."""
    from .derivs import MULTIPLIER, quote  # noqa: PLC0415
    from .goals import evaluate  # noqa: PLC0415

    db, uid, stage = get_db(), g.user["id"], g.user["stage"]
    q = lambda sql, *a: db.execute(sql, (uid, *a)).fetchall()  # noqa: E731
    realized = db.execute("SELECT COALESCE(SUM(m.proceeds - m.cost), 0) FROM spot_lot_matches m JOIN trades t ON t.id = m.sell_id WHERE t.user_id = ?", (uid,)).fetchone()[0]
    snaps = q("SELECT cash + marked_holdings AS v FROM spot_equity_snapshots WHERE user_id = ? ORDER BY id")
    values = [r["v"] for r in snaps]
    holdings = []
    for r in q("SELECT symbol, units FROM positions WHERE user_id = ? AND units > 0"):
        asset, buys = ASSETS[r["symbol"]], [(t["units"], t["price"]) for t in q("SELECT units, price FROM trades WHERE user_id = ? AND symbol = ? AND side = 'buy'", r["symbol"])]
        avg = sum(u * p for u, p in buys) / sum(u for u, _ in buys) if buys else 0
        price = asset.price(stage)
        holdings.append({"symbol": r["symbol"], "units": r["units"] / 1000, "price": money(price), "average_buy": money(avg),
                         "unrealized_pnl": money((price - avg) * r["units"] / 1000), "weight_pct": None})
    total = sum(h["price"] * h["units"] for h in holdings) or 1
    for h in holdings:
        h["weight_pct"] = round(100 * h["price"] * h["units"] / total, 1)
    goals, passed = evaluate(db, g.user)
    done = {r["slug"]: f'{r["best"]}/{r["total"]}' for r in q("SELECT slug, best, total FROM lesson_progress WHERE user_id = ?")}
    options = [{"underlying": r["underlying"], "type": r["kind"], "strike": money(r["strike"]), "expires_after_session": r["expiry_stage"], "contracts": r["contracts"],
                "bid_per_share": money(quote(ASSETS[r["underlying"]], r["kind"], r["strike"], r["expiry_stage"], stage)[0])} for r in q("SELECT * FROM option_positions WHERE user_id = ?")]
    return {
        "cash_usd": g.user["cash"] / 100, "starting_cash_usd": 10000, "holdings": holdings[:15],
        "realized_pnl_usd": money(realized),
        "portfolio_value_history_usd": [money(v) for v in values[-8:]], "peak_value_usd": money(max(values)) if values else None,
        "recent_trades": [{"symbol": r["symbol"], "side": r["side"], "units": r["units"] / 1000, "price": money(r["price"])}
                          for r in q("SELECT symbol, side, units, price FROM trades WHERE user_id = ? ORDER BY id DESC LIMIT 8")],
        "open_limit_orders": [{"symbol": r["symbol"], "side": r["side"], "units": r["units"] / 1000, "limit": money(r["limit_price"])}
                              for r in q("SELECT * FROM spot_limits WHERE user_id = ? AND status = 'open' LIMIT 8")],
        "watchlist": [r["symbol"] for r in q("SELECT symbol FROM spot_watchlist WHERE user_id = ? ORDER BY position LIMIT 15")],
        "price_alerts": [{"symbol": r["symbol"], "when": r["direction"], "price": money(r["price"]), "status": r["status"]}
                         for r in q("SELECT * FROM price_alerts WHERE user_id = ? ORDER BY id DESC LIMIT 8")],
        "goals": {name: ("done" if ok else "not yet: " + how) for name, how, ok, _ in goals},
        "lessons_passed": f"{passed} of {len(LESSONS)}", "lesson_scores": done,
        "options_held": options,
        "open_shorts": [{"symbol": r["symbol"], "units": r["units"] / 1000, "entry": money(r["entry_price"]), "margin_held": money(r["collateral"])}
                        for r in q("SELECT * FROM short_positions WHERE user_id = ?")],
        "ipo_subscriptions": [{"symbol": r["symbol"], "shares": r["shares"], "status": r["status"], "allocated": r["allocated_shares"]}
                              for r in q("SELECT * FROM ipo_subscriptions WHERE user_id = ?")],
        "upcoming_ipos": [{"symbol": a.symbol, "name": a.name, "offer_usd": money(a.offer), "lists_at_session": MARKET_STAGES[a.listing_stage]}
                          for a in ASSETS.values() if a.is_ipo and a.listing_stage > stage],
        "backtests": [{"symbol": r["symbol"], "result": r["result"][:220]} for r in q(
            "SELECT i.symbol, r.result FROM backtest_runs r JOIN instruments i ON i.id = r.instrument_id WHERE r.user_id = ? ORDER BY r.id DESC LIMIT 2")],
        "journal": [{"title": r["title"][:60], "thesis": r["thesis"][:100], "review": r["review"][:100]}
                    for r in q("SELECT title, thesis, review FROM trading_journal WHERE user_id = ? ORDER BY id DESC LIMIT 3")],
    }


# Pages the tutor may offer as buttons. Navigation only: the learner still presses every trade button themselves.
GO = {"study": "learn.study", "review": "learn.classroom.review", "progress": "learn.skill_progress",
      "studio": "learn.studio", "paper": "real_trading.portfolio", "research": "market_data.research",
      "strategies": "real_labs.strategies", "exercises": "real_labs.exercises", "macro": "real_labs.macro_lab",
      "fundamentals": "real_labs.fundamentals", "markets": "markets", "overview": "insights.overview", "portfolio": "portfolio", "orders": "spot_orders", "options": "derivs.options",
      "shorts": "derivs.shorts", "charts": "derivs.charts", "funding": "derivs.funding", "analytics": "pro.analytics", "alerts": "pro.alerts",
      "leaderboard": "pro.leaderboard", "labs": "labs.index", "journal": "journal.index", "reports": "reports.index", "learn": "learn.index",
      "goals": "goals.index", "glossary": "learn.glossary", "ipo": "ipo.index", "replay": "replay.index", "settings": "account.settings"}


def action(key, label):
    """A validated {label, url} button, or None. `key` is a GO key or 'ticket:SYMBOL'."""
    from flask import url_for  # noqa: PLC0415
    kind, _, symbol = str(key).partition(":")
    if kind == "ticket" and symbol in ASSETS and ASSETS[symbol].listed(g.user["stage"]):
        return {"label": str(label)[:40] or f"Open {symbol}", "url": url_for("ticket", symbol=symbol)}
    if key in GO:
        return {"label": str(label)[:40] or HELP_TITLE.get(key, key.title()), "url": url_for(GO[key])}
    return None


HELP_TITLE = {k: k.title() for k in GO}
