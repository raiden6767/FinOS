"""Single-learner practice tracks and isolated, integer-money market simulations."""
import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from random import Random

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import tutor
from .ai_context import learner_context, lesson_brief
from .backtest import START_CASH, run_rules
from .db import get_db
from .lessons import BY_SLUG
from .strategy_rules import INDICATORS, OPERATORS, Rules
from .studio import CARDS

academy = Blueprint("academy", __name__, url_prefix="/academy")

# Pattern name, price context, OHLC sequence, interpretation
PATTERNS = [
    ("Hammer", "After a decline", [(110,112,104,106),(106,108,99,100),(100,104,87,103)],
     "Buyers recovered most of a deep drop. The long lower wick is at least twice the body. Look for confirmation before assuming a reversal."),
    ("Shooting star", "After a rally", [(92,101,91,99),(99,108,98,106),(106,120,102,103)],
     "The long upper wick records a failed push higher. Its position after an advance distinguishes it from an inverted hammer."),
    ("Doji", "After a rally", [(92,101,91,99),(99,108,98,106),(106,113,99,106)],
     "The last open and close coincide. Buyers and sellers moved the price but neither kept an advantage."),
    ("Bullish engulfing", "After a decline", [(115,117,108,109),(109,110,100,102),(100,115,99,112)],
     "The last rising body surrounds the prior falling body. Compare opens and closes rather than wick lengths."),
    ("Bearish engulfing", "After a rally", [(90,100,89,98),(98,107,97,106),(108,110,91,94)],
     "The last falling body covers the preceding rising body. Sellers erased the previous session’s gain."),
    ("Marubozu", "During an advance", [(92,99,89,96),(96,104,94,101),(101,117,101,117)],
     "The final bar opened at its low and closed at its high. Both wicks are absent. A strong session does not guarantee continuation."),
]
# Scenario, starting exposure, next price, disciplined choice first, alternatives.
MIND = [
    ("A viral tip", "A stock jumped from ₹80 to ₹100. Your plan limits exposure to ₹1,000. You hold no shares.", 0, 84,
     [("Buy 10 within the limit",10),("Chase with 50",50),("Go all in with 100",100)],
     "Fear of missing out can turn a small trade into a portfolio-sized bet. Respect the limit even when others report gains."),
    ("A frightening headline", "You hold 30 shares at ₹100. Your written rule says hold until ₹90 unless earnings change. Today’s rumor is unverified.", 30, 108,
     [("Follow the plan",30),("Panic sell everything",0),("Double on the rumor",60)],
     "An unverified headline did not meet the exit rule. If verified facts change the thesis, reassess it."),
    ("A losing streak", "Your two-loss daily limit has been reached. A new setup appears at ₹100. Your plan requires a break.", 0, 112,
     [("Stop for today",0),("Trade 20 to win it back",20),("Risk 80 shares",80)],
     "Even a profitable revenge trade breaks the rule. Evaluate the decision using what you knew at entry."),
    ("Moving the stop", "You own 40 shares. Price has just hit your planned ₹100 exit. Assume an immediate fill at ₹100.", 40, 89,
     [("Exit as planned",0),("Keep all 40",40),("Average down to 80",80)],
     "Moving the stop to avoid realizing a loss increases exposure. In real markets stops may fill below their trigger."),
]
EVENTS = {"2015": ("August sell-off", "2015-08-19", "2015-08-24"),
          "2016": ("Brexit referendum", "2016-06-22", "2016-06-24")}
with Path(__file__).with_name("apple_events.csv").open() as source:
    HISTORY = {k: [] for k in EVENTS}
    for row in csv.DictReader(source):
        day = row.pop("trade_date")
        HISTORY[day[:4]].append(dict(trade_date=day, batch_id=0, **{k:int(v) for k,v in row.items()}))

# Synthetic INR teaching paths. Indices are comparison series, never tradable.
INDIA = {
    "NSE · RELIANCE": [1400,1425,1380,1340,1395,1440,1455,1438,1480,1460,1495,1510],
    "NSE · INFY": [1580,1550,1570,1490,1535,1610,1625,1600,1620,1590,1615,1640],
    "BSE · TCS": [3500,3560,3480,3410,3515,3490,3475,3520,3580,3530,3620,3650],
    "BSE · HDFCBANK": [950,944,930,945,966,951,960,974,990,964,972,985],
}
INDEX = {"Nifty 50": [24000,24100,23700,23400,23800,24200,24300,24200,24450,24300,24500,24700],
         "Sensex": [79000,79200,78100,77400,78700,79400,79600,79800,80400,79900,80700,81200]}
