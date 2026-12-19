"""Lessons with quizzes and per-user progress."""

from flask import Blueprint, abort, g, redirect, render_template, request, url_for, session

from . import tutor, teaching
from .handbook import DESK, EXAMPLES, EXTRA
from .concepts import CONCEPTS
from .ai_context import learner_context, lesson_brief
from .studio import CARDS, review
from .content import ASSETS as MARKET
from .market_series import daily_bars
from secrets import SystemRandom, token_hex
from .classroom import classroom
from .academy import academy, load as academy_state
from .workshop import workshop
from .spaced_review import remember_miss
from .db import get_db
from .learning_exercises import COMPANIES, LAB_CASH, LAB_LIMIT, LAB_QUOTES, company_metrics, lab_fill, record_skill
from .lessons import BY_SLUG, COURSE_ORDER, COURSE_TRACKS, LESSONS
from .portfolio_challenge import (
    ASSETS, BENCHMARK, CHALLENGES, STARTING_CENTS, allocation_result, parse_weights, recovery_result,
)
from .practice import SCENARIOS
from .school import school

learn = Blueprint("learn", __name__, url_prefix="/learn")
learn.register_blueprint(classroom)
learn.register_blueprint(academy)
learn.register_blueprint(workshop)
learn.register_blueprint(school)


@learn.before_request
def require_account():
    if g.user is None:
        return redirect(url_for("login"))


def progress(user_id):
    return {r["slug"]: r for r in get_db().execute("SELECT * FROM lesson_progress WHERE user_id = ?", (user_id,))}


USED = [  # (lesson, reason, SQL that returns a row when the user has used the feature)
    ("shorts", "you opened a short", "SELECT 1 FROM short_positions WHERE user_id = ?"),
    ("options", "you hold options", "SELECT 1 FROM option_positions WHERE user_id = ?"),
    ("spreads", "you opened a spread", "SELECT 1 FROM option_spreads WHERE user_id = ?"),
    ("ipos", "you subscribed to an IPO", "SELECT 1 FROM ipo_subscriptions WHERE user_id = ?"),
    ("alerts", "you set an alert", "SELECT 1 FROM price_alerts WHERE user_id = ?"),
    ("journal", "you wrote a journal entry", "SELECT 1 FROM trading_journal WHERE user_id = ?"),
    ("backtests", "you ran a backtest", "SELECT 1 FROM backtest_runs WHERE user_id = ?"),
    ("orders", "you placed an order", "SELECT 1 FROM trades WHERE user_id = ?"),
]


def lesson_passed(row):
    return row is not None and row["total"] > 0 and row["best"] * 100 >= row["total"] * 70


def recommended(user_id, done):
    """Lessons for features you have already used and not yet passed, then the first lesson not passed."""
    connection = get_db()
    passed = {s for s, r in done.items() if lesson_passed(r)}
    picks = [(slug, f"Because {why}") for slug, why, sql in USED if slug not in passed and connection.execute(sql, (user_id,)).fetchone()]
    first = next((slug for slug in COURSE_ORDER if slug not in passed), None)
    if first and first not in {p[0] for p in picks}:
        picks.append((first, "Next in the course"))
    return [(BY_SLUG[slug], why) for slug, why in picks[:3]]


@learn.get("/")
def index():
    done = progress(g.user["id"])
    passed_slugs = {slug for slug in COURSE_ORDER if lesson_passed(done.get(slug))}
    next_slug = next((slug for slug in COURSE_ORDER if slug not in passed_slugs), None)
    tracks = [(title, [BY_SLUG[slug] for slug in slugs]) for title, slugs in COURSE_TRACKS]
    from .practice_hub import ranks
    stats = ranks()
    focus = next((t for t in stats if t["status"] == "Review"), None)
    state, _ = academy_state()
    if not focus:
        # Prioritize practice mistakes until the learner passes a check on that topic.
        scores = state.get("scores", {})
        for topic in stats:
            hits, misses = scores.get(topic["slug"], (0, 0))
            if misses > hits and not topic["count"]:
                focus = dict(topic, status="Review")
                break
    if not focus:
        focus = next((t for slug in COURSE_ORDER for t in stats if t["slug"] == slug and t["status"] == "New"), stats[0])
    from .fieldwork import plan
    return render_template("learn.html", **plan(), focus=focus, example=EXAMPLES[focus["slug"]],
                           next_lesson=BY_SLUG.get(next_slug), show_lessons=request.args.get("view") == "all",
                           term_count=len(handbook()), lessons=LESSONS, tracks=tracks, done=done,
                           passed=len(passed_slugs), picks=recommended(g.user["id"], done))


