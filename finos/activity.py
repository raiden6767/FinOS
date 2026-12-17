"""Owner-scoped navigation and practice history. Never capture form bodies or URLs."""
import sqlite3

from flask import g, request, session

from .orchestrator import preferences
from .db import get_db


def record_activity(response):
    endpoint = request.endpoint or ""
    if (not g.get("user") or session.get("user_id") != g.user["id"]
            or request.method not in ("GET", "POST") or not 200 <= response.status_code < 400
            or request.path.startswith(("/api/", "/static/", "/admin", "/settings", "/account", "/tutor/",
                                        "/learn/workshop/system", "/export", "/logout", "/reset"))
            or request.blueprint in ("account", "admin", "coach", "agent") or response.mimetype != "text/html"):
        return response
    # Use only the matched route name and validated feature identifiers. A redirect may also
    # represent a rejected submission, so the ledger remains the source of truth for fills.
    args = request.view_args or {}
    feature = endpoint
    for field in ("page", "slug", "symbol"):
        if field in args and response.status_code == 200:
            feature += "/" + str(args[field])[:55]
    action = "view" if request.method == "GET" else "submit"
    outcome = "redirect" if response.status_code >= 300 else "page"
    connection = get_db()
    if connection.in_transaction or not preferences()["activity"]:
        return response
    try:
        connection.execute("PRAGMA busy_timeout=0")
        with connection:
            connection.execute("INSERT INTO learner_activity(user_id,feature,interaction,outcome) VALUES(?,?,?,?)",
                               (g.user["id"], feature, action, outcome))
    except sqlite3.OperationalError:
        # Never hold up a page for optional activity tracking.
        pass
    finally:
        connection.execute("PRAGMA busy_timeout=5000")
    return response
