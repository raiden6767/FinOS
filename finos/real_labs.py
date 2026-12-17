"""Real-data-driven financial education, labs, macroeconomic simulator and market exercises."""

import hashlib
import json
import math
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from math import sqrt
from statistics import fmean, pstdev

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for
from werkzeug.exceptions import HTTPException

from .backtest import run, run_dca, run_rules, segment
from .calculators import Field
from .db import get_db
from .grid import run_grid
from .indicators import calculate
from .learning_exercises import record_skill
from .market_data import MarketDataError, infer_asset_class, normalize_asset_class
from .market_data.integration import convert_history_currency
from .real_core import (
    REAL_FEE_BPS, REAL_SLIPPAGE_BPS, REAL_SPREAD_BPS, amount_minor, annualized_volatility,
    augment_backtest_metrics, cagr, chart_points, correlation, daily_returns, legacy_bars, max_drawdown,
    portfolio_statistics, source_summary,
)
from .rebalance import run_rebalance
from .scenarios import SCENARIOS, events_visible, scenario_cards
from .strategy_rules import INDICATORS, OPERATORS, Rules

real_labs = Blueprint("real_labs", __name__, url_prefix="/real-labs")

TOPICS = [
    ("market-cap", "Market capitalisation with listed companies", "Beginner", "market_data",
     "Compute a listed company's market capitalisation from a sourced quote and compare scale and valuation."),
    ("volatility", "Volatility using historical stocks and Bitcoin", "Beginner", "orders",
     "Measure annualised volatility and drawdown from sourced daily prices."),
    ("inflation", "Inflation with FRED and World Bank data", "Beginner", "investment-basics",
     "Use real CPI observations to calculate cumulative inflation and purchasing power."),
    ("compound-interest", "Compound interest from historical returns", "Beginner", "pnl",
     "Compare a lump-sum hypothetical investment using actual historical price or total returns."),
    ("valuation", "Valuation from corporate financial statements", "Intermediate", "company-analysis",
     "Read reported financial statements and test a transparent DCF sensitivity model."),
    ("dividends", "Dividends from historical paying companies", "Intermediate", "portfolio-review",
     "Inspect actual dividend history and learn about yield, adjustments and double counting."),
    ("fx", "Currency appreciation and depreciation", "Beginner", "investment-basics",
     "Use historical exchange rates to calculate currency moves and converted amounts."),
    ("corrections", "Market corrections from historical episodes", "Intermediate", "risk",
     "Identify peak-to-trough drawdowns and recovery paths from sourced NAV or prices."),
    ("diversification", "Diversification using historical correlations", "Intermediate", "diversification",
     "Calculate correlation, portfolio volatility and risk contribution across assets."),
    ("bonds", "Bond prices, yields and interest rates", "Advanced", "shorts",
     "Inspect Treasury/FRED yields and explore a disclosed hypothetical duration calculation."),
    ("mutual-funds", "Indian mutual funds and SIP investing", "Intermediate", "investment-basics",
     "Use actual Indian mutual fund NAV histories to explore SIP units and INR returns."),
    ("news-events", "Market news and event literacy", "Beginner", "alerts",
     "Read sourced headlines, separate facts from uncertainty and connect events to financial concepts."),
]
TOPIC_BY_SLUG = {item[0]: item for item in TOPICS}

STRATEGIES = {
    "buy_hold": "Buy and hold",
    "sma_crossover": "Moving average crossover",
    "rsi": "RSI thresholds",
    "macd": "MACD histogram",
    "bollinger": "Bollinger Bands",
    "momentum": "Momentum",
    "mean_reversion": "Mean reversion",
    "dca": "Dollar-cost averaging",
    "grid": "Grid trading",
    "rebalance": "Portfolio rebalancing",
    "rules": "User-defined trading rules",
}


def engine():
    override = current_app.config.get("MARKET_DATA_ENGINE")
    if override is not None:
        return override
    from . import market_data_engine  # noqa: PLC0415
    return market_data_engine()


def _bool(value, default=False):
    if value is None or value == "":
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _date_range(args, default_days=365):
    today = datetime.now(timezone.utc).date()
    end = args.get("end") or today.isoformat()
    start = args.get("start") or (today - timedelta(days=default_days)).isoformat()
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", start) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", end):
            raise ValueError
        if date.fromisoformat(end) < date.fromisoformat(start):
            raise ValueError
    except ValueError as error:
        raise InvalidInput("Use valid start and end dates in YYYY-MM-DD order.") from error
    return start, end


class InvalidInput(ValueError):
    pass


def numbered(raw, field, low, high, integer=False):
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError) as error:
        raise InvalidInput(f"Enter a numeric value for {field}.") from error
    if not math.isfinite(value) or not low <= value <= high:
        raise InvalidInput(f"{field} must be between {low} and {high}.")
    return int(value) if integer else value


def fetch_history(symbol, start, end, asset_class=None, adjusted=True, provider=None):
    result = engine().history(symbol, start, end, interval="1d", adjusted=adjusted, asset_class=asset_class,
                              provider=provider)
    bars = legacy_bars(result)
    return bars, result["meta"]


def safe(operation):
    try:
        return operation(), None
    except (MarketDataError, InvalidInput, ValueError) as error:
        return None, str(error)
    except HTTPException:
        raise
    except Exception as error:  # noqa: BLE001
        current_app.logger.exception("real lab request failed")
        return None, "The data request could not be completed."


def _field_items(statements):
    """Flatten common statement fields from varied provider payloads."""
    if not statements:
        return {}
    first = statements[0]
    items = first.get("items") if isinstance(first, dict) else {}
    if isinstance(items, dict) and items:
        return {str(key).lower(): value for key, value in items.items() if isinstance(value, (int, float))}
    result = {}
    for key, value in (first.items() if isinstance(first, dict) else []):
        if isinstance(value, (int, float)):
            result[str(key).lower()] = value
    return result


def _pick(items, *names):
    for name in names:
        if name.lower() in items and items[name.lower()] is not None:
            return float(items[name.lower()])
    return None


def _quote_context(symbol, asset_class=None):
    result = engine().quote(symbol, asset_class)
    data, meta = result["data"], result["meta"]
    return data, meta


@real_labs.before_request
def require_account():
    if g.user is None:
        return redirect(url_for("login"))
    return None


def record_real_activity(activity, mastered=True):
    if g.get("user"):
        record_skill(get_db(), g.user["id"], activity, mastered)


@real_labs.get("/lessons")
def lessons():
    progress = {row["activity"]: row for row in get_db().execute(
        "SELECT activity, attempts, mastered FROM skill_progress WHERE user_id = ?", (g.user["id"],))}
    return render_template("real_lessons.html", topics=TOPICS, progress=progress, topic=None)


@real_labs.get("/lessons/<slug>")
def lesson_topic(slug):
    if slug not in TOPIC_BY_SLUG:
        abort(404)
    topic = TOPIC_BY_SLUG[slug]
    payload = {"topic": topic, "args": request.args, "result": None, "error": None}
    if request.args.get("run") == "1":
        def compute():
            return topic_computation(slug, request.args)
        result, error = safe(compute)
        if error:
            payload["error"] = error
        else:
            payload["result"] = result
            record_real_activity("real-lesson:" + slug, True)
    return render_template("real_lessons.html", topics=TOPICS, progress={}, topic=topic, args=request.args,
                           result=payload["result"], error=payload["error"])