@learn.route("/fieldwork",methods=["GET","POST"])
def fieldwork():
    from .fieldwork import path
    return path()


@learn.post("/remove-lesson")
def remove_lesson():
    key=request.form.get("key","")
    if not key.startswith("chat-lesson/"):abort(400)
    with get_db() as db:
        if not db.execute("DELETE FROM learning_lab WHERE user_id=? AND page=? AND version=? AND json_extract(payload,'$.generated.title') IS NOT NULL",(g.user["id"],key,request.form.get("version",type=int))).rowcount:abort(409)
    return redirect(url_for(".index"),303)


@learn.route("/<slug>", methods=["GET", "POST"])
def lesson(slug):
    item = BY_SLUG.get(slug)
    if item is None:
        abort(404)
    quiz, result = item[8], None
    if request.method == "POST":
        from flask import flash
        from . import progression

        picks = [request.form.get(f"q{i}", "") for i in range(len(quiz))]
        marks = [p == str(q[2]) for p, q in zip(picks, quiz)]
        score = sum(marks)
        with get_db() as connection:
            connection.execute(
                "INSERT INTO lesson_progress (user_id, slug, best, total) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(user_id, slug) DO UPDATE SET best = MAX(best, excluded.best), "
                "total = excluded.total, attempts = attempts + 1, updated_at = CURRENT_TIMESTAMP",
                (g.user["id"], slug, score, len(quiz)))
            from .practice_hub import record
            record(connection,"lesson",slug,score,len(quiz),token_hex(16))
            for index, (pick, correct, question) in enumerate(zip(picks, marks, quiz)):
                if not correct and pick in {str(i) for i in range(len(question[1]))}:
                    remember_miss(connection, g.user["id"], f"lesson/{slug}/{index}")
        for unlocked in progression.evaluate_capabilities(g.user["id"]):
            flash(progression.CAPABILITIES[unlocked]["unlock_message"], "success")
        result = {"score": score, "total": len(quiz), "marks": marks, "picks": picks}
    done = progress(g.user["id"])
    passed_quiz = result is not None and lesson_passed({"best": result["score"], "total": result["total"]})
    next_slug = next((s for s in COURSE_ORDER if not lesson_passed(done.get(s))), None) if passed_quiz else None
    real_topics = {
        "investment-basics": "inflation", "pnl": "compound-interest", "company-analysis": "valuation",
        "risk": "corrections", "diversification": "diversification", "options": "volatility",
        "shorts": "bonds", "orders": "volatility", "portfolio-review": "dividends", "alerts": "news-events",
    }
    return render_template("lesson.html", example=EXAMPLES[slug], item=item, result=result, passed_quiz=passed_quiz, next_lesson=BY_SLUG.get(next_slug),
                           note=get_db().execute("SELECT * FROM study_notes WHERE slug=?", (slug,)).fetchone(),
                           best=done.get(slug), real_topic=real_topics.get(slug))


@learn.get("/practice")
def practice_index():
    return render_template("practice.html", scenarios=SCENARIOS)


@learn.route("/practice/<slug>", methods=["GET", "POST"])
def practice_scenario(slug):
    scenario = SCENARIOS.get(slug)
    if scenario is None:
        abort(404)
    selected = None
    if request.method == "POST":
        choices = {str(index): index for index in range(len(scenario["choices"]))}
        selected = choices.get(request.form.get("choice"))
        if selected is None:
            abort(400)
        correct = selected == scenario["answer"]
        with get_db() as connection:
            if not correct:
                remember_miss(connection, g.user["id"], f"practice/{slug}")
            record_skill(connection, g.user["id"], f"practice/{slug}", correct)
    return render_template("practice.html", scenario=scenario, selected=selected)