MISSIONS = [
    ("Beginner", "Identify three different candle patterns", "candles", 3),
    ("Apprentice", "Complete a buy and sale in the INR simulator", "india", 1),
    ("Intermediate", "Follow the plan in three distinct pressure scenarios", "mind", 3),
    ("Advanced", "Finish a historical event with at least one fill", "history", 1),
    ("Professional", "Test a rule that executes in both periods", "builder", 1),
]
DEFAULTS = dict(entry_indicator="sma_gap", entry_operator="gte", entry_threshold="0",
                exit_indicator="sma_gap", exit_operator="lte", exit_threshold="-1",
                allocation="60", stop="5", event="2015")


def today():
    return datetime.now(timezone.utc).date()


def load():
    row = get_db().execute("SELECT * FROM academy_state WHERE user_id=?", (g.user["id"],)).fetchone()
    return (json.loads(row["payload"]), row["revision"]) if row else ({}, 0)


def save(state, revision):
    db = get_db()
    with db:
        db.execute("INSERT OR IGNORE INTO academy_state(user_id) VALUES (?)", (g.user["id"],))
        if not db.execute("UPDATE academy_state SET payload=?, revision=revision+1 WHERE user_id=? AND revision=?",
                          (json.dumps(state), g.user["id"], revision)).rowcount:
            abort(409, "Progress changed in another tab. Reload the exercise.")


def weakness(state):
    scores = state.get("scores", {})
    priorities = [(misses - hits, slug) for slug, (hits, misses) in scores.items() if misses > hits]
    for r in get_db().execute("SELECT slug FROM lesson_progress WHERE user_id=? AND best*10<total*7",
                              (g.user["id"],)):
        if r["slug"] in BY_SLUG:
            priorities.append((1, r["slug"]))
    return max(priorities, default=(0,"risk"))[1]


def points(state, key):
    return len(state.get("achievements", {}).get(key, []))


def award(state, key, item):
    won = state.setdefault("achievements", {}).setdefault(key, [])
    if item not in won:
        won.append(item)


def wallet(state, key):
    return state.setdefault(key, dict(step=0, cash=10000000, positions={}, fills=[]))


def advance(book, symbol, action, raw, price, label):
    amount = 0
    if action != "wait":
        if action not in ("buy","sell") or not raw.isascii() or not raw.isdigit() or len(raw)>6 or not int(raw):
            raise ValueError("Enter a positive whole-share quantity.")
        amount = int(raw) * (1 if action=="buy" else -1)
        held = book["positions"].get(symbol,0)
        if held+amount < 0 or amount*price > book["cash"]:
            raise ValueError("Insufficient shares or cash at the next fill price. Reduce the quantity.")
        book["cash"] -= amount*price
        book["positions"][symbol] = held+amount
        book["fills"].append([label,symbol,amount,price])
    book["step"] += 1


def simulate(state, page, event, form):
    key = "india" if page=="india" else event
    book = wallet(state,key)
    action = form.get("action")
    if action=="reset":
        del state[key]
        return "Practice wallet restarted. Earned campaign milestones remain."
    if page=="india":
        symbol = form.get("symbol")
        step = book["step"]
        if symbol not in INDIA or step >= 11:
            raise ValueError("Choose a listed stock or restart the completed path.")
        advance(book,symbol,action,form.get("qty",""),INDIA[symbol][step]*100,step+1)
        if action=="sell":
            award(state,page,"roundtrip")
    else:
        bars = HISTORY[event]
        first = next(i for i,r in enumerate(bars) if r["trade_date"]==EVENTS[event][1])
        idx = first + book["step"] + 1
        if idx >= len(bars):
            raise ValueError("Restart to replay this event.")
        bar = bars[idx]
        advance(book,"AAPL",action,form.get("qty",""),bar["open_cents"],bar["trade_date"])
        if idx==len(bars)-1 and book["fills"]:
            award(state,page,event)
    return "Session advanced." if action=="wait" else "Order filled. Check your trade log below."


