"""Market data research page, provider settings and JSON API endpoints."""

from datetime import datetime, timezone

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, url_for

from .base import InvalidRequest, MarketDataError, MarketDataUnavailable, NoDataError, UnsupportedFeature
from .integration import convert_history_currency
from .. import instruments as identities

bp = Blueprint("market_data", __name__)


def _engine():
    engine = current_app.config.get("MARKET_DATA_ENGINE")
    if engine is not None:
        return engine
    from .. import market_data_engine  # noqa: PLC0415
    return market_data_engine()


def _flag(value, default=False):
    if value is None or value == "":
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _api_error(error, status=None):
    if isinstance(error, InvalidRequest):
        return jsonify(ok=False, error={"code": "invalid_request", "message": str(error)}), status or 400
    if isinstance(error, UnsupportedFeature):
        return jsonify(ok=False, error={"code": "unsupported_feature", "message": str(error)}), status or 400
    if isinstance(error, MarketDataUnavailable):
        return jsonify(ok=False, error={"code": "data_unavailable", "message": str(error), "is_synthetic": False},
                       attempts=error.attempts), status or 503
    if isinstance(error, NoDataError):
        return jsonify(ok=False, error={"code": "no_data", "message": str(error), "is_synthetic": False}), status or 404
    if isinstance(error, MarketDataError):
        return jsonify(ok=False, error={"code": "provider_error", "message": str(error), "is_synthetic": False}), status or 503
    current_app.logger.exception("market data request failed")
    return jsonify(ok=False, error={"code": "internal_error", "message": "The market data request failed."}), 500


def _api_guard():
    if g.user is None:
        return jsonify(ok=False, error={"code": "auth_required", "message": "Sign in."}), 401
    return None


@bp.before_request
def _protect_pages():
    if request.path.startswith("/api/"):
        return None
    if g.user is None:
        return redirect(url_for("login"))
    return None


def _convert_if_requested(engine, result, target):
    if target:
        result = convert_history_currency(engine, result, target)
    return result


def _research_request(engine):
    feature = request.args.get("feature", "quote")
    provider = request.args.get("provider", "").strip() or None
    symbol = request.args.get("symbol", "").strip()
    asset_class = request.args.get("asset_class", "").strip() or None
    if feature == "quote":
        return engine.quote(symbol, asset_class, request.args.get("currency", "").strip() or None, provider=provider)
    if feature == "history":
        result = engine.history(
            symbol, request.args.get("start", ""), request.args.get("end", ""),
            interval=request.args.get("interval", "1d"), adjusted=_flag(request.args.get("adjusted"), True),
            asset_class=asset_class, provider=provider,
        )
        return _convert_if_requested(engine, result, request.args.get("target_currency", "").strip().upper())
    if feature == "financials":
        return engine.financials(symbol, request.args.get("statement", "income"),
                                 request.args.get("period", "annual"), provider=provider)
    if feature == "news":
        return engine.news(symbol or None, request.args.get("limit", 10, type=int) or 10, provider=provider)
    if feature == "dividends":
        return engine.dividends(symbol, provider=provider)
    if feature == "splits":
        return engine.splits(symbol, provider=provider)
    if feature == "orderbook":
        return engine.order_book(symbol, request.args.get("limit", 20, type=int) or 20, provider=provider)
    if feature == "search":
        return engine.search(request.args.get("q", ""), asset_class, provider=provider)
    if feature == "convert":
        return engine.convert(request.args.get("amount", "1"), request.args.get("base", "USD"),
                              request.args.get("quote", "EUR"), request.args.get("date", "").strip() or None,
                              provider=provider)
    if feature == "macro":
        kind = request.args.get("macro_kind", "fred")
        if kind == "fred":
            return engine.macro("fred", series_id=request.args.get("series_id", "GDPC1"),
                                start=request.args.get("start") or None, end=request.args.get("end") or None,
                                provider=provider)
        if kind == "world_bank":
            return engine.macro("world_bank", indicator=request.args.get("indicator", "NY.GDP.MKTP.CD"),
                                country=request.args.get("country", "US"),
                                start=request.args.get("start") or None, end=request.args.get("end") or None)
        if kind == "treasury":
            return engine.macro("treasury", dataset=request.args.get("dataset", "debt_to_penny"),
                                start=request.args.get("start") or None, end=request.args.get("end") or None,
                                limit=request.args.get("limit", 100, type=int) or 100)
        if kind == "defillama":
            return engine.macro("defillama", action=request.args.get("action", "protocols"),
                                slug=request.args.get("slug") or None,
                                limit=request.args.get("limit", 50, type=int) or 50)
        if kind == "fear_greed":
            return engine.macro("fear_greed", limit=request.args.get("limit", 30, type=int) or 30)
        raise InvalidRequest("Choose a supported macro provider.")
    raise InvalidRequest("Choose a supported market data feature.")