@learn.get("/progress")
def skill_progress():
    from .learning_report import snapshot
    activities = [
        (f"practice/{slug}", item["title"], url_for("learn.practice_scenario", slug=slug))
        for slug, item in SCENARIOS.items()
    ] + [
        ("analyst-desk", "Read a market terminal", url_for("learn.desk")),
        ("studio-exam", "Personal practice exam", url_for("learn.studio") + "#exam"),
        ("trading-lab", "Predict and explain a trade", url_for("learn.trading_lab")),
        ("company-comparison", "Compare company financials", url_for("learn.company_comparison")),
        *[(f"downturn/{goal}", item["title"] + " in a downturn",
           url_for("learn.portfolio_challenge", goal=goal)) for goal, item in CHALLENGES.items()],
        *[(f"recovery/{goal}", item["title"] + " through a recovery",
           url_for("learn.portfolio_challenge", goal=goal)) for goal, item in CHALLENGES.items()],
    ]
    try:
        from .real_labs import TOPICS  # noqa: PLC0415
        activities.extend(
            (f"real-lesson:{slug}", f"Real-data lesson: {title}", url_for("real_labs.lesson_topic", slug=slug))
            for slug, title, *_rest in TOPICS
        )
        activities.extend([
            ("real-lab:strategies", "Real-data strategy laboratory", url_for("real_labs.strategies")),
            ("real-lab:macro", "Macroeconomic laboratory", url_for("real_labs.macro_lab")),
            ("real-lab:fundamentals", "Fundamental analysis laboratory", url_for("real_labs.fundamentals")),
            ("real-lab:portfolio", "Portfolio laboratory", url_for("real_labs.portfolio_lab")),
            ("real-lab:india", "Indian markets laboratory", url_for("real_labs.india")),
            ("real-trading", "Real-market paper trading practice", url_for("real_trading.portfolio")),
        ])
        activities.extend(
            (f"real-exercise:{kind}", f"Market exercise: {kind.replace('_', ' ')}", url_for("real_labs.exercises"))
            for kind in ("percent_change", "volatility", "drawdown", "inflation", "valuation", "fx", "orderbook", "daily")
        )
    except Exception:  # noqa: BLE001
        pass
    done = {row["activity"]: row for row in get_db().execute(
        "SELECT activity, attempts, mastered FROM skill_progress WHERE user_id = ?", (g.user["id"],)
    )}
    passed = sum(row["best"] * 100 >= row["total"] * 70 for row in progress(g.user["id"]).values())
    return render_template("skill_progress.html", report=snapshot(), activities=activities, done=done,
                           passed=passed, lesson_count=len(LESSONS))


@learn.route("/trading-lab", methods=["GET", "POST"])
def trading_lab():
    selected = {key: request.form.get(key, "") for key in ("order", "fill", "settlement")}
    result = error = None
    if request.method == "POST":
        sessions = {session for session, _ in LAB_QUOTES}
        if (selected["order"] not in {"market", "limit"}
                or selected["fill"] not in sessions or selected["settlement"] not in sessions):
            error = "Choose an order and predict both the fill session and the settlement session."
        else:
            result = lab_fill(selected["order"])
            result["mastered"] = (selected["order"] == "limit" and selected["fill"] == result["session"]
                                  and selected["settlement"] == result["settlement"])
            record_skill(get_db(), g.user["id"], "trading-lab", result["mastered"])
    return render_template("trading_lab.html", example=EXAMPLES["orders"], selected=selected, result=result, error=error,
                           quotes=LAB_QUOTES, cash=LAB_CASH, limit=LAB_LIMIT), 400 if error else 200


@learn.route("/company-comparison", methods=["GET", "POST"])
def company_comparison():
    fields = {key: request.form.get(key, "") for key in ("preference", "cash_flow", "valuation", "evidence")}
    result = error = None
    if request.method == "POST":
        companies = {"cedar", "harbor"}
        if (any(fields[key] not in companies for key in ("preference", "cash_flow", "valuation"))
                or fields["evidence"] not in {"maturities", "ticker"}):
            error = "Select a company to research and answer all three questions."
        else:
            result = {"cash_flow": fields["cash_flow"] == "harbor",
                      "valuation": fields["valuation"] == "harbor",
                      "evidence": fields["evidence"] == "maturities"}
            record_skill(get_db(), g.user["id"], "company-comparison", all(result.values()))
    return render_template("company_comparison.html", companies=COMPANIES,
                           metrics=[company_metrics(company) for company in COMPANIES] if result else None,
                           fields=fields, result=result, error=error), 400 if error else 200