def topic_computation(slug, args):
    if slug == "market-cap":
        symbol = (args.get("symbol") or "AAPL").strip().upper()
        data, meta = _quote_context(symbol, args.get("asset_class") or None)
        price = data.get("price")
        market_cap = data.get("market_cap")
        shares = data.get("shares_outstanding")
        if market_cap is None and price is not None and shares:
            market_cap = float(price) * float(shares)
        notes = [
            "Market capitalisation = latest price × shares outstanding.",
            "Provider quotes may be delayed; market cap moves with both price and share count.",
            "Companies with different capital structures and business models are not directly comparable on size alone.",
        ]
        if market_cap is None:
            raise InvalidInput("This provider did not supply shares outstanding or market capitalisation. Try provider=yahoo or another provider that reports shares outstanding.")
        result = {
            "headline": f"Market capitalisation for {symbol}", "symbol": symbol, "price": price,
            "currency": data.get("currency") or meta.get("currency"),
            "shares_outstanding": shares, "market_cap": market_cap,
            "formula": "price × shares outstanding", "notes": notes,
            "source": source_summary(meta),
        }
        # Optional comparison symbol
        compare = (args.get("compare") or "").strip().upper()
        if compare:
            c_data, c_meta = _quote_context(compare, args.get("asset_class") or None)
            c_price = c_data.get("price")
            c_shares = c_data.get("shares_outstanding")
            c_cap = c_data.get("market_cap") or (c_price * c_shares if c_price and c_shares else None)
            result["comparison"] = {
                "symbol": compare, "price": c_price, "currency": c_data.get("currency") or c_meta.get("currency"),
                "shares_outstanding": c_shares, "market_cap": c_cap, "source": source_summary(c_meta),
            }
        return result
    if slug == "volatility":
        symbol = (args.get("symbol") or "BTC-USD").strip().upper()
        other = (args.get("compare") or "AAPL").strip().upper()
        start, end = _date_range(args, 365)
        adjusted = _bool(args.get("adjusted"), True)
        bars, meta = fetch_history(symbol, start, end, args.get("asset_class") or None, adjusted)
        closes = [bar["close_cents"] for bar in bars]
        periods = 365 if infer_asset_class(symbol, args.get("asset_class") or None) == "crypto" else 252
        result = {
            "headline": f"Historical volatility: {symbol}", "symbol": symbol, "start": start, "end": end,
            "observations": len(bars), "annualized_volatility": annualized_volatility(closes, periods),
            "max_drawdown": max_drawdown(closes, [bar["trade_date"] for bar in bars]),
            "points": chart_points(closes), "source": source_summary(meta),
            "notes": [
                "Annualised volatility is the population standard deviation of daily returns × √periods.",
                "Historical volatility describes past dispersion; it does not predict future risk.",
                "Adjusted prices incorporate dividends and splits where the provider supports adjustment.",
            ],
        }
        if other:
            other_bars, other_meta = fetch_history(other, start, end, None, adjusted)
            other_closes = [bar["close_cents"] for bar in other_bars]
            result["comparison"] = {
                "symbol": other, "observations": len(other_bars),
                "annualized_volatility": annualized_volatility(other_closes, periods),
                "max_drawdown": max_drawdown(other_closes, [bar["trade_date"] for bar in other_bars]),
                "points": chart_points(other_closes), "source": source_summary(other_meta),
            }
        return result
    if slug == "inflation":
        amount = numbered(args.get("amount") or 100, "Amount", 1, 10_000_000)
        series = (args.get("series") or "CPIAUCSL").strip().upper()
        kind = args.get("macro_kind") or "fred"
        if kind == "world_bank":
            indicator = series or "FP.CPI.TOTL.ZG"
            result = engine().macro("world_bank", indicator=indicator, country=(args.get("country") or "US").strip().upper())
            observations = [{"date": row["date"], "value": row["value"]} for row in result["data"]["observations"]
                            if row.get("value") is not None]
        else:
            start, end = _date_range(args, 3650)
            result = engine().macro("fred", series_id=series, start=start, end=end)
            observations = [{"date": row["date"], "value": row["value"]} for row in result["data"]["observations"]
                            if row.get("value") is not None]
        if len(observations) < 2:
            raise InvalidInput("At least two non-missing inflation observations are required.")
        observations.sort(key=lambda row: row["date"])
        first, last = observations[0], observations[-1]
        if kind == "world_bank":
            cumulative = (last["value"] - first["value"]) / 100 if abs(last["value"]) < 100 else last["value"] / 100
            formula = "World Bank annual inflation is already a percentage rate; this example uses the latest rate as a one-year approximation."
            real_value = amount / (1 + last["value"] / 100) if last["value"] > -100 else None
        else:
            cumulative = last["value"] / first["value"] - 1 if first["value"] else None
            formula = "Cumulative CPI inflation = latest index ÷ earliest index − 1."
            real_value = amount * first["value"] / last["value"] if last["value"] else None
        return {
            "headline": "Inflation and purchasing power", "series": series, "kind": kind,
            "first": first, "last": last, "cumulative_inflation": cumulative,
            "amount": amount, "real_value": real_value, "formula": formula,
            "points": chart_points([row["value"] for row in observations]),
            "observations": observations[-24:], "source": source_summary(result["meta"]),
            "notes": ["CPI measures a basket, not every individual's spending.",
                      "Index revisions and seasonal definitions are provider-dependent.",
                      "Nominal returns must be compared with inflation to understand real purchasing power."],
        }
    if slug == "compound-interest":
        symbol = (args.get("symbol") or "SPY").strip().upper()
        start, end = _date_range(args, 1825)
        initial = numbered(args.get("initial") or 1000, "Initial amount", 1, 10_000_000)
        bars, meta = fetch_history(symbol, start, end, args.get("asset_class") or None, _bool(args.get("adjusted"), True))
        first, last = bars[0], bars[-1]
        growth = last["close_cents"] / first["close_cents"]
        periods = 365 if infer_asset_class(symbol, args.get("asset_class") or None) == "crypto" else 252
        return {
            "headline": f"Historical growth of a hypothetical {initial:,.2f} investment in {symbol}",
            "symbol": symbol, "initial": initial, "start": start, "end": end,
            "start_value": first["close_cents"] / 100, "end_value": last["close_cents"] / 100,
            "ending_balance": initial * growth, "total_return": growth - 1,
            "cagr": cagr(first["close_cents"], last["close_cents"], len(bars) - 1, periods),
            "observations": len(bars), "points": chart_points([bar["close_cents"] for bar in bars]),
            "source": source_summary(meta),
            "notes": ["Hypothetical lump sum with no deposits, withdrawals, taxes, brokerage or tracking error.",
                      "Return uses the provider's price convention; check adjusted status in source details.",
                      "Past performance is not a forecast of future returns."],
        }
    if slug == "valuation":
        symbol = (args.get("symbol") or "AAPL").strip().upper()
        quote_data, quote_meta = _quote_context(symbol, "stock")
        fin_result = engine().financials(symbol, "income", "annual")
        balance_result = engine().financials(symbol, "balance", "annual")
        income_items = _field_items(fin_result["data"]["statements"])
        balance_items = _field_items(balance_result["data"]["statements"])
        revenue = _pick(income_items, "Total Revenue", "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet")
        net_income = _pick(income_items, "Net Income", "NetIncomeLoss")
        assets = _pick(balance_items, "Total Assets", "Assets")
        equity = _pick(balance_items, "Stockholders Equity", "StockholdersEquity")
        liabilities = _pick(balance_items, "Total Liabilities Net Minority Interest", "Liabilities")
        price = quote_data.get("price")
        market_cap = quote_data.get("market_cap")
        shares = quote_data.get("shares_outstanding")
        if market_cap is None and price and shares:
            market_cap = price * shares
        ratios = {
            "net_margin": (net_income / revenue) if revenue and net_income is not None else None,
            "pe": market_cap / net_income if market_cap and net_income and net_income > 0 else None,
            "pb": market_cap / equity if market_cap and equity and equity > 0 else None,
            "roe": net_income / equity if net_income is not None and equity else None,
            "debt_to_equity": liabilities / equity if liabilities is not None and equity else None,
        }
        growth = numbered(args.get("growth") or 5, "FCF growth (%)", -20, 40) / 100
        discount = numbered(args.get("discount") or 10, "Discount rate (%)", 1, 40) / 100
        base_fcf = numbered(args.get("fcf") or 8, "Base free cash flow per share", 0.01, 100_000) if args.get("fcf") else None
        if base_fcf is None:
            cash_result = engine().financials(symbol, "cashflow", "annual")
            cash_items = _field_items(cash_result["data"]["statements"])
            ocf = _pick(cash_items, "Operating Cash Flow", "NetCashProvidedByUsedInOperatingActivities")
            capex = _pick(cash_items, "Capital Expenditure", "PaymentsToAcquirePropertyPlantAndEquipment")
            if ocf is not None and capex is not None and revenue:
                base_fcf = abs(ocf - capex) / max(1.0, market_cap / price) if market_cap and price else 8.0
        if base_fcf is None:
            base_fcf = 8.0
            fcf_note = "Base FCF per share was not available from the provider; the form used the disclosed default $8 assumption."
        else:
            fcf_note = "Base free cash flow per share is derived from reported cash flow statements and price/shares when available."
        projected = [base_fcf * ((1 + growth) ** year) for year in range(1, 6)]
        pv = sum(value / ((1 + discount) ** year) for year, value in enumerate(projected, 1))
        sensitivity = []
        for d in (-0.02, 0.0, 0.02):
            row = []
            for g in (-0.02, 0.0, 0.02):
                rate = discount + d
                gr = growth + g
                if rate <= gr or rate <= 0:
                    row.append(None)
                else:
                    cash = base_fcf
                    total = 0.0
                    for year in range(1, 6):
                        cash *= (1 + gr)
                        total += cash / ((1 + rate) ** year)
                    row.append(total)
            sensitivity.append({"discount_shift": d, "values": row})
        return {
            "headline": f"Fundamental snapshot and DCF sensitivity: {symbol}", "symbol": symbol,
            "quote": {"price": price, "currency": quote_data.get("currency") or quote_meta.get("currency"),
                      "market_cap": market_cap, "source": source_summary(quote_meta)},
            "statement_period": fin_result["data"]["statements"][0].get("date") if fin_result["data"]["statements"] else None,
            "raw_metrics": {"revenue": revenue, "net_income": net_income, "assets": assets, "equity": equity, "liabilities": liabilities},
            "ratios": ratios, "base_fcf": base_fcf, "growth": growth, "discount": discount,
            "projected_fcf": projected, "dcf_value": pv, "sensitivity": sensitivity,
            "source": {"income": source_summary(fin_result["meta"]), "balance": source_summary(balance_result["meta"])},
            "notes": [fcf_note,
                      "DCF assumptions are hypothetical; small changes in growth or discount rate change value substantially.",
                      "Provider accounting definitions and periods can differ; compare like periods and currencies only."],
        }
    if slug == "dividends":
        symbol = (args.get("symbol") or "KO").strip().upper()
        result = engine().dividends(symbol)
        rows = result.get("data") or []
        total = sum(float(row.get("amount") or 0) for row in rows)
        price = None
        quote_meta = None
        try:
            q = engine().quote(symbol, "stock")
            price = q["data"].get("price")
            quote_meta = q["meta"]
        except MarketDataError:
            pass
        currency = result["meta"].get("currency") or (rows[-1].get("currency") if rows else None)
        return {
            "headline": f"Dividend history: {symbol}", "symbol": symbol, "dividends": rows[-40:],
            "count": len(rows), "total_observed": total, "currency": currency,
            "current_price": price, "yield": (rows[-1]["amount"] / price) if price and rows and price > 0 else None,
            "source": source_summary(result["meta"]), "quote_source": source_summary(quote_meta) if quote_meta else None,
            "notes": ["Dividend amounts are per share in the reported currency; taxes and withholding are ignored.",
                      "Use unadjusted prices when replaying cash dividends; adjusted prices already incorporate them.",
                      "A trailing dividend is not guaranteed to repeat."],
        }
    if slug == "fx":
        pair = (args.get("pair") or "USD/EUR").strip().upper()
        start, end = _date_range(args, 365)
        amount = numbered(args.get("amount") or 100, "Amount", 0.01, 100_000_000)
        bars, meta = fetch_history(pair, start, end, "forex", adjusted=False)
        first, last = bars[0], bars[-1]
        converted = None
        conversion_meta = None
        if args.get("run_convert") == "1":
            base, quote = (pair.split("/") + ["USD"])[:2] if "/" in pair else (pair[:3], pair[3:])
            conv = engine().convert(amount, base, quote)
            converted = conv["data"]["converted"]
            conversion_meta = source_summary(conv["meta"])
        return {
            "headline": f"Exchange-rate history: {pair}", "pair": pair, "start": start, "end": end,
            "first": first, "last": last, "change": last["close_cents"] / first["close_cents"] - 1,
            "amount": amount, "converted": converted, "conversion_source": conversion_meta,
            "points": chart_points([bar["close_cents"] for bar in bars]), "source": source_summary(meta),
            "notes": ["ECB reference rates are daily and are not transaction rates.",
                      "Currency movements affect unhedged foreign returns and portfolio purchasing power.",
                      "Frankfurter supplies one reference rate per day; OHLC fields carry that same rate."],
        }
    if slug == "corrections":
        symbol = (args.get("symbol") or "SPY").strip().upper()
        start, end = _date_range(args, 3650)
        bars, meta = fetch_history(symbol, start, end, args.get("asset_class") or None, _bool(args.get("adjusted"), True))
        closes = [bar["close_cents"] for bar in bars]
        dates = [bar["trade_date"] for bar in bars]
        drawdown = max_drawdown(closes, dates)
        recovery_return = None
        if drawdown and drawdown["trough_index"]:
            trough = closes[drawdown["trough_index"]]
            peak = closes[drawdown["peak_index"]]
            recovery_return = trough / peak - 1 if peak else None
        return {
            "headline": f"Historical drawdown analysis: {symbol}", "symbol": symbol,
            "start": start, "end": end, "observations": len(bars), "drawdown": drawdown,
            "recovery_return": recovery_return, "points": chart_points(closes),
            "events": events_visible(end, start), "source": source_summary(meta),
            "notes": ["Drawdown uses daily closes from the sourced series; intraday lows may be deeper.",
                      "A market correction is a decline; whether it becomes a bear market depends on the threshold used.",
                      "Future prices and later revisions are not used in the drawdown calculation."],
        }
    if slug == "diversification":
        first_symbol = (args.get("first") or "SPY").strip().upper()
        second_symbol = (args.get("second") or "TLT").strip().upper()
        start, end = _date_range(args, 1095)
        first_weight = numbered(args.get("weight") or 60, "First asset weight (%)", 0, 100) / 100
        first_bars, first_meta = fetch_history(first_symbol, start, end, None, _bool(args.get("adjusted"), True))
        second_bars, second_meta = fetch_history(second_symbol, start, end, None, _bool(args.get("adjusted"), True))
        series_map = {first_symbol: first_bars, second_symbol: second_bars}
        stats = portfolio_statistics(series_map, {first_symbol: first_weight, second_symbol: 1 - first_weight})
        if stats.get("error"):
            raise InvalidInput(stats["error"])
        return {
            "headline": f"Correlation and diversification: {first_symbol} / {second_symbol}",
            "symbols": [first_symbol, second_symbol], "weight": first_weight, "start": start, "end": end,
            "stats": stats, "points": chart_points(stats["portfolio_values"]),
            "source": {first_symbol: source_summary(first_meta), second_symbol: source_summary(second_meta)},
            "notes": ["Correlation measures co-movement, not causation; relationships can change over time.",
                      "Diversification reduces idiosyncratic risk but not systematic market risk.",
                      "Common-date alignment prevents using a missing session as a return."],
        }
    if slug == "bonds":
        kind = args.get("source") or "treasury"
        rate_change_bps = numbered(args.get("rate_change") or 100, "Rate change (bps)", -1000, 1000)
        duration = numbered(args.get("duration") or 5, "Modified duration (years)", 0, 30)
        face = numbered(args.get("face") or 1000, "Face value", 1, 10_000_000)
        if kind == "fred":
            series_id = (args.get("series") or "DGS10").strip().upper()
            result = engine().macro("fred", series_id=series_id)
            data = result["data"]
        else:
            result = engine().macro("treasury", dataset=(args.get("dataset") or "avg_interest_rates").strip())
            data = result["data"]
        approx_change = -duration * (rate_change_bps / 10000)
        return {
            "headline": "Bond prices and interest-rate sensitivity", "macro_kind": kind, "series_id": data.get("series_id"),
            "observations": data.get("observations", [])[-12:], "rate_change_bps": rate_change_bps,
            "duration": duration, "face": face, "approximate_price_change": approx_change,
            "hypothetical_new_value": face * (1 + approx_change), "source": source_summary(result["meta"]),
            "notes": ["Bond price change ≈ −modified duration × yield change (for small yield changes).",
                      "This is a hypothetical duration approximation, not an observed bond quote.",
                      "Higher duration means greater price sensitivity; convexity and credit risk are omitted here."],
        }
    if slug == "mutual-funds":
        scheme = (args.get("scheme") or "120503").strip()
        start, end = _date_range(args, 730)
        bars, meta = fetch_history(scheme, start, end, "mutual_fund", adjusted=False)
        monthly = numbered(args.get("sip") or 5000, "Monthly SIP amount (INR)", 1, 10_000_000)
        by_month = {}
        for bar in bars:
            month = bar["trade_date"][:7]
            by_month.setdefault(month, bar)
        units = 0.0
        invested = 0.0
        for month in sorted(by_month):
            bar = by_month[month]
            nav = bar["close_cents"] / 100
            if nav <= 0:
                continue
            units += monthly / nav
            invested += monthly
        final_nav = bars[-1]["close_cents"] / 100
        return {
            "headline": f"Mutual fund NAV and SIP illustration: scheme {scheme}", "scheme": scheme,
            "start": start, "end": end, "observations": len(bars), "monthly_sip": monthly,
            "months_invested": len(by_month), "units": units, "invested": invested,
            "final_nav": final_nav, "final_value": units * final_nav,
            "gain": units * final_nav - invested, "currency": "INR",
            "points": chart_points([bar["close_cents"] for bar in bars]), "source": source_summary(meta),
            "notes": ["SIP illustration buys on the first observed NAV date in each month, not an official SIP date.",
                      "NAV has one value per day; OHLC fields in the provider result carry that NAV.",
                      "Expense ratios, exit loads, taxes and dividends are not modeled."],
        }
    if slug == "news-events":
        symbol = (args.get("symbol") or "").strip().upper() or None
        limit = int(numbered(args.get("limit") or 8, "Limit", 1, 20, True))
        result = engine().news(symbol, limit)
        items = []
        keywords = {
            "earnings": ("earnings", "results", "revenue", "profit"),
            "rates": ("fed", "rate", "central bank", "rbi", "yield", "inflation"),
            "merger": ("acquire", "acquisition", "merger", "deal"),
            "dividend": ("dividend", "payout"),
            "split": ("split", "buyback"),
        }
        for row in result.get("data") or []:
            title = str(row.get("title") or "")
            lower = title.lower()
            tags = [tag for tag, words in keywords.items() if any(word in lower for word in words)]
            items.append({
                **row, "concepts": tags or ["market-update"],
                "reading_note": "Headline fact from the provider. Analysis and cause are not verified by FinOS; treat interpretation as uncertain.",
            })
        return {
            "headline": "Sourced market headlines and concept map", "symbol": symbol, "items": items,
            "source": source_summary(result["meta"]),
            "notes": ["Headlines are provider content and may be delayed. FinOS does not invent causes for price moves.",
                      "Separate verified facts, analysis and uncertainty; a headline alone cannot establish causality."],
        }
    raise InvalidInput("Unsupported learning topic.")