@bp.get("/market-data")
@bp.get("/market-data/")
def research():
    result = error = None
    if request.args.get("feature"):
        try:
            result = _research_request(_engine())
        except MarketDataError as exc:
            error = str(exc)
    symbol = request.args.get("symbol", "").strip()
    return render_template(
        "market_data.html", result=result, error=error, args=request.args, now=datetime.now(timezone.utc).isoformat(),
        identity=identities.identity_metadata(symbol) if symbol else None,
        features=("quote", "history", "financials", "news", "dividends", "splits",
                  "orderbook", "search", "convert", "macro"),
    )


@bp.route("/market-data/providers", methods=["GET", "POST"])
def providers():
    engine = _engine()
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "check":
            name = request.form.get("provider", "").strip()
            names = [name] if name and name in engine.providers else None
            results = engine.check_providers(names)
            failed = [item for item in results if item["status"] not in ("ok", "unconfigured")]
            if failed:
                flash("Health check finished with failures: " + ", ".join(
                    f"{item['provider']} ({item['error']})" for item in failed), "error")
            else:
                flash(f"Health check completed for {len(results)} provider(s).", "success")
        elif action == "clear_cache":
            engine.clear_cache()
            flash("In-memory market data cache cleared.", "success")
        else:
            abort(400)
        return redirect(url_for("market_data.providers"), code=303)
    return render_template("provider_settings.html", health=engine.health(),
                           provider_names=[name for name in engine.order],
                           now=datetime.now(timezone.utc).isoformat())


# ---- JSON API ----------------------------------------------------------------
@bp.get("/api/market-data/health")
def api_health_root():
    guard = _api_guard()
    return guard or jsonify(ok=True, **(_engine().health()))


@bp.get("/api/market-data/quote")
def api_quote():
    guard = _api_guard()
    if guard:
        return guard
    try:
        result = _engine().quote(
            request.args.get("symbol", ""), request.args.get("asset_class") or None,
            request.args.get("currency") or None, provider=request.args.get("provider") or None,
        )
        return jsonify(ok=True, **result)
    except MarketDataError as exc:
        return _api_error(exc)


@bp.get("/api/market-data/history")
def api_history():
    guard = _api_guard()
    if guard:
        return guard
    engine = _engine()
    try:
        result = engine.history(
            request.args.get("symbol", ""), request.args.get("start", ""), request.args.get("end", ""),
            interval=request.args.get("interval", "1d"),
            adjusted=_flag(request.args.get("adjusted"), True),
            asset_class=request.args.get("asset_class") or None,
            provider=request.args.get("provider") or None,
        )
        target = (request.args.get("target_currency") or request.args.get("currency") or "").strip().upper()
        if target:
            result = convert_history_currency(engine, result, target)
        return jsonify(ok=True, **result)
    except MarketDataError as exc:
        return _api_error(exc)


@bp.get("/api/market-data/financials")
def api_financials():
    guard = _api_guard()
    if guard:
        return guard
    try:
        result = _engine().financials(
            request.args.get("symbol", ""), request.args.get("statement", "income"),
            request.args.get("period", "annual"), provider=request.args.get("provider") or None,
        )
        return jsonify(ok=True, **result)
    except MarketDataError as exc:
        return _api_error(exc)