@learn.route("/tutor", methods=["GET", "POST"])
def ask_tutor():
    fields = request.form if request.method == "POST" else request.args
    topic = fields.get("lesson", "")
    item = BY_SLUG.get(topic)
    if topic and item is None:
        abort(404)
    question = request.form.get("question", "").strip()
    if request.method == "GET" and item and request.args.get("coach"):
        question = "Teach me this with a small example. Explain the words first, then guide me through one practice decision and ask me to predict what happens."
    if request.method == "GET" and not topic and request.args.get("term"):
        term = request.args["term"][:100]
        if term in dict(handbook()):
            question = f"Explain {term} to a beginner with one everyday example. Then ask me a practice question."
    answer = error = None
    status = 200
    available = tutor.enabled()
    if request.method == "POST":
        if not available:
            error, status = "Configure a model provider to use the AI tutor.", 503
        elif not 1 <= len(question) <= tutor.MAX_QUESTION_LENGTH:
            error, status = f"Enter a question up to {tutor.MAX_QUESTION_LENGTH} characters.", 400
        else:
            context = {"question": question}
            try:
                from . import attachments
                files = attachments.uploads()
                if files:
                    answer = attachments.explain(question, files, item[1] if item else "")
                else:
                    if item:
                        context.update(teaching.lesson_context(topic, question))
                        context["lesson_level"] = teaching.level_for(topic)
                    answer = tutor.explain_with_tools(
                        "Explain the learner’s question. For New or Review use simple words, small numbers "
                        "and one worked example. For Practice or Secure add a realistic risk or exception. "
                        "When teaching, end with a prediction to check understanding. Keep it under 180 words.", context)
            except tutor.TutorUnavailable as exc:
                error, status = exc.reason, exc.status
    return render_template(
        "tutor.html", available=available, topic=topic, lessons=LESSONS, question=question,
        answer=answer, error=error, max_length=tutor.MAX_QUESTION_LENGTH,
    ), status


@learn.route("/portfolio-challenge", methods=["GET", "POST"])
def portfolio_challenge():
    fields = request.form if request.method == "POST" else request.args
    goal = fields.get("goal", "near-term")
    challenge = CHALLENGES.get(goal)
    if challenge is None:
        abort(400)
    values = {key: request.form.get(key, str(weight)) for (key, _), weight in zip(ASSETS, BENCHMARK)}
    revised = {key: request.form.get(f"revised_{key}", values[key]) for key, _ in ASSETS}
    result = benchmark = error = reflection = ai_answer = ai_error = recovery = None
    ai_enabled = tutor.enabled()
    selected = request.form.get("driver")
    if request.method == "POST":
        weights = parse_weights(values.values())
        if weights is None:
            error = "Enter a whole percentage from 0 to 100 for each asset. The total must be 100%."
        else:
            result = allocation_result(weights, challenge["returns"])
            benchmark = allocation_result(BENCHMARK, challenge["returns"])
            action = request.form.get("action")
            if action == "ai-explain":
                try:
                    challenge_facts = tutor.challenge_context(challenge, result, benchmark, STARTING_CENTS)
                    challenge_facts.update(learner_context())
                    ai_answer = tutor.explain_with_tools("Explain this portfolio challenge result.", challenge_facts)
                except tutor.TutorUnavailable as exc:
                    ai_error, ai_status = exc.reason, exc.status
            elif action == "reflect":
                valid_drivers = {key for key, _ in ASSETS} | {"none"}
                if selected not in valid_drivers:
                    error = "Choose an answer before checking your explanation."
                else:
                    reflection = selected in result["drivers"]
                    record_skill(get_db(), g.user["id"], f"downturn/{goal}", reflection)
            elif action == "recover":
                revised_weights = parse_weights(revised.values())
                if revised_weights is None:
                    error = "Enter three revised whole percentages that total 100%."
                else:
                    recovery = recovery_result(result, benchmark, revised_weights)
                    record_skill(get_db(), g.user["id"], f"recovery/{goal}", True)
    return render_template(
        "portfolio_challenge.html", assets=ASSETS, challenges=CHALLENGES, goal=goal,
        challenge=challenge, values=values, result=result, benchmark=benchmark, error=error,
        starting=STARTING_CENTS, reflection=reflection, selected=selected,
        ai_enabled=ai_enabled, ai_answer=ai_answer, ai_error=ai_error,
        revised=revised, recovery=recovery,
    ), 400 if error else ai_status if ai_error else 200


