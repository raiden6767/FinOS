"""Private career portfolios, analysis exercises and practice reports."""
import csv
import json
import math
import secrets
import sqlite3
from calendar import monthcalendar
from collections import Counter
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from statistics import fmean, pstdev
from urllib.request import urlopen

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash

from . import tutor
from .ai_context import learner_context
from .academy import HISTORY, INDEX, MISSIONS, load, save, today, weakness, curves, points
from .backup import verify, copy_verified
from .db import get_db
from .indicators import calculate, OVERLAYS
from .lessons import BY_SLUG
from .options import european

workshop = Blueprint("workshop", __name__, url_prefix="/workshop")
PAGES = dict(plan="Study plan", career="Blind portfolios", chart="Technical analysis",
             company="Fundamentals", india="NSE desk", review="Performance",
             quotes="Market data", system="System")
with Path(__file__).with_name("blind.csv").open() as stream:
    SERIES = list(csv.DictReader(stream))
LEVELS = ("Beginner", "Intermediate", "Expert")
GOALS = ("Investing", "Active trading", "Risk control")
MOODS = ("Calm", "Anxious", "Overconfident", "Frustrated")
STYLES = ("Patient", "Momentum", "Defensive")
CAPITAL = (1000000, 2500000, 10000000)
CHECKS = {
    "candles": ("A rally stalls at the same high three times. What would you mark?", "Resistance", "Support", "Sellers have repeatedly absorbed demand near that high."),
    "india": ("Which charge applies only to the purchase in the delivery example?", "Stamp duty", "GST on service charges", "Stamp duty is charged on buy-side turnover."),
    "mind": ("A rule-breaking trade earns money. Should the gain alone change the rule?", "No", "Yes", "A single outcome cannot validate a decision process."),
    "history": ("Which price is still unknown when placing a next-open order?", "Next open", "Previous close", "A gap may take execution far from the last known price."),
    "builder": ("You tuned a parameter on the holdout. What should you use to confirm it?", "Fresh untouched data", "The same holdout", "Repeated selection makes the holdout part of the training process."),
}
TARGETS = {key: count for _, _, key, count in MISSIONS}


def number(key, low, high, default=None):
    raw = request.values.get(key, str(default))
    if not raw.isascii() or not raw.isdigit() or len(raw)>9 or not low<=int(raw)<=high:
        raise ValueError(f"Choose {key} between {low} and {high}.")
    return int(raw)


def new_run(tier):
    return dict(tier=tier, symbol=secrets.choice(["MSFT","IBM","SBUX","AAPL"]),
                start=secrets.randbelow(len(SERIES)-36), step=0, cash=CAPITAL[tier],
                shares=0, orders=[], equity=[CAPITAL[tier]])


def prices(run):
    base = float(SERIES[run["start"]][run["symbol"]])
    return [round(10000*float(r[run["symbol"]])/base)
            for r in SERIES[run["start"]:run["start"]+21+run["step"]]]


def trade(state, slot, action):
    books = state.setdefault("books", {})
    tier = state.get("tier",0)
    if action=="start":
        if slot in books and books[slot]["step"]<15:
            raise ValueError("Finish this run or choose another portfolio.")
        books[slot] = new_run(tier)
        return
    run = books.get(slot)
    if not run or run["step"]>=15 or action not in ("buy","sell","wait"):
        raise ValueError("Start a new run.")
    qty = 0 if action=="wait" else number("shares",1,100000)*(1 if action=="buy" else -1)
    price = prices(run)[-1]
    if run["shares"]+qty<0 or run["cash"]<qty*price:
        raise ValueError("Insufficient cash or shares.")
    if qty:
        run["orders"].append([run["step"]+1,qty,price])
    run["shares"] += qty
    run["cash"] -= qty*price
    run["step"] += 1
    run["equity"].append(run["cash"]+run["shares"]*prices(run)[-1])
    if run["step"]==15:
        peak = 0
        worst = 0
        for v in run["equity"]:
            peak = max(v, peak)
            worst = max(worst, 1-v/peak)
        run["passed"] = len(run["orders"])>=2 and worst<=.05
        if run["passed"] and run["tier"]==tier:
            state["tier"] = min(2,tier+1)