@real_labs.get("/strategies")
def strategies():
    args = request.args
    result = error = None
    if args.get("run") == "1":
        result, error = safe(lambda: run_strategy_lab(args))
        if not error:
            record_real_activity("real-lab:strategies", True)
    return render_template("real_strategies.html", strategies=STRATEGIES, args=args, result=result, error=error,
                           indicators=INDICATORS, operators=OPERATORS)


def _sma(values, period):
    result = [None] * len(values)
    if len(values) < period:
        return result
    total = sum(values[:period])
    result[period - 1] = total / period
    for index in range(period, len(values)):
        total += values[index] - values[index - period]
        result[index] = total / period
    return result


def _indicator_readings(bars):
    converted = [{"open": bar["open_cents"], "high": bar["high_cents"], "low": bar["low_cents"],
                  "close": bar["close_cents"], "volume": bar.get("volume")} for bar in bars]
    return calculate(converted)


def strategy_signals(bars, strategy, params):
    closes = [bar["close_cents"] for bar in bars]
    readings = _indicator_readings(bars) if strategy in ("rsi", "macd", "bollinger") else None
    signals = [None] * len(bars)
    if strategy == "buy_hold":
        signals[0] = True
        return signals
    if strategy == "sma_crossover":
        fast, slow = params["fast"], params["slow"]
        if not 2 <= fast < slow <= min(250, len(bars)):
            raise InvalidInput("Choose moving-average windows satisfying 2 ≤ fast < slow and fewer than the bar count.")
        fast_sma, slow_sma = _sma(closes, fast), _sma(closes, slow)
        for index in range(len(closes)):
            if fast_sma[index] is None or slow_sma[index] is None:
                continue
            signals[index] = fast_sma[index] > slow_sma[index]
        return signals
    if strategy == "rsi":
        lower, upper = params["lower"], params["upper"]
        if not 0 < lower < upper <= 100:
            raise InvalidInput("Choose RSI thresholds satisfying 0 < lower < upper ≤ 100.")
        for index, row in enumerate(readings):
            value = row["indicators"].get("rsi")
            if value is not None:
                signals[index] = True if value <= lower else False if value >= upper else None
        return signals
    if strategy == "macd":
        for index, row in enumerate(readings):
            hist = row["indicators"].get("histogram")
            if hist is not None:
                signals[index] = hist > 0
        return signals
    if strategy == "bollinger":
        for index, row in enumerate(readings):
            low, high = row["indicators"].get("band_low"), row["indicators"].get("band_high")
            if low is not None and high is not None:
                signals[index] = True if closes[index] < low else False if closes[index] > high else None
        return signals
    if strategy == "momentum":
        window = params["window"]
        threshold = params["threshold"]
        if not 2 <= window < len(bars):
            raise InvalidInput("Momentum window must be smaller than the bar count.")
        for index in range(len(closes)):
            if index >= window and closes[index - window]:
                roc = closes[index] / closes[index - window] - 1
                signals[index] = roc > threshold
        return signals
    if strategy == "mean_reversion":
        window, gap = params["window"], params["gap"]
        mean = _sma(closes, window)
        for index in range(len(closes)):
            if mean[index] is None:
                continue
            signals[index] = True if closes[index] < mean[index] * (1 - gap) else False if closes[index] > mean[index] * (1 + gap) else None
        return signals
    raise InvalidInput("Choose a supported strategy.")