@learn.route("/desk", methods=["GET", "POST"])
def desk():
    marks = None
    if request.method == "POST":
        answers = [request.form.get(f"choice{i}") for i in range(len(DESK))]
        if any(a not in [str(j) for j in range(len(q[3]))] for a, q in zip(answers, DESK)):
            abort(400)
        marks = [int(a) == q[4] for a, q in zip(answers, DESK)]
        record_skill(get_db(), g.user["id"], "analyst-desk", all(marks))
    return render_template("desk.html", checks=DESK, marks=marks)


def handbook():
    from .help import BASICS, HELP  # noqa: PLC0415
    terms = {}
    for entry in HELP.values():
        for term, meaning in entry[3]:
            terms.setdefault(term, meaning)
    for term, meaning in BASICS:
        terms.setdefault(term, meaning)
    for lesson in LESSONS:
        for term, meaning in lesson[7]:
            if term not in {"Before", "After", "An example", "The idea", "The limits", "Using it",
                            "Using them", "How it works", "Limits", "Why test", "Review"}:
                terms.setdefault(term, meaning)
    for label in ("Audit log", "Best score", "Catalog", "Checkpoint", "CSV", "Delete account",
                  "Getting around", "Glossary", "Goal", "Password", "Recovery code", "Username"):
        terms.pop(label, None)
    terms.update(CONCEPTS)
    terms.update(EXTRA)
    return sorted({key.casefold(): (key, value) for key, value in terms.items()}.values(),
                  key=lambda pair: pair[0].casefold())


@learn.get("/glossary")
def glossary():
    query = request.args.get("q", "").strip()[:100]
    terms = handbook()
    matches = [pair for pair in terms if query.casefold() in " ".join(pair).casefold()]
    return render_template(
        "glossary.html", query=query, count=len(terms), terms=matches,
        flashcards=request.args.get("mode") == "flashcards",
    )


@learn.get("/certificate")
def certificate():
    done = progress(g.user["id"])
    passed = sum(1 for r in done.values() if r["best"] * 100 >= r["total"] * 70)
    if passed < len(LESSONS):
        from flask import flash  # noqa: PLC0415
        flash(f"Pass all {len(LESSONS)} lessons to earn the certificate. You have passed {passed}.", "error")
        return redirect(url_for("learn.index"))
    latest = max(r["updated_at"] for r in done.values())[:10]
    from .learning_report import snapshot
    return render_template("certificate.html", report=snapshot(), date=latest, lessons_total=len(LESSONS))


@learn.route("/studio", methods=["GET", "POST"])
def studio():
    uid = g.user["id"]
    holdings, trades, warnings = review(get_db(), uid, g.user["stage"])
    done = progress(uid)
    weak = sorted((s for s in done if done[s]["best"] * 10 < done[s]["total"] * 7),
                  key=lambda s: done[s]["best"] / done[s]["total"])
    topics = weak + [slug for slug, _ in warnings] + [s for s in COURSE_ORDER if s not in done]
    focus = topics[0] if topics else "portfolio-review"
    rng = SystemRandom()
    results = []
    ai_status = 200
    answer = None
    if request.method == "POST":
        if "coach" in request.form:
            tasks = {
                "portfolio": "Review concentration and explain each open gain or loss.",
                "strategy": "Review repeated mistakes and suggest a testable rule for the next simulation.",
                "quiz": "Generate three practice questions for this topic. Put worked answers at the end.",
            }
            task = request.form["coach"]
            if task not in tasks:
                abort(400)
            context = {"topic": BY_SLUG[focus][1]}
            if task != "quiz":
                context.update(holdings_cents=holdings, recent_fills_cents=[
                    {k: t[k] for k in ("symbol", "side", "fee", "total", "pnl")} for t in trades[:10]])
                brief = lesson_brief(focus)
                context.update(warnings=[message for _slug, message in warnings],
                               practice_focus=brief, **learner_context())
            try:
                answer = tutor.explain_with_tools(tasks[task], context)
            except tutor.TutorUnavailable as exc:
                answer, ai_status = exc.reason, exc.status
        else:
            attempt = session.pop("exam", None)
            if not attempt or request.form.get("attempt") != attempt[0]:
                abort(400, "This practice set expired. Open Personal practice for a new set.")
            for i, idx in enumerate(attempt[1]):
                card = CARDS[idx]
                given = request.form.get(str(i))
                if given not in card[2:4]:
                    abort(400)
                results.append((card, given == card[2]))
            record_skill(get_db(), uid, "studio-exam", sum(ok for _, ok in results) >= 4)
    order = rng.sample(range(len(CARDS)), 5)
    priority = [i for i, c in enumerate(CARDS) if c[5] == focus]
    if priority and priority[0] not in order:
        order[0] = priority[0]
    session["exam"] = token_hex(8), order
    questions = [(CARDS[i][1], rng.sample(CARDS[i][2:4], 2)) for i in order]
    symbol = rng.choice(list(MARKET))
    bars = daily_bars(MARKET[symbol], 0)
    return render_template("studio.html", cards=CARDS, questions=questions, results=results,
                           holdings=holdings, trades=trades, warnings=warnings, focus=BY_SLUG[focus],
                           available=tutor.enabled(), answer=answer, symbol=symbol, bars=bars,
                           passed=sum(r["best"]*10 >= r["total"]*7 for r in done.values()),
                           count=len(LESSONS)), ai_status