def question(state, page, day):
    if page == "daily":
        # Cycle through the full question bank, one shared UTC boundary.
        idx = day.toordinal() % len(CARDS)
        topic, prompt, correct, other, why, slug = CARDS[idx]
        return idx, topic, prompt, [correct, other], why, slug
    if page == "candles":
        idx = state.get("candles_step", 0) % len(PATTERNS)
        name, context, _, why = PATTERNS[idx]
        return idx, context, "Which pattern ends this sequence?", [name]+[p[0] for p in PATTERNS if p[0]!=name], why, "orders"
    idx = state.get("mind_step", 0) % len(MIND)
    title, prompt, _, _, choices, why = MIND[idx]
    return idx, title, prompt, [c[0] for c in choices], why, "behavioral-biases"


def grade(state, page, day, form):
    idx, title, prompt, choices, why, slug = question(state,page,day)
    if form.get("day") != day.isoformat():
        raise ValueError("The UTC day changed. Refresh for today's challenge.")
    choice = form.get("choice")
    if choice not in choices:
        raise ValueError("Select one of the available answers.")
    correct = choice == choices[0]
    if page=="daily":
        if state.get("last")==day.isoformat():
            raise ValueError("Today's challenge is already complete.")
        if correct:
            protected = state.get("shield") and state.get("last") == (day-timedelta(days=2)).isoformat()
            state["streak"] = current_streak(state,day)+1
            if protected:
                state["shield"] = False
            elif state["streak"] % 5 == 0:
                state["shield"] = True
            state["last"] = day.isoformat()
            state["days"] = state.get("days",0)+1
    else:
        state[page+"_step"] = state.get(page+"_step",0)+1
        if correct:
            award(state,page,idx)
    scores = state.setdefault("scores",{}).setdefault(slug,[0,0])
    scores[0 if correct else 1] += 1
    if page=="mind":
        _, _, held, close, actions, _ = MIND[idx]
        count = dict(actions)[choice]
        why += (f" You moved from {held} to {count} shares. Next price ₹{close}. "
                f"Your change ₹{count*(close-100):+,}. Planned change ₹{actions[0][1]*(close-100):+,}.")
    if page == "daily":
        state["daily_date"] = day.isoformat()
    state["feedback_"+page] = [title,choice,choices[0],why,correct,idx]
    return "Correct." if correct else "Review the explanation."


def current_streak(state, day):
    if state.get("shield") and state.get("last") == (day-timedelta(days=2)).isoformat():
        return state.get("streak",0)
    return state.get("streak",0) if state.get("last") in (day.isoformat(),(day-timedelta(days=1)).isoformat()) else 0


def curves(series):
    """Plot comparable percentage changes on one axis with a visible zero."""
    low = min(-0.5, *(min(path) for path in series.values()))
    high = max(0.5, *(max(path) for path in series.values()))

    def y(point):
        return round(10 + 124 * (high - point) / (high - low), 2)

    lines = []
    for name, path in series.items():
        coords = " ".join(f"{10 + i*580/(len(path)-1):.2f},{y(v)}" for i, v in enumerate(path))
        lines.append((name, coords, path[-1]))
    return dict(lines=lines, zero=y(0), low=low, high=high)


def compare_rules(event, values):
    bars = HISTORY[event]
    result = run_rules(bars, Rules.parse(values), 252)
    offset = 0
    for key in ("training", "holdout"):
        run = result[key]
        n = len(run["equity"])
        shares, spare = divmod(START_CASH, bars[offset]["open_cents"])
        run["chart"] = curves({
            "Strategy": [0]+[100*(r["close"]/START_CASH-1) for r in run["equity"]],
            "Buy and hold": [0]+[100*((shares*r["close_cents"]+spare)/START_CASH-1)
                                  for r in bars[offset:offset+n]],
        })
        offset += n
    return result