def run_strategy_lab(args):
    symbol = (args.get("symbol") or "AAPL").strip().upper()
    strategy = args.get("strategy") or "sma_crossover"
    if strategy not in STRATEGIES:
        raise InvalidInput("Choose a supported strategy.")
    start, end = _date_range(args, 1095)
    adjusted = _bool(args.get("adjusted"), True)
    provider = (args.get("provider") or "").strip() or None
    kind = args.get("asset_class") or None
    bars, meta = fetch_history(symbol, start, end, kind, adjusted, provider)
    if len(bars) > 1000:
        bars = bars[-1000:]
    if len(bars) < 40:
        raise InvalidInput("At least 40 daily bars are required for a chronological train/holdout strategy experiment.")
    periods = 365 if infer_asset_class(symbol, kind) == "crypto" else 252
    split = len(bars) * 7 // 10
    warnings = []
    if all(bar.get("volume") is None for bar in bars):
        warnings.append("Volume is unavailable from this provider; the backtest applies no volume cap and discloses that assumption.")
    params = {
        "fast": int(numbered(args.get("fast") or 20, "Fast window", 2, 200, True)),
        "slow": int(numbered(args.get("slow") or 50, "Slow window", 3, 250, True)),
        "lower": numbered(args.get("lower") or 30, "RSI lower threshold", 1, 49),
        "upper": numbered(args.get("upper") or 70, "RSI upper threshold", 51, 99),
        "window": int(numbered(args.get("window") or 20, "Window", 2, 200, True)),
        "threshold": numbered(args.get("threshold") or 0, "Threshold", -100, 100),
        "gap": numbered(args.get("gap") or 5, "Band gap (%)", 0.1, 50) / 100,
    }
    if strategy in ("dca", "grid", "rebalance", "rules"):
        return run_special_strategy(args, bars, meta, strategy, periods, symbol, start, end, warnings)
    signals = strategy_signals(bars, strategy, params)
    training = augment_backtest_metrics(segment(bars, signals, 0, split, periods), bars[:split], periods)
    holdout = augment_backtest_metrics(segment(bars, signals, split, len(bars), periods), bars[split:], periods)
    return {
        "headline": f"{STRATEGIES[strategy]} · {symbol}", "symbol": symbol, "strategy": strategy,
        "strategy_label": STRATEGIES[strategy], "start": start, "end": end, "count": len(bars),
        "periods_per_year": periods, "training": training, "holdout": holdout, "params": params,
        "source": source_summary(meta), "warnings": warnings,
        "equity_points": chart_points([row["close"] for row in holdout["equity"]]),
        "notes": ["Training uses the first 70% of observations; holdout uses the final 30%.",
                  "Signals use closes available at the prior session; fills use the next recorded open with modeled costs.",
                  "Historical results do not predict future profitability."],
    }