def analysis():
    rows = HISTORY["2016"][:number("bars",35,74,55)]
    bars = calculate([dict(date=r["trade_date"],volume=r["volume"],
                           **{k:r[k+"_cents"] for k in ("open","high","low","close")}) for r in rows])
    high = max(r["high"] for r in bars)
    low = min(r["low"] for r in bars)
    return dict(bars=bars, readings=bars[-1]["indicators"], indicator_overlays=OVERLAYS,
                fib=[(p,round(high-(high-low)*p/100)) for p in (0,23.6,38.2,50,61.8,100)])


def india():
    days, vol = number("days",1,365,30), number("vol",1,150,20)
    spot = INDEX["Nifty 50"][0]
    chain = [(k, european(spot,k,days,.06,0,vol/100,1), european(spot,k,days,.06,0,vol/100,-1))
             for k in range(spot-300,spot+301,100)]
    buy, sell, qty = number("buy",1,100000,1000),number("sell",1,100000,1050),number("qty",1,10000,10)
    intra = request.args.get("mode")=="intraday"
    b,s = buy*qty,sell*qty
    brokerage = sum(min(20,x*.0003) for x in (b,s)) if intra else 0
    exchange = (b+s)*.0000297
    sebi = (b+s)*.000001
    fees = {"Brokerage":brokerage,"STT":s*.00025 if intra else (b+s)*.001,
            "Exchange":exchange,"SEBI":sebi,"GST":.18*(exchange+sebi+brokerage),
            "Stamp duty":b*(.00003 if intra else .00015)}
    # October 2024 teaching calendar. India has no DST.
    day = date(2024,10,number("day",1,31,1))
    minute = number("minute",0,1439,600)
    move = number("move",0,25,0)
    closed = day.weekday()>=5 or day.day==2
    status = "Holiday or weekend" if closed else "Outside regular hours" if not 555<=minute<930 else "Open"
    halt = 0
    if status=="Open":
        if move>=20 or move>=15 and minute>=840:
            status = "Halted for the day"
        elif move>=15:
            halt = 105 if minute<780 else 45
        elif move>=10 and minute<870:
            halt = 45 if minute<780 else 15
        if halt:
            status = f"Halt {halt} minutes, then 15-minute pre-open"
    return dict(chain=chain,fees=fees,net=s-b-sum(fees.values()),status=status,calendar_day=day,
                minute=minute,move=move,days=days,vol=vol,buy=buy,sell=sell,qty=qty,intra=intra)


def performance(state):
    now = today()
    month = request.args.get("month",now.strftime("%Y-%m"))
    try:
        first = date.fromisoformat(month+"-01")
        if not 1900<=first.year<=2100 or first.isoformat()[:7]!=month:
            raise ValueError
    except ValueError:
        raise ValueError("Choose a valid report month.")
    db = get_db()
    uid = g.user["id"]
    counts = {r[0]:r[1] for r in db.execute(
        "SELECT substr(executed_at,1,10),COUNT(*) FROM trades WHERE user_id=? GROUP BY 1",(uid,))}
    realized = {r[0]:r[1] for r in db.execute(
        "SELECT substr(t.executed_at,1,10), SUM(m.proceeds-m.cost) FROM spot_lot_matches m "
        "JOIN trades t ON t.id=m.sell_id WHERE t.user_id=? GROUP BY 1",(uid,))}
    def period(start,end):
        values = [v for d,v in realized.items() if start<=d<=end]
        return dict(fills=sum(v for d,v in counts.items() if start<=d<=end),pnl=sum(values),
                    wins=sum(v>0 for v in values),days=len(values),
                    score=round(fmean(values)/pstdev(values),2) if len(values)>1 and pstdev(values) else None)
    moods = state.get("moods",{})
    habits = []
    for mood in MOODS:
        sample = [realized[d] for d,m in moods.items() if m==mood and d in realized]
        if sample:
            habits.append((round(fmean(sample)),mood,len(sample)))
    return dict(month=month,counts=counts,moods=moods,habits=sorted(habits,reverse=True),
                weeks=monthcalendar(first.year,first.month),monthly=period(month+"-01",month+"-31"),
                weekly=period(str(now-timedelta(days=6)),str(now)))