@bp.get("/api/market-data/news")
def api_news():
    guard = _api_guard()
    if guard:
        return guard
    try:
        result = _engine().news(
            request.args.get("symbol") or None, request.args.get("limit", 10, type=int) or 10,
            provider=request.args.get("provider") or None,
        )
        return jsonify(ok=True, **result)
    except MarketDataError as exc:
        return _api_error(exc)


@bp.get("/api/market-data/dividends")
def api_dividends():
    guard = _api_guard()
    if guard:
        return guard
    try:
        result = _engine().dividends(request.args.get("symbol", ""), provider=request.args.get("provider") or None)
        return jsonify(ok=True, **result)
    except MarketDataError as exc:
        return _api_error(exc)


@bp.get("/api/market-data/splits")
def api_splits():
    guard = _api_guard()
    if guard:
        return guard
    try:
        result = _engine().splits(request.args.get("symbol", ""), provider=request.args.get("provider") or None)
        return jsonify(ok=True, **result)
    except MarketDataError as exc:
        return _api_error(exc)


@bp.get("/api/market-data/orderbook")
def api_orderbook():
    guard = _api_guard()
    if guard:
        return guard
    try:
        result = _engine().order_book(
            request.args.get("symbol", ""), request.args.get("limit", 20, type=int) or 20,
            provider=request.args.get("provider") or None,
        )
        return jsonify(ok=True, **result)
    except MarketDataError as exc:
        return _api_error(exc)


@bp.get("/api/market-data/search")
def api_search():
    guard = _api_guard()
    if guard:
        return guard
    try:
        result = _engine().search(
            request.args.get("q", ""), request.args.get("asset_class") or None,
            provider=request.args.get("provider") or None,
        )
        return jsonify(ok=True, **result)
    except MarketDataError as exc:
        return _api_error(exc)


@bp.get("/api/market-data/convert")
def api_convert():
    guard = _api_guard()
    if guard:
        return guard
    try:
        result = _engine().convert(
            request.args.get("amount", "1"), request.args.get("base", "USD"),
            request.args.get("quote", "EUR"), request.args.get("date") or None,
            provider=request.args.get("provider") or None,
        )
        return jsonify(ok=True, **result)
    except MarketDataError as exc:
        return _api_error(exc)


@bp.get("/api/market-data/macro")
def api_macro():
    guard = _api_guard()
    if guard:
        return guard
    engine = _engine()
    kind = request.args.get("kind", "fred")
    try:
        if kind == "fred":
            result = engine.macro("fred", series_id=request.args.get("series_id", "GDPC1"),
                                  start=request.args.get("start") or None, end=request.args.get("end") or None)
        elif kind == "world_bank":
            result = engine.macro("world_bank", indicator=request.args.get("indicator", "NY.GDP.MKTP.CD"),
                                  country=request.args.get("country", "US"),
                                  start=request.args.get("start") or None, end=request.args.get("end") or None)
        elif kind == "treasury":
            result = engine.macro("treasury", dataset=request.args.get("dataset", "debt_to_penny"),
                                  start=request.args.get("start") or None, end=request.args.get("end") or None,
                                  limit=request.args.get("limit", 100, type=int) or 100)
        elif kind == "defillama":
            result = engine.macro("defillama", action=request.args.get("action", "protocols"),
                                  slug=request.args.get("slug") or None,
                                  limit=request.args.get("limit", 50, type=int) or 50)
        elif kind == "fear_greed":
            result = engine.macro("fear_greed", limit=request.args.get("limit", 30, type=int) or 30)
        else:
            raise InvalidRequest("Choose kind=fred, world_bank, treasury, defillama or fear_greed.")
        return jsonify(ok=True, **result)
    except MarketDataError as exc:
        return _api_error(exc)


@bp.get("/api/market-data/providers")
def api_providers():
    guard = _api_guard()
    if guard:
        return guard
    engine = _engine()
    health = engine.health()
    return jsonify(ok=True, checked_at=health["checked_at"], providers=health["providers"],
                   cache=health["cache"], budgets=health["budgets"], fallback=health["fallback"])