@learn.route("/study", methods=["GET", "POST"])
def study():
    """Retrieve authored material locally. Keep practice independent of graded attempts."""
    from .knowledge import words

    query = request.values.get("q", "").strip()[:180]
    terms = words(query)
    picks = recommended(g.user["id"], progress(g.user["id"]))
    definitions = dict(handbook())
    concept = next((name for name in definitions if name.casefold() == query.casefold()), None)
    if concept is None and terms:
        concept = max(definitions, key=lambda name: (len(words(name) & terms), -len(words(name))), default=None)
        if concept and not words(concept) & terms:
            concept = None

    def score(item):
        return 4 * len(words(item[1]) & terms) + len(words(str(item[6:8])) & terms)

    ranked = sorted(LESSONS, key=score, reverse=True)
    matched = [item for item in ranked if score(item)]
    suggested = picks[0][0] if picks else ranked[0]
    item = BY_SLUG.get(request.values.get("topic")) or (matched[0] if matched else suggested)
    sections = sorted(item[7], key=lambda pair: len(words(" ".join(pair)) & terms), reverse=True)
    index = request.values.get("index", 0, type=int) % len(item[8])
    question, choices, correct, why = item[8][index]
    answer = request.form.get("answer", type=int)
    if request.method == "POST":
        if answer not in range(len(choices)):
            abort(400)
        if answer != correct:
            with get_db() as connection:
                remember_miss(connection, g.user["id"], f"lesson/{item[0]}/{index}")
    holdings, trades, warnings = review(get_db(), g.user["id"], g.user["stage"])
    due = get_db().execute("SELECT COUNT(*) FROM review_cards WHERE user_id=? AND due_on<=DATE('now')",
                           (g.user["id"],)).fetchone()[0]
    return render_template("study.html", query=query, due=due, warnings=warnings,
                           last=trades[0] if trades else None, item=item, section=sections[0], matched=matched[:3],
                           concept=concept, definition=definitions.get(concept), question=question, choices=choices,
                           answer=answer, correct=correct, why=why, index=index, picks=picks,
                           note=get_db().execute("SELECT * FROM study_notes WHERE slug=?", (item[0],)).fetchone())


@learn.get("/catalog/search")
def search_catalog():
    """Public teaching material only. No wallet, history or provider requests."""
    from .school import PAGES

    return {
        "pages": [
            *[
                [title, url_for("learn.school.lab", page=k)]
                for k, (title, _) in PAGES.items()
            ],
            *[[item[1], url_for("learn.lesson", slug=item[0])] for item in LESSONS],
            *[
                [name + " · Definition", url_for("learn.glossary", q=name)]
                for name, _ in handbook()
            ],
            *[
                [
                    asset.symbol + " · " + asset.name,
                    url_for("ticket", symbol=asset.symbol),
                ]
                for asset in MARKET.values()
                if asset.listed(g.user["stage"])
            ],
        ],
        "terms": CONCEPTS,
    }


@learn.get("/progress.csv")
def download_progress():
    from .learning_report import download
    return download()