def market_view(state,page,event):
    india = page=="india"
    book = wallet(state,"india" if india else event)
    step = book["step"]
    values = {}
    if india:
        prices = {symbol:path[step]*100 for symbol,path in INDIA.items()}
        if step:
            values["chart"] = curves({s:[100*(v/path[0]-1) for v in path[:step+1]]
                                      for s,path in INDEX.items()})
        values.update(indices={s:(p[step],p[step]/p[0]-1) for s,p in INDEX.items()},
                      end=step==11, label=f"Session {step+1} of 12")
    else:
        history = HISTORY[event]
        first = next(i for i,r in enumerate(history) if r["trade_date"]==EVENTS[event][1])
        shown = history[:first+step+1]
        bars = [dict(date=r["trade_date"],volume=r["volume"],
                     **{k:r[k+"_cents"] for k in ("open","high","low","close")}) for r in shown]
        prices = {"AAPL":bars[-1]["close"]}
        values.update(bars=bars, label=bars[-1]["date"], end=len(shown)==len(history),
                      benchmark=bars[-1]["close"]/bars[first]["close"]-1,
                      revealed=bars[-1]["date"]>=EVENTS[event][2])
    equity = book["cash"]+sum(prices[s]*n for s,n in book["positions"].items())
    return dict(values,book=book,prices=prices,equity=equity,currency="₹" if india else "$")


@academy.route("/<page>",methods=["GET","POST"])
def play(page):
    if page not in ("campaign","daily","candles","mind","builder","india","history","mentor"):
        abort(404)
    state, revision = load()
    day = today()
    event = request.args.get("event","2015")
    if event not in EVENTS:
        abort(404)
    focus = weakness(state)
    ai_status = 200
    answer = None
    if request.method=="POST":
        form = request.form
        if form.get("revision") != str(revision):
            abort(409,"Progress changed. Reload the exercise before continuing.")
        if page=="mentor":
            context = dict(topic=BY_SLUG[focus][1], correct_and_missed=state.get("scores",{}).get(focus,[0,0]),
                           focus_lesson=lesson_brief(focus), **learner_context())
            try:
                answer = tutor.explain_with_tools("Coach this weakness with one example and a new practice question. "
                                       "The counts are correct attempts followed by mistakes.",context)
            except tutor.TutorUnavailable as exc:
                answer, ai_status = exc.reason, exc.status
        else:
            try:
                if page in ("india","history"):
                    message = simulate(state,page,event,form)
                elif page in ("daily","candles","mind"):
                    message = grade(state,page,day,form)
                elif page=="builder":
                    rules = Rules.parse(form)
                    report = run_rules(HISTORY[event],rules,252)
                    state["rules"] = {key:form[key] for key in DEFAULTS if key!="event"}
                    state["rules"]["event"] = event
                    if report["training"]["trades"] and report["holdout"]["trades"]:
                        award(state,page,event)
                    message = "Rule saved and tested."
                else:
                    abort(405)
                save(state,revision)
                flash(message,"success")
            except ValueError as exc:
                flash(str(exc),"error")
            return redirect(url_for(".play", page=page, event=event if page in ("history", "builder") else None), 303)
    data = {}
    if page in ("candles","mind","daily"):
        idx, title, prompt, choices, why, slug = question(state,page,day)
        Random(f"{revision}-{day}-{idx}").shuffle(choices)
        data.update(title=title,prompt=prompt,choices=choices,feedback=state.get("feedback_"+page))
        if page=="daily" and state.get("daily_date") != day.isoformat():
            data["feedback"] = None
        if page=="candles":
            data.update(pattern=PATTERNS[idx][2],patterns=PATTERNS)
    elif page in ("history","india"):
        data.update(market_view(state,page,event))
    elif page=="builder":
        values = state.get("rules",DEFAULTS)
        data.update(values=values,indicators=INDICATORS,operators=OPERATORS,
                    report=compare_rules(event, values))
    elif page=="mentor":
        practice = [card for card in CARDS if card[5]==focus]
        data.update(example=practice[0] if practice else None,available=tutor.enabled(),answer=answer)
    milestones = [(level, goal, key, target, points(state,key)) for level,goal,key,target in MISSIONS]
    return render_template("academy.html",page=page,state=state,revision=revision,focus=BY_SLUG[focus],
                           day=day.isoformat(),streak=current_streak(state,day),events=EVENTS,event=event,
                           missions=milestones,level=sum(n>=target for _,_,_,target,n in milestones),**data), ai_status