def public_quote(symbol):
    if symbol not in ("BTC","ETH","SOL"):
        abort(400)
    with urlopen(f"https://api.coinbase.com/v2/prices/{symbol}-USD/spot",timeout=5) as response:
        data=json.loads(response.read(4096))["data"]
    value=float(data["amount"])
    if data["base"]!=symbol or data["currency"]!="USD" or not math.isfinite(value) or value<=0:
        raise ValueError
    return f"{symbol} · USD {value:,.2f}"


def backup_action(action):
    if not g.user["is_admin"] or not check_password_hash(g.user["password_hash"],request.form.get("password","")):
        abort(403)
    path = Path(current_app.config["DATABASE"]).resolve()
    directory = path.parent/"snapshots"
    directory.mkdir(exist_ok=True)
    target = directory/(str(today())+"-"+secrets.token_hex(6)+".sqlite3")
    if action=="backup":
        copy_verified(path,target)
        return "Verified snapshot saved."
    name=request.form.get("file","")
    if not name or name!=Path(name).name or not name.endswith(".sqlite3") or request.form.get("confirm")!="RESTORE":
        raise ValueError("Select a snapshot and type RESTORE.")
    source = directory/name
    if source.is_symlink() or not source.is_file():
        abort(404)
    with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True)) as snapshot:
        snapshot.row_factory=sqlite3.Row
        verify(snapshot)
        copy_verified(path,target)
        snapshot.backup(get_db())
    from flask import session
    session.clear()
    return "Restored. Sign in again. A safety snapshot was saved."


