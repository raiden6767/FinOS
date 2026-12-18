"""Read-only views for the market desk and project presentation."""

from collections import defaultdict
from functools import lru_cache

from flask import current_app

from .content import ASSETS, current_day, market_day
from .market_series import daily_bars, session_change


@lru_cache(maxsize=16)
def tape(day, stage):
    with market_day(day):
        return tuple(
            (a, session_change(a, stage))
            for a in ASSETS.values()
            if a.kind == "Stock" and a.listed(stage)
        )


def market(args, stage):
    sectors = defaultdict(list)
    rows = []
    query = args.get("q", "").lower().strip()[:60]
    sector = args.get("sector", "")
    direction = args.get("direction", "")
    for asset, move in tape(current_day(), stage):
        label = asset.sector or "Other"
        sectors[label].append(move)
        if (
            sector
            and sector != label
            or query not in (asset.symbol + " " + asset.name).lower()
        ):
            continue
        if direction == "up" and move <= 0 or direction == "down" and move >= 0:
            continue
        rows.append((asset, move))
    rows.sort(key=lambda r: r[1], reverse=direction != "down")
    selected = next(
        (a for a, _ in rows if a.symbol == args.get("symbol")),
        rows[0][0] if rows else None,
    )
    return dict(
        sectors={k: sum(v) / len(v) for k, v in sorted(sectors.items())},
        rows=rows,
        selected=selected,
        bars=daily_bars(selected, stage)[-60:] if selected else [],
    )


STEPS = [
    (
        "Explain the simulator",
        "Describe how the market clock differs from a broker feed. Show a price and identify its source.",
        "/markets",
    ),
    (
        "Make a prediction",
        "Choose a limit price. Explain the difference between touching a price and getting a fill.",
        "/learn/lab/exchange",
    ),
    (
        "Test an assumption",
        "Raise the discount rate. Explain why the same future cash is worth less today.",
        "/learn/lab/valuation",
    ),
    (
        "Show the feedback loop",
        "Show a skill gap, practise it and describe the evidence for changing difficulty.",
        "/learn/lab/roadmap",
    ),
    (
        "Defend the architecture",
        "Show how a user owns a record. Explain why foreign keys, version checks and CSRF tokens solve different problems.",
        "/learn/lab/showcase#schema",
    ),
]


def manifest():
    return sorted(
        (r.rule, ", ".join(sorted(r.methods - {"HEAD", "OPTIONS"})), r.endpoint)
        for r in current_app.url_map.iter_rules()
        if r.endpoint != "static"
    )


def showcase(db):
    from .learning_report import snapshot

    tables = {}
    for (name,) in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ):
        tables[name] = (
            [r[1] for r in db.execute("SELECT * FROM pragma_table_info(?)", (name,))],
            [
                (r[3], r[2], r[4])
                for r in db.execute("SELECT * FROM pragma_foreign_key_list(?)", (name,))
            ],
        )
    return dict(steps=STEPS, tables=tables, routes=manifest(), report=snapshot())