def run_special_strategy(args, bars, meta, strategy, periods, symbol, start, end, warnings):
    if strategy in ("grid", "rebalance") and all(bar.get("volume") is None for bar in bars):
        bars = [{**bar, "volume": 10**12} for bar in bars]
        warnings.append("Volume was unavailable; grid/rebalancing capacity used the disclosed no-volume-cap assumption.")
    if strategy == "dca":
        installment = numbered(args.get("installment") or 100, "Installment", 1, 100_000)
        cadence = int(numbered(args.get("cadence") or 21, "Cadence (sessions)", 1, 120, True))
        result = run_dca(bars, int(Decimal(str(installment * 100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
                         cadence, periods)
    elif strategy == "grid":
        lower = numbered(args.get("grid_lower") or (bars[0]["close_cents"] / 100 * 0.9), "Grid lower price", 0.01, 10_000_000)
        upper = numbered(args.get("grid_upper") or (bars[0]["close_cents"] / 100 * 1.1), "Grid upper price", 0.01, 10_000_000)
        rungs = int(numbered(args.get("rungs") or 6, "Grid intervals", 2, 20, True))
        budget = numbered(args.get("budget") or 10, "Budget per interval", 1, 1_000_000)
        result = run_grid(bars, int(round(lower * 100)), int(round(upper * 100)), rungs,
                          int(Decimal(str(budget * 100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)), periods)
    elif strategy == "rebalance":
        second_symbol = (args.get("second") or "SPY").strip().upper()
        second_bars, second_meta = fetch_history(second_symbol, start, end, args.get("asset_class") or None,
                                                  _bool(args.get("adjusted"), True))
        weight = int(numbered(args.get("weight") or 60, "First asset weight (%)", 1, 99, True))
        cadence = int(numbered(args.get("cadence") or 63, "Rebalance cadence (sessions)", 1, 252, True))
        result = run_rebalance(bars, second_bars, [symbol, second_symbol], weight, cadence, periods)
        result["second_source"] = source_summary(second_meta)
    else:
        rules = Rules.parse(args)
        result = run_rules(bars, rules, periods)
    if "training" not in result or "holdout" not in result:
        raise InvalidInput("The strategy returned no chronological train/holdout report.")
    result = {**result, "batches": result.get("batches", [])}
    for label in ("training", "holdout"):
        if "equity" in result[label]:
            augment_backtest_metrics(result[label], bars, periods)
    return {
        "headline": f"{STRATEGIES[strategy]} · {symbol}", "symbol": symbol, "strategy": strategy,
        "strategy_label": STRATEGIES[strategy], "start": start, "end": end, "count": len(bars),
        "periods_per_year": periods, "training": result["training"], "holdout": result["holdout"],
        "params": {key: value for key, value in args.items() if key not in ("run",)}, "source": source_summary(meta),
        "warnings": warnings, "raw_result": result,
        "equity_points": chart_points([row["close"] for row in result["holdout"].get("equity", [])]),
        "notes": ["Training uses the first 70% of observations; holdout uses the final 30%.",
                  "Reported costs and fills follow the existing FinOS backtest model and documented assumptions.",
                  "Historical results do not predict future profitability."],
    }


@real_labs.get("/macro")
def macro_lab():
    args = request.args
    result = error = None
    if args.get("run") == "1":
        result, error = safe(lambda: compute_macro(args))
        if not error:
            record_real_activity("real-lab:macro", True)
    return render_template("real_macro.html", args=args, result=result, error=error)


def compute_macro(args):
    rate_change = numbered(args.get("rate_change") or 0, "Rate change (bps)", -500, 500)
    inflation_change = numbered(args.get("inflation_change") or 0, "Inflation change (pp)", -10, 20)
    growth_change = numbered(args.get("growth_change") or 0, "Growth change (pp)", -10, 20)
    weights = {
        "stocks": numbered(args.get("stocks") or 60, "Stocks weight (%)", 0, 100),
        "bonds": numbered(args.get("bonds") or 30, "Bonds weight (%)", 0, 100),
        "cash": numbered(args.get("cash") or 10, "Cash weight (%)", 0, 100),
    }
    total_weight = sum(weights.values())
    if total_weight <= 0:
        raise InvalidInput("Allocation weights must sum to more than zero.")
    normalized = {key: value / total_weight for key, value in weights.items()}
    series = []
    macro_errors = []
    # FRED is optional; if missing, use World Bank / Treasury fallbacks where available.
    observed = {}
    try:
        inflation = engine().macro("fred", series_id=(args.get("inflation_series") or "CPIAUCSL").strip().upper())
        obs = [row for row in inflation["data"]["observations"] if row.get("value") is not None]
        observed["inflation"] = {"label": "CPI (FRED)", "latest": obs[-1], "first": obs[0],
                                 "source": source_summary(inflation["meta"]), "observations": obs[-12:]}
    except MarketDataError as error:
        macro_errors.append(f"FRED inflation: {error}")
    try:
        rates = engine().macro("fred", series_id=(args.get("rate_series") or "DGS10").strip().upper())
        obs = [row for row in rates["data"]["observations"] if row.get("value") is not None]
        observed["rates"] = {"label": "10Y Treasury yield (FRED)", "latest": obs[-1],
                             "source": source_summary(rates["meta"]), "observations": obs[-12:]}
    except MarketDataError as error:
        macro_errors.append(f"FRED rates: {error}")
    try:
        growth = engine().macro("fred", series_id=(args.get("growth_series") or "GDPC1").strip().upper())
        obs = [row for row in growth["data"]["observations"] if row.get("value") is not None]
        observed["growth"] = {"label": "Real GDP (FRED)", "latest": obs[-1], "first": obs[0],
                              "source": source_summary(growth["meta"]), "observations": obs[-12:]}
    except MarketDataError as error:
        macro_errors.append(f"FRED growth: {error}")
    try:
        unemployment = engine().macro("fred", series_id="UNRATE")
        obs = [row for row in unemployment["data"]["observations"] if row.get("value") is not None]
        observed["unemployment"] = {"label": "Unemployment rate (FRED)", "latest": obs[-1],
                                    "source": source_summary(unemployment["meta"]), "observations": obs[-12:]}
    except MarketDataError as error:
        macro_errors.append(f"FRED unemployment: {error}")
    try:
        debt = engine().macro("treasury", dataset="debt_to_penny", limit=6)
        observed["debt"] = {"label": "US public debt (Treasury Fiscal Data)", "latest": debt["data"]["observations"][-1],
                            "source": source_summary(debt["meta"])}
    except MarketDataError as error:
        macro_errors.append(f"Treasury data: {error}")
    try:
        world = engine().macro("world_bank", indicator="FP.CPI.TOTL.ZG", country=(args.get("country") or "US").upper())
        obs = [row for row in world["data"]["observations"] if row.get("value") is not None]
        observed["world_bank"] = {"label": "World Bank inflation (%)", "latest": obs[-1],
                                  "source": source_summary(world["meta"]), "observations": obs[-8:]}
    except MarketDataError as error:
        macro_errors.append(f"World Bank: {error}")
    # Transparent hypothetical assumptions: not measured causal estimates.
    base_stock_return = 0.07
    base_bond_return = 0.04
    base_cash_return = 0.02
    stock_return = base_stock_return + growth_change / 100 - 0.5 * rate_change / 10000
    bond_return = base_bond_return + (rate_change / 10000) * -5.0
    cash_return = base_cash_return + rate_change / 10000 * 0.5
    nominal_return = (normalized["stocks"] * stock_return + normalized["bonds"] * bond_return
                      + normalized["cash"] * cash_return)
    inflation_hypothetical = (1 + inflation_change / 100)
    real_return = (1 + nominal_return) / inflation_hypothetical - 1
    return {
        "headline": "Hypothetical macro scenarios", "weights": normalized, "rate_change_bps": rate_change,
        "inflation_change_pp": inflation_change, "growth_change_pp": growth_change,
        "observed": observed, "macro_errors": macro_errors,
        "hypothetical": {
            "assumptions": [
                "Base annual nominal returns assumed: stocks 7%, bonds 4%, cash 2% (hypothetical, not forecasts).",
                "Rate change: −0.5 × rate change (spread 1% = 100 bps) for stocks; −5 years duration × rate change for bonds; cash adjusts half of the rate change.",
                "Growth and inflation changes are user assumptions, not causal estimates.",
            ],
            "stock_return": stock_return, "bond_return": bond_return, "cash_return": cash_return,
            "portfolio_nominal_return": nominal_return, "inflation_assumption": inflation_hypothetical - 1,
            "portfolio_real_return": real_return,
        },
        "notes": ["Measured historical observations are separated from hypothetical modeled outcomes.",
                  "Historical relationships vary and correlation is not causation.",
                  "Data availability is reported honestly per series; no series is fabricated when a provider fails."],
    }


@real_labs.get("/fundamentals")
def fundamentals():
    args = request.args
    result = error = None
    if args.get("run") == "1":
        result, error = safe(lambda: fundamental_analysis(args))
        if not error:
            record_real_activity("real-lab:fundamentals", True)
    return render_template("real_fundamentals.html", args=args, result=result, error=error)


def fundamental_analysis(args):
    symbol = (args.get("symbol") or "AAPL").strip().upper()
    compare_symbol = (args.get("compare") or "").strip().upper()
    period = args.get("period") if args.get("period") in ("annual", "quarterly") else "annual"
    statement = args.get("statement") if args.get("statement") in ("income", "balance", "cashflow") else "income"

    def company_data(sym):
        statement_result = engine().financials(sym, statement, period)
        statements = statement_result["data"].get("statements") or []
        items = _field_items(statements)
        quote = None
        quote_meta = None
        try:
            quote_result = engine().quote(sym, "stock")
            quote = quote_result["data"]
            quote_meta = quote_result["meta"]
        except MarketDataError:
            quote = None
        revenue = _pick(items, "Total Revenue", "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet")
        net_income = _pick(items, "Net Income", "NetIncomeLoss")
        assets = _pick(items, "Total Assets", "Assets")
        liabilities = _pick(items, "Total Liabilities Net Minority Interest", "Liabilities")
        equity = _pick(items, "Stockholders Equity", "StockholdersEquity")
        ocf = _pick(items, "Operating Cash Flow", "NetCashProvidedByUsedInOperatingActivities")
        capex = _pick(items, "Capital Expenditure", "PaymentsToAcquirePropertyPlantAndEquipment")
        debt = _pick(items, "Total Debt", "LongTermDebtNoncurrent", "LongTermDebt")
        eps = _pick(items, "Diluted EPS", "EarningsPerShareDiluted")
        fcf = (ocf - abs(capex)) if ocf is not None and capex is not None else None
        price = quote.get("price") if quote else None
        market_cap = quote.get("market_cap") if quote else None
        shares = quote.get("shares_outstanding") if quote else None
        if market_cap is None and price and shares:
            market_cap = price * shares
        ratios = {
            "net_margin": net_income / revenue if revenue and net_income is not None else None,
            "gross_or_operating_margin": _pick(items, "Gross Profit", "OperatingIncomeLoss") / revenue
            if revenue and _pick(items, "Gross Profit", "OperatingIncomeLoss") is not None else None,
            "debt_to_equity": liabilities / equity if liabilities is not None and equity else None,
            "current_ratio": _pick(items, "Current Assets", "AssetsCurrent") / _pick(items, "Current Liabilities", "LiabilitiesCurrent")
            if _pick(items, "Current Liabilities", "LiabilitiesCurrent") else None,
            "roe": net_income / equity if net_income is not None and equity else None,
            "roic": (net_income * 0.79) / (debt + equity) if net_income is not None and debt is not None and equity and (debt + equity) else None,
            "pe": market_cap / net_income if market_cap and net_income and net_income > 0 else None,
            "pb": market_cap / equity if market_cap and equity and equity > 0 else None,
            "fcf": fcf,
            "eps": eps,
        }
        growth_symbol = "gross profit" if statement == "income" else statement
        return {
            "symbol": sym, "name": statement_result["data"].get("name"),
            "period": period, "statement": statement, "statement_date": statements[0].get("date") if statements else None,
            "currency": statement_result["data"].get("currency") or (quote.get("currency") if quote else None),
            "items": items,
            "raw_metrics": {"revenue": revenue, "net_income": net_income, "assets": assets,
                            "liabilities": liabilities, "equity": equity},
            "ratios": ratios, "quote": {
                "price": price, "market_cap": market_cap,
                "currency": quote.get("currency") if quote else (quote_meta.get("currency") if quote_meta else None),
                "source": source_summary(quote_meta) if quote_meta else None,
            },
            "source": source_summary(statement_result["meta"]),
            "statements": statements[:3],
        }

    first = company_data(symbol)
    comparison = company_data(compare_symbol) if compare_symbol else None
    growth = numbered(args.get("growth") or 5, "FCF growth (%)", -20, 40) / 100
    discount = numbered(args.get("discount") or 10, "Discount rate (%)", 1, 40) / 100
    fcf_per_share = _pick(first["items"], "Free Cash Flow", "FreeCashFlow") or 5.0
    if first["ratios"].get("fcf") is not None and first["quote"].get("market_cap") and first["quote"].get("price"):
        shares = first["quote"]["market_cap"] / first["quote"]["price"]
        if shares:
            fcf_per_share = first["ratios"]["fcf"] / shares
    projected = []
    dcf = 0.0
    cash = fcf_per_share
    for year in range(1, 6):
        cash *= (1 + growth)
        dcf += cash / ((1 + discount) ** year)
        projected.append({"year": year, "fcf": cash, "present_value": cash / ((1 + discount) ** year)})
    sensitivity = []
    for d in (-0.02, 0.0, 0.02):
        row = []
        for g in (-0.02, 0.0, 0.02):
            rate, gr = discount + d, growth + g
            if rate <= 0 or gr >= rate:
                row.append(None)
            else:
                cash, total = fcf_per_share, 0.0
                for year in range(1, 6):
                    cash *= (1 + gr)
                    total += cash / ((1 + rate) ** year)
                row.append(total)
        sensitivity.append({"discount_shift": d, "values": row})
    return {
        "headline": f"Company fundamental analysis · {symbol}", "primary": first, "comparison": comparison,
        "dcf": {"base_fcf_per_share": fcf_per_share, "growth": growth, "discount": discount,
                "projected": projected, "value": dcf, "sensitivity": sensitivity},
        "notes": ["Statement items and ratios use provider-reported values; missing fields are shown as unavailable, not invented.",
                  "Reporting periods and currencies may differ between companies; compare like periods only.",
                  "ROIC uses a simplified 21% tax assumption and reported debt/equity; accounting definitions can differ.",
                  "DCF is a hypothetical exercise; growth, discount rate and terminal value assumptions materially affect results."],
    }


@real_labs.get("/portfolio")
def portfolio_lab():
    args = request.args
    result = error = None
    if args.get("run") == "1":
        result, error = safe(lambda: compute_portfolio_lab(args))
        if not error:
            record_real_activity("real-lab:portfolio", True)
    return render_template("real_portfolio.html", args=args, result=result, error=error)


def compute_portfolio_lab(args):
    symbols = []
    weights = []
    for index in range(1, 5):
        raw_symbol = (args.get(f"symbol{index}") or "").strip().upper()
        raw_weight = (args.get(f"weight{index}") or "").strip()
        if not raw_symbol and not raw_weight:
            continue
        if not raw_symbol:
            raise InvalidInput("Enter a symbol for every weight or leave both blank.")
        weight = numbered(raw_weight or 0, f"Weight {index} (%)", 0, 100)
        symbols.append(raw_symbol)
        weights.append(weight)
    if not symbols:
        raise InvalidInput("Enter at least one asset symbol and weight.")
    total_weight = sum(weights)
    if total_weight <= 0:
        raise InvalidInput("Weights must sum to more than zero.")
    normalized = {symbol: weight / total_weight for symbol, weight in zip(symbols, weights)}
    start, end = _date_range(args, 1095)
    adjusted = _bool(args.get("adjusted"), True)
    series_map, sources, currencies, classes = {}, {}, {}, {}
    for symbol in symbols:
        bars, meta = fetch_history(symbol, start, end, args.get(f"class_{symbol}") or None, adjusted)
        series_map[symbol] = bars
        sources[symbol] = source_summary(meta)
        currencies[symbol] = (meta.get("currency") or "USD").upper()
        classes[symbol] = infer_asset_class(symbol, args.get(f"class_{symbol}") or None)
    stats = portfolio_statistics(series_map, normalized)
    if stats.get("error"):
        raise InvalidInput(stats["error"])
    sector_exposure, country_exposure = {}, {}
    for symbol in symbols:
        sector = country = "Unavailable"
        try:
            quote = engine().quote(symbol, classes[symbol])
            sector = quote["data"].get("sector") or "Unavailable"
            country = quote["data"].get("country") or "Unavailable"
        except MarketDataError:
            pass
        sector_exposure[sector] = sector_exposure.get(sector, 0) + normalized[symbol]
        country_exposure[country] = country_exposure.get(country, 0) + normalized[symbol]
    benchmark_symbol = (args.get("benchmark") or "").strip().upper()
    benchmark = None
    if benchmark_symbol:
        b_bars, b_meta = fetch_history(benchmark_symbol, start, end, args.get("benchmark_class") or None, adjusted)
        b_closes = [bar["close_cents"] for bar in b_bars]
        b_dates = [bar["trade_date"] for bar in b_bars]
        benchmark = {
            "symbol": benchmark_symbol, "cagr": cagr(b_closes[0], b_closes[-1], len(b_closes) - 1, 252),
            "max_drawdown": max_drawdown(b_closes, b_dates), "source": source_summary(b_meta),
            "points": chart_points(b_closes),
        }
    # Simple periodic rebalance comparison on shared dates
    dates = stats["dates"]
    closes_by_symbol = {symbol: {bar["trade_date"]: bar["close_cents"] for bar in series_map[symbol]} for symbol in symbols}
    rebalance_every = max(1, int(numbered(args.get("rebalance_every") or 63, "Rebalance interval (sessions)", 0, 252, True)))
    units = {symbol: 0.0 for symbol in symbols}
    value = 1.0
    rebalance_values = [1.0]
    for index, day in enumerate(dates):
        if index:
            growth = sum(normalized[symbol] * (closes_by_symbol[symbol][day] / closes_by_symbol[symbol][dates[index - 1]])
                         for symbol in symbols)
            value *= growth
        if rebalance_every and index and index % rebalance_every == 0 and index < len(dates) - 1:
            # reset to target weights at close; equivalent normalized reset for return tracking
            value = value
        rebalance_values.append(value)
    # Compute true buy-and-hold vs rebalanced curves by normalizing both
    rebalance_curve = []
    holdings = {symbol: normalized[symbol] / (closes_by_symbol[symbol][dates[0]] or 1) for symbol in symbols}
    rebalance_curve.append(1.0)
    for index in range(1, len(dates)):
        day = dates[index]
        total = sum(holdings[symbol] * closes_by_symbol[symbol][day] for symbol in symbols)
        rebalance_curve.append(total)
        if rebalance_every and index % rebalance_every == 0 and index < len(dates) - 1:
            for symbol in symbols:
                holdings[symbol] = total * normalized[symbol] / (closes_by_symbol[symbol][day] or 1)
    rebalanced_cagr = cagr(1.0, rebalance_curve[-1], len(dates) - 1, 252)
    rebalanced_dd = max_drawdown(rebalance_curve, dates)
    # Hypothetical stress scenarios
    stress = [{"shock": shock, "ending_value": 1.0 * (1 + shock), "loss": -shock * 1.0} for shock in (-0.1, -0.2, -0.3, -0.4)]
    portfolio_vol = stats["annualized_volatility"]
    expected = stats["cagr"] or 0
    from .monte_carlo import simulate
    projection = None
    if portfolio_vol is not None:
        projection = simulate(10000, max(-50.0, min(50.0, expected * 100)), max(0.0, min(100.0, portfolio_vol * 100)),
                              12, 200, 42)
    return {
        "headline": "Real-data portfolio laboratory", "symbols": symbols, "weights": normalized,
        "start": start, "end": end, "stats": stats, "sources": sources, "currencies": currencies,
        "classes": classes, "sector_exposure": sector_exposure, "country_exposure": country_exposure,
        "benchmark": benchmark, "points": chart_points(stats["portfolio_values"]),
        "rebalance": {"every": rebalance_every, "cagr": rebalanced_cagr, "max_drawdown": rebalanced_dd,
                      "points": chart_points(rebalance_curve)},
        "stress": stress, "projection": projection,
        "notes": ["Sector and geographic exposures use provider quote profile metadata when supplied; missing metadata is grouped as Unavailable rather than estimated.",
                  "Risk contribution uses historical covariance of aligned daily returns.",
                  "Rebalancing simulation ignores taxes and uses shared observation dates; historical stress shocks are hypothetical.",
                  "Monte Carlo projections are seeded hypothetical paths, not forecasts."],
    }


def _extract_number(value):
    if value is None:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", str(value).replace(",", ""))
    return float(match.group()) if match else None


def generate_exercise(kind, args, uid):
    """Build and freeze a deterministic exercise from sourced data. Returns exercise id."""
    if kind == "daily":
        kinds = ("percent_change", "volatility", "drawdown", "inflation", "fx", "orderbook")
        seed = date.today().toordinal()
        kind = kinds[seed % len(kinds)]
    if kind == "percent_change":
        symbol = (args.get("symbol") or "AAPL").strip().upper()
        start, end = _date_range(args, 30)
        bars, meta = fetch_history(symbol, start, end, args.get("asset_class") or None, True)
        first, last = bars[0], bars[-1]
        answer = (last["close_cents"] - first["close_cents"]) / first["close_cents"] * 100
        frozen = {"symbol": symbol, "start_date": first["trade_date"], "end_date": last["trade_date"],
                  "start_close": first["close_cents"] / 100, "end_close": last["close_cents"] / 100,
                  "currency": meta.get("currency")}
        prompt = (f"Using the frozen sourced closes, calculate the percentage change in {symbol} from "
                  f"{first['trade_date']} to {last['trade_date']}. Enter a percentage rounded to 2 decimals.")
        explanation = (f"Percentage change = (end − start) ÷ start × 100 = ({frozen['end_close']} − "
                       f"{frozen['start_close']}) ÷ {frozen['start_close']} × 100 = {answer:.2f}%.")
        tol = 0.05
    elif kind in ("volatility", "drawdown"):
        symbol = (args.get("symbol") or "BTC-USD").strip().upper()
        start, end = _date_range(args, 90)
        bars, meta = fetch_history(symbol, start, end, args.get("asset_class") or None, True)
        closes = [bar["close_cents"] for bar in bars]
        dates = [bar["trade_date"] for bar in bars]
        periods = 365 if infer_asset_class(symbol, args.get("asset_class") or None) == "crypto" else 252
        if kind == "volatility":
            answer = annualized_volatility(closes, periods) * 100
            prompt = (f"Using {len(closes)} frozen daily closes for {symbol} from {dates[0]} to {dates[-1]}, calculate "
                      f"annualised volatility (%). Enter a percentage rounded to 1 decimal (periods/year={periods}).")
            explanation = f"Annualised volatility = population standard deviation of daily returns × √{periods} = {answer:.1f}%."
        else:
            dd = max_drawdown(closes, dates)
            answer = dd["drawdown"] * 100
            prompt = (f"Using frozen closes for {symbol} from {dates[0]} to {dates[-1]}, calculate the maximum "
                      f"peak-to-trough drawdown (%). Enter a percentage rounded to 1 decimal.")
            explanation = f"Maximum drawdown = (peak {dd['peak_date']} − trough {dd['trough_date']}) ÷ peak = {answer:.1f}%."
        frozen = {"symbol": symbol, "dates": dates, "closes": [value / 100 for value in closes], "periods": periods}
        tol = 0.2
    elif kind == "inflation":
        start, end = _date_range(args, 3650)
        result = engine().macro("fred", series_id=(args.get("series") or "CPIAUCSL").strip().upper(), start=start, end=end)
        rows = [row for row in result["data"]["observations"] if row.get("value") is not None]
        if len(rows) < 2:
            raise InvalidInput("Not enough inflation observations.")
        first, last = rows[0], rows[-1]
        answer = (last["value"] / first["value"] - 1) * 100
        frozen = {"series": result["data"]["series_id"], "first": first, "last": last}
        prompt = (f"Using frozen CPI observations for {frozen['series']}, calculate cumulative inflation (%) from "
                  f"{first['date']} ({first['value']}) to {last['date']} ({last['value']}). Round to 2 decimals.")
        explanation = f"Cumulative inflation = ({last['value']} ÷ {first['value']} − 1) × 100 = {answer:.2f}%."
        meta = result["meta"]
        tol = 0.05
    elif kind == "fx":
        pair = (args.get("pair") or "USD/EUR").strip().upper()
        start, end = _date_range(args, 30)
        bars, meta = fetch_history(pair, start, end, "forex", adjusted=False)
        first, last = bars[0], bars[-1]
        answer = (last["close_cents"] / first["close_cents"] - 1) * 100
        frozen = {"pair": pair, "start_date": first["trade_date"], "start_rate": first["close_cents"] / 100,
                  "end_date": last["trade_date"], "end_rate": last["close_cents"] / 100}
        prompt = (f"Using frozen {pair} reference rates from {frozen['start_date']} to {frozen['end_date']}, "
                  f"calculate the percentage change. Round to 2 decimals.")
        explanation = f"Percentage change = ({frozen['end_rate']} ÷ {frozen['start_rate']} − 1) × 100 = {answer:.2f}%."
        tol = 0.05
    elif kind == "valuation":
        first_symbol = (args.get("first") or "AAPL").strip().upper()
        second_symbol = (args.get("second") or "MSFT").strip().upper()

        def pe(symbol):
            quote = engine().quote(symbol, "stock")["data"]
            fin = engine().financials(symbol, "income", "annual")["data"]["statements"]
            items = _field_items(fin)
            ni = _pick(items, "Net Income", "NetIncomeLoss")
            cap = quote.get("market_cap")
            if cap is None and quote.get("price") and quote.get("shares_outstanding"):
                cap = quote["price"] * quote["shares_outstanding"]
            if cap is None or not ni or ni <= 0:
                raise InvalidInput(f"P/E for {symbol} cannot be computed from available data.")
            return cap / ni, cap, ni, engine().quote(symbol, "stock")["meta"], engine().financials(symbol, "income", "annual")["meta"]

        pe1, cap1, ni1, qm1, fm1 = pe(first_symbol)
        pe2, cap2, ni2, qm2, fm2 = pe(second_symbol)
        answer_symbol = first_symbol if pe1 < pe2 else second_symbol
        frozen = {"symbols": [first_symbol, second_symbol],
                  "valuation": {first_symbol: {"pe": pe1, "market_cap": cap1, "net_income": ni1},
                                second_symbol: {"pe": pe2, "market_cap": cap2, "net_income": ni2}}}
        prompt = (f"Using frozen valuations, which company has the lower P/E ratio: {first_symbol} or {second_symbol}?")
        explanation = (f"{first_symbol} P/E = {pe1:.2f}; {second_symbol} P/E = {pe2:.2f}. "
                       f"{answer_symbol} has the lower P/E. Lower is not automatically better; compare growth, risk and accounting.")
        meta = {**qm1, **fm1}
        return _store_exercise(uid, "valuation", prompt, frozen, answer_symbol, explanation,
                               {"quote": source_summary(qm1), "financials": source_summary(fm1),
                                "second": {"quote": source_summary(qm2), "financials": source_summary(fm2)}},
                               choices=[first_symbol, second_symbol])
    elif kind == "orderbook":
        symbol = (args.get("symbol") or "BTC").strip().upper()
        result = engine().order_book(symbol, 10)
        asks = result["data"].get("asks") or []
        bids = result["data"].get("bids") or []
        if not asks or not bids:
            raise InvalidInput("Provider returned no order book levels.")
        best_ask = float(asks[0][0])
        best_bid = float(bids[0][0])
        answer = (best_ask - best_bid) / ((best_ask + best_bid) / 2) * 100
        frozen = {"symbol": symbol, "best_bid": best_bid, "best_ask": best_ask, "asks": asks[:3], "bids": bids[:3]}
        prompt = (f"Using the frozen order book, calculate the quoted bid-ask spread as a percentage of the midpoint: "
                  f"(ask − bid) ÷ midpoint × 100. Round to 3 decimals.")
        explanation = (f"Midpoint = ({best_ask} + {best_bid}) ÷ 2; spread % = ({best_ask} − {best_bid}) ÷ midpoint × 100 "
                       f"= {answer:.3f}%.")
        return _store_exercise(uid, "orderbook", prompt, frozen, str(round(answer, 3)), explanation,
                               source_summary(result["meta"]))
    else:
        raise InvalidInput("Choose a supported exercise type.")
    answer_text = f"{answer:.6f}"
    return _store_exercise(uid, kind, prompt, frozen, answer_text,
                           explanation, source_summary(meta), tolerance=tol)


def _store_exercise(uid, kind, prompt, frozen, answer, explanation, source, tolerance=None, choices=None):
    payload = json.dumps({"frozen": frozen, "tolerance": tolerance or 0, "choices": choices}, sort_keys=True)
    source_json = json.dumps(source, sort_keys=True)
    fingerprint = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    connection = get_db()
    with connection:
        exercise_id = connection.execute(
            "INSERT INTO market_exercises (user_id, kind, prompt, payload_json, answer, explanation, source_json, "
            "source_fingerprint) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (uid, kind, prompt, payload, str(answer), explanation, source_json, fingerprint),
        ).lastrowid
    return exercise_id


def _check_answer(exercise, given):
    payload = json.loads(exercise["payload_json"])
    if payload.get("choices"):
        return str(given).strip() == str(exercise["answer"]).strip()
    try:
        supplied = float(str(given).strip())
        expected = float(exercise["answer"])
    except (TypeError, ValueError):
        return False
    return abs(supplied - expected) <= max(float(payload.get("tolerance") or 0), 1e-9)


@real_labs.get("/exercises")
def exercises():
    connection = get_db()
    history = connection.execute(
        "SELECT e.id, e.kind, e.prompt, e.created_at, "
        "(SELECT correct FROM market_exercise_attempts a WHERE a.exercise_id = e.id AND a.user_id = ? ORDER BY a.id DESC LIMIT 1) AS last_correct "
        "FROM market_exercises e WHERE e.user_id = ? ORDER BY e.id DESC LIMIT 20", (g.user["id"], g.user["id"]),
    ).fetchall()
    skills = {row["activity"]: row for row in connection.execute(
        "SELECT activity, attempts, mastered FROM skill_progress WHERE user_id = ? AND activity LIKE 'real-exercise:%'",
        (g.user["id"],))}
    return render_template("real_exercises.html", history=history, skills=skills)


@real_labs.post("/exercises/generate")
def generate():
    kind = request.form.get("kind") or "daily"
    try:
        exercise_id = generate_exercise(kind, request.form, g.user["id"])
        if exercise_id is None:
            flash("Exercise generated.", "success")
            exercise_id = get_db().execute(
                "SELECT id FROM market_exercises WHERE user_id = ? ORDER BY id DESC LIMIT 1", (g.user["id"],),
            ).fetchone()["id"]
        return redirect(url_for("real_labs.exercise", exercise_id=exercise_id), code=303)
    except (MarketDataError, InvalidInput, ValueError) as error:
        flash(f"Could not generate exercise from real data: {error}", "error")
        return redirect(url_for("real_labs.exercises"), code=303)


@real_labs.route("/exercises/<int:exercise_id>", methods=["GET", "POST"])
def exercise(exercise_id):
    connection = get_db()
    row = connection.execute(
        "SELECT * FROM market_exercises WHERE id = ? AND user_id = ?", (exercise_id, g.user["id"]),
    ).fetchone()
    if row is None:
        abort(404)
    feedback = None
    if request.method == "POST":
        given = request.form.get("answer", "").strip()[:100]
        correct = _check_answer(row, given)
        with connection:
            connection.execute(
                "INSERT INTO market_exercise_attempts (exercise_id, user_id, answer, correct) VALUES (?, ?, ?, ?)",
                (exercise_id, g.user["id"], given, 1 if correct else 0),
            )
        record_skill(connection, g.user["id"], f"real-exercise:{row['kind']}", correct)
        feedback = {"correct": correct, "given": given, "answer": row["answer"], "explanation": row["explanation"]}
    payload = json.loads(row["payload_json"])
    source = json.loads(row["source_json"])
    return render_template("real_exercise.html", exercise=row, payload=payload, source=source, feedback=feedback)


@real_labs.get("/india")
def india():
    args = request.args
    result = error = None
    if args.get("run") == "1":
        result, error = safe(lambda: india_context(args))
        if not error:
            record_real_activity("real-lab:india", True)
    return render_template("real_india.html", args=args, result=result, error=error)


def _ist_session(day_text, time_text):
    try:
        day = date.fromisoformat(day_text)
        hour, minute = (int(part) for part in time_text.split(":", 1))
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError
    except ValueError as error:
        raise InvalidInput("Enter a valid date and time.") from error
    minutes = hour * 60 + minute
    weekend = day.weekday() >= 5
    open_session = (not weekend) and (9 * 60 + 15 <= minutes < 15 * 60 + 30)
    return {
        "date": day.isoformat(), "time_ist": time_text, "weekday": day.strftime("%A"),
        "scheduled_open": open_session, "weekend": weekend,
        "note": "Scheduled NSE/BSE equity session hours are 09:15–15:30 IST on weekdays. Exchange holidays require official calendar verification.",
    }


def india_context(args):
    symbols = [item.strip().upper() for item in (args.get("symbols") or "^NSEI, ^BSESN, RELIANCE.NS, INFY.NS").split(",")
               if item.strip()][:6]
    quotes = []
    errors = []
    for symbol in symbols:
        try:
            kind = "index" if symbol.startswith("^") else "stock"
            result = engine().quote(symbol, kind)
            quotes.append({"symbol": symbol, "data": result["data"], "meta": source_summary(result["meta"]),
                           "freshness_label": "real-time" if result["meta"].get("realtime") else
                           "delayed/EOD" if result["meta"].get("delayed") else result["meta"].get("market_status")})
        except MarketDataError as error:
            errors.append(f"{symbol}: {error}")
    fund = None
    fund_error = None
    scheme = (args.get("scheme") or "").strip()
    try:
        if scheme:
            if scheme.isdigit():
                code = scheme
            else:
                found = engine().search(scheme, "mutual_fund")
                if not found["data"]:
                    raise InvalidData("No mutual fund scheme matched the search.")
                code = found["data"][0]["symbol"]
            quote = engine().quote(code, "mutual_fund")
            start, end = _date_range(args, 730)
            bars, meta = fetch_history(code, start, end, "mutual_fund", adjusted=False)
            monthly = numbered(args.get("sip") or 5000, "Monthly SIP (INR)", 1, 10_000_000)
            by_month = {}
            for bar in bars:
                by_month.setdefault(bar["trade_date"][:7], bar)
            units = sum(monthly / (bar["close_cents"] / 100) for bar in by_month.values() if bar["close_cents"] > 0)
            final_nav = bars[-1]["close_cents"] / 100
            fund = {
                "code": code, "quote": quote["data"], "quote_source": source_summary(quote["meta"]),
                "history_source": source_summary(meta), "start": start, "end": end,
                "months": len(by_month), "sip": monthly, "units": units, "invested": monthly * len(by_month),
                "final_nav": final_nav, "final_value": units * final_nav,
                "gain": units * final_nav - monthly * len(by_month),
                "points": chart_points([bar["close_cents"] for bar in bars]),
            }
    except MarketDataError as error:
        fund_error = str(error)
    conversion = None
    conversion_error = None
    try:
        base = (args.get("base") or "USD").strip().upper()
        quote = (args.get("quote") or "INR").strip().upper()
        amount = numbered(args.get("amount") or 100, "Amount", 0.01, 100_000_000)
        conv = engine().convert(amount, base, quote)
        conversion = {"data": conv["data"], "source": source_summary(conv["meta"])}
    except (MarketDataError, InvalidInput) as error:
        conversion_error = str(error)
    session = _ist_session(args.get("session_date") or date.today().isoformat(), args.get("session_time") or "10:00")
    return {
        "headline": "Indian financial markets laboratory", "quotes": quotes, "quote_errors": errors,
        "mutual_fund": fund, "fund_error": fund_error, "conversion": conversion,
        "conversion_error": conversion_error, "session": session,
        "notes": ["NSE/BSE index symbols use Yahoo/Twelve conventions such as ^NSEI, ^BSESN and .NS/.BO exchange suffixes.",
                  "Mutual fund NAV data comes from MFAPI (AMFI-sourced) in INR.",
                  "Exchange-specific charges, taxes and regulations are displayed only where verified and sourced; this page does not assert a fee schedule.",
                  "Scheduled hours are shown for education; holidays and special sessions must be checked against official exchange notices."],
    }


class InvalidData(InvalidInput):
    pass


@real_labs.get("/scenarios")
def scenarios():
    cards = scenario_cards(get_db())
    return render_template("real_scenarios.html", cards=cards, scenarios=SCENARIOS)