@workshop.route("/<page>",methods=["GET","POST"])
def view(page):
    if page not in PAGES:
        abort(404)
    state,revision=load()
    focus=BY_SLUG[weakness(state)]
    slot=request.args.get("slot","A")
    if slot not in ("A","B","C"):
        abort(404)
    data={}
    ai_status = 200
    answer=None
    try:
        if page=="plan":
            data["checks"] = CHECKS
            data["targets"] = TARGETS
        elif page=="review":
            data=performance(state)
        elif page=="india":
            data=india()
        elif page=="chart":
            data=analysis()
        elif page=="company":
            price=number("price",1,10000,120)
            growth=number("growth",0,15,5)
            data=dict(price=price,growth=growth,fair=sum(8*((1+growth/100)/1.1)**i for i in range(1,6)))
        elif page=="system":
            path=Path(current_app.config["DATABASE"]).resolve().parent/"snapshots"
            data["files"]=sorted(p.name for p in path.glob("*.sqlite3")) if g.user["is_admin"] else []
            from .real_trading import quote_freshness

            db = get_db()
            page_size = db.execute("PRAGMA page_size").fetchone()[0]
            data["storage"] = [
                round(
                    page_size * db.execute("PRAGMA " + key).fetchone()[0] / 1048576, 2
                )
                for key in ("page_count", "freelist_count")
            ]
            data["stale"] = [
                r[0]
                for r in db.execute(
                    "SELECT symbol,last_quote_at FROM real_positions WHERE user_id=?",
                    (g.user["id"],),
                )
                if quote_freshness({"as_of": r[1]})["stale"]
            ]
            data["healthy"]=get_db().execute("PRAGMA quick_check").fetchone()[0]=="ok"
        if request.method=="POST":
            action=request.form.get("action")
            if page=="system" and action in ("backup","restore"):
                message=backup_action(action)
                flash(message,"success")
                return redirect(url_for("login" if action=="restore" else ".view", **({} if action=="restore" else {"page":page})),303)
            if page == "system" and action == "optimize":
                if not g.user["is_admin"]:
                    abort(403)
                get_db().execute("PRAGMA optimize").fetchall()
                flash("SQLite planner maintenance completed.", "success")
                return redirect(request.path, 303)
            if page=="system" and action=="verify":
                verify(get_db())
                answer="Integrity, schema, foreign keys and financial ledger verified."
            elif page=="quotes":
                try:
                    answer=public_quote(request.form.get("symbol"))
                except (ValueError,OSError,KeyError,TypeError):
                    answer="Provider unavailable. No quote was substituted."
            elif action in ("ai","roadmap") and page in ("plan","chart","review"):
                context=dict(level=state.get("level","Beginner"),goal=state.get("goal","Investing"),topic=focus[1],
                             **learner_context())
                if page=="chart":
                    context.update(last_10_bars_cents=data["bars"][-10:], indicator_readings=data["readings"],
                                   fibonacci_levels=data["fib"], sessions=len(data["bars"]),
                                   latest_date=data["bars"][-1]["date"])
                if page=="review":
                    context.update(week_cents=data["weekly"], month_cents=data["monthly"],
                                   habits_cents=data["habits"], moods=data["moods"])
                task={"plan":"Generate a fictional market shock and a decision exercise with worked consequences.",
                      "chart":"Explain this chart and indicators, with uncertainty and no recommendations.",
                      "review":"Explain this seven-day performance and propose one study exercise."}[page]
                if page=="plan":
                    context.update(minutes=state.get("minutes",20), day=str(today()),
                                   correct_and_missed=state.get("scores",{}).get(focus[0],[0,0]),
                                   learning_style=state.get("style"), profile=state.get("profile",{}),
                                   milestones={key:len(value) for key,value in state.get("achievements",{}).items()},
                                   skills=state.get("skills",{}))
                    if action=="roadmap":
                        task="Build a practical timed study plan for today. Adapt to the recorded mistakes, goal, difficulty and time available."
                answer=tutor.explain_with_tools(task,context)
            else:
                if request.form.get("revision")!=str(revision):
                    abort(409,"Refresh before saving.")
                if page=="career":
                    trade(state,slot,action)
                elif page=="review":
                    stamp=request.form.get("stamp","")
                    if stamp not in data["counts"] or request.form.get("mood") not in MOODS:
                        raise ValueError("Select a day with trades and a mood.")
                    state.setdefault("moods",{})[stamp]=request.form["mood"]
                elif page=="plan" and action=="check":
                    key=request.form.get("key")
                    if key not in CHECKS or points(state,key)<TARGETS[key]:
                        abort(403)
                    correct=request.form.get("answer")==CHECKS[key][1]
                    if correct:
                        state.setdefault("skills",{})[key]=True
                    flash(("Mastered. " if correct else "Try again. ")+CHECKS[key][3],
                          "success" if correct else "error")
                elif page=="plan":
                    for field,choices in [("level",LEVELS),("goal",GOALS)]:
                        if request.form.get(field) not in choices:
                            abort(400)
                        state[field]=request.form[field]
                    state["minutes"]=number("minutes",5,90)
                    state["profile"]={k:number(k,0,2) for k in ("entry","drawdown","horizon")}
                    state["style"]=STYLES[Counter(state["profile"].values()).most_common(1)[0][0]]
                else:
                    abort(400)
                save(state,revision)
                return redirect(url_for(".view",page=page,slot=slot) if page=="career" else request.path,303)
    except tutor.TutorUnavailable as exc:
        answer, ai_status = exc.reason, exc.status
    except (sqlite3.Error,OSError):
        abort(409,"Database operation failed. Check file permissions and snapshot integrity.")
    except ValueError as exc:
        if request.method=="GET":
            abort(400,str(exc))
        flash(str(exc),"error")
        return redirect(request.path,303)
    run=state.get("books",{}).get(slot)
    if page=="career" and run:
        path=prices(run)
        data.update(run=run,price=path[-1],capital=CAPITAL[run["tier"]],
                    chart=curves({"Hidden asset":[v/path[20]*100-100 for v in path[20:]],
                                  "Portfolio":[v/CAPITAL[run["tier"]]*100-100 for v in run["equity"]]}) if run["step"] else None,
                    bars=[dict(date=f"Bar {i+1}",close=v) for i,v in enumerate(path)],
                    reveal=SERIES[run["start"]+20]["Date"] if run["step"]==15 else None)
    return render_template("workshop.html",page=page,pages=PAGES,state=state,revision=revision,focus=focus,
                           slot=slot,levels=LEVELS,goals=GOALS,capital_levels=CAPITAL,mood_options=MOODS,
                           available=tutor.enabled(),answer=answer,day=today(),**data), ai_status
