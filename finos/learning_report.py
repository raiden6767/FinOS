"""Read-only snapshots built from the signed-in learner's existing evidence."""

import csv
from datetime import date, timedelta
from io import StringIO

from flask import Response, g

from .db import get_db
from .lessons import COURSE_ORDER
from .research_course import STAGES
from .school import read, roadmap


def snapshot():
    db = get_db()
    uid = g.user["id"]
    today = date.fromisoformat(db.execute("SELECT date('now')").fetchone()[0])
    ranks = roadmap()
    by_key = {s["slug"]: s for s in ranks}
    course = read("course")[0]
    missed = [
        s
        for ok, s in zip(
            course.get("final", []),
            (
                "investment-basics",
                "company-analysis",
                "company-analysis",
                "orders",
                "risk",
                "diversification",
            ),
        )
        if not ok
    ]
    due = {}
    for day, count in db.execute(
        """SELECT max(due_on,date('now')) AS target,COUNT(*) FROM review_cards
           WHERE user_id=? AND due_on<=date('now','+6 days') GROUP BY target""",
        (uid,),
    ):
        due[day] = count
    queue = list(dict.fromkeys([*missed, *(r["slug"] for r in ranks)]))
    week = []
    for i, slug in enumerate(queue[:7]):
        day = str(today + timedelta(days=i))
        reason = (
            "Missed on final"
            if slug in missed
            else {
                "Review": "Revisit a weak result",
                "New": "First lesson",
                "Practice": "Build consistency",
                "Secure": "Check retention",
            }[by_key[slug]["status"]]
        )
        week.append(
            {
                "day": day,
                "due": due.get(day, 0),
                "skill": by_key[slug],
                "reason": reason,
            }
        )
    return {
        "week": week,
        "groups": STAGES,
        "skills": by_key,
        "secure": sum(t["status"] == "Secure" for t in ranks),
        "final": course.get("final"),
        "research": sum(sum(r["marks"]) for r in course.get("reports", {}).values()),
    }


def download():
    data = snapshot()
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(
        ["Topic", "Status", "Checks", "Recent percent", "Change (percentage points)"]
    )
    for key in COURSE_ORDER:
        row = data["skills"][key]
        writer.writerow([row[k] for k in ("name", "status", "count", "avg", "change")])
    writer.writerow([])
    writer.writerow(["Research calculations", data["research"], 4])
    if data["final"]:
        writer.writerow(["Final", sum(data["final"]), len(data["final"])])
    writer.writerow(["Revision date (UTC)", "Topic", "Cards due", "Reason"])
    for item in data["week"]:
        writer.writerow(
            [item["day"], item["skill"]["name"], item["due"], item["reason"]]
        )
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=finos-progress.csv",
            "Cache-Control": "private, no-store",
        },
    )
