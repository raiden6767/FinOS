"""Bridge provider OHLCV into the existing replay and backtest import pipeline."""

import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

import click

from .base import InvalidRequest, NoDataError, ProviderError
from ..catalog import validate_source
from ..db import get_db
from ..history import import_history

HISTORY_FIELDS = ["symbol", "venue", "asset_class", "date", "open", "high", "low", "close", "volume"]
REPLAY_CLASSES = {"equity": "equity", "stock": "equity", "etf": "etf"}


def _price(value):
    number = Decimal(str(value))
    if number <= 0:
        raise InvalidRequest("OHLC prices must be positive.")
    return number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _volume(value):
    if value is None:
        raise InvalidRequest("The provider returned no volume; replay and backtests require reported volume.")
    number = Decimal(str(value))
    if number < 0:
        raise InvalidRequest("Volume cannot be negative.")
    return int(number.to_integral_value(rounding=ROUND_HALF_UP))


def dataset_rows(result, symbol, venue, asset_class, retrieved_on, max_rows=20_000):
    """Convert a provider history envelope into strict rows accepted by history.parse_history."""
    meta = result.get("meta") or {}
    if meta.get("is_synthetic"):
        raise InvalidRequest("Synthetic data cannot be imported as real provider history.")
    kind = "crypto" if str(asset_class).lower() == "crypto" and str(venue).upper() == "CRYPTO" else REPLAY_CLASSES.get(str(asset_class or "equity").lower())
    if kind is None:
        raise InvalidRequest("Replay/backtest imports currently accept USD equity, ETF, or crypto (venue CRYPTO) identities.")
    if (meta.get("currency") or "").upper() != "USD":
        raise InvalidRequest("Replay/backtest imports require USD bars; convert the series to USD first.")
    try:
        cutoff = date.fromisoformat(str(retrieved_on))
    except ValueError as error:
        raise InvalidRequest("retrieved_on must use YYYY-MM-DD format.") from error
    if cutoff.isoformat() != str(retrieved_on) or cutoff > datetime.now(timezone.utc).date():
        raise InvalidRequest("retrieved_on must be a valid date that is not in the future.")
    rows = []
    seen = set()
    for bar in result.get("data") or []:
        if not isinstance(bar, dict):
            continue
        day = str(bar.get("date") or "")
        if len(day) != 10:
            raise InvalidRequest("Replay/backtest imports require daily bars only.")
        try:
            parsed_day = date.fromisoformat(day)
        except ValueError as error:
            raise InvalidRequest("Provider bar dates must use YYYY-MM-DD format.") from error
        if parsed_day.isoformat() != day or parsed_day > cutoff:
            raise InvalidRequest("Bar date is invalid or after the retrieval date; refusing look-ahead data.")
        key = (symbol.upper(), venue.upper(), kind, day)
        if key in seen:
            raise InvalidRequest(f"Duplicate provider bar for {symbol} on {day}.")
        seen.add(key)
        opening, high, low, close = (_price(bar.get(field)) for field in ("open", "high", "low", "close"))
        if not (low <= min(opening, close) <= max(opening, close) <= high):
            raise InvalidRequest(f"Inconsistent OHLC values from provider for {symbol} on {day}.")
        volume = _volume(bar.get("volume"))
        rows.append({
            "symbol": symbol.upper(),
            "venue": venue.upper(),
            "asset_class": kind,
            "date": day,
            "open": f"{opening:.2f}",
            "high": f"{high:.2f}",
            "low": f"{low:.2f}",
            "close": f"{close:.2f}",
            "volume": str(volume),
        })
    if not rows:
        raise NoDataError("Provider history contained no usable daily bars.")
    if len(rows) > max_rows:
        raise InvalidRequest(f"Import at most {max_rows} daily bars per batch.")
    rows.sort(key=lambda row: (row["date"], row["symbol"], row["venue"]))
    return rows


def result_to_json_bytes(rows):
    dataset = [{field: row[field] for field in HISTORY_FIELDS} for row in rows]
    return json.dumps(dataset, separators=(",", ":")).encode("utf-8")


def convert_history_currency(engine, result, target="USD"):
    """Convert OHLCV bars into ``target`` using daily FX rates available on or before each bar."""
    target = str(target or "USD").upper()
    meta = result.get("meta") or {}
    currency = str(meta.get("currency") or "").upper()
    if not currency or currency == target:
        return result
    bars = result.get("data") or []
    if not bars:
        raise NoDataError("No history bars to convert.")
    start, end = bars[0]["date"][:10], bars[-1]["date"][:10]
    lookback = (date.fromisoformat(start) - timedelta(days=7)).isoformat()
    try:
        fx = engine.history(currency + target, lookback, end, interval="1d", adjusted=False, asset_class="forex")
    except Exception as error:  # noqa: BLE001
        raise ProviderError("currency_conversion", f"could not fetch {currency}/{target} rates") from error
    rates = [(str(item["date"])[:10], float(item["close"])) for item in fx["data"] if item.get("close")]
    if not rates:
        raise NoDataError(f"No {currency}/{target} conversion rates were available.")
    converted = []
    rate_rows = sorted(rates)
    index = 0
    latest = None
    for bar in bars:
        day = str(bar["date"])[:10]
        while index < len(rate_rows) and rate_rows[index][0] <= day:
            latest = rate_rows[index][1]
            index += 1
        if latest is None:
            raise NoDataError(f"No {currency}/{target} rate on or before {day}.")
        converted.append({
            **bar,
            "open": round(float(bar["open"]) * latest, 4),
            "high": round(float(bar["high"]) * latest, 4),
            "low": round(float(bar["low"]) * latest, 4),
            "close": round(float(bar["close"]) * latest, 4),
        })
    new_meta = dict(meta)
    new_meta.update({
        "currency": target, "converted_from": currency,
        "conversion_source": fx["meta"].get("provider"),
        "conversion_note": f"Converted daily bars using {currency}/{target} rates dated on or before each bar.",
    })
    return {"data": converted, "meta": new_meta}


def import_result(connection, result, symbol, venue, asset_class="equity", retrieved_on=None, *,
                  source_url=None, permission_note=None, dry_run=False, audit=None):
    meta = result.get("meta") or {}
    provider_name = str(meta.get("provider") or "provider")
    retrieved = retrieved_on or datetime.now(timezone.utc).date().isoformat()
    rows = dataset_rows(result, symbol, venue, asset_class, retrieved)
    data = result_to_json_bytes(rows)
    attribution = str(meta.get("attribution") or "").strip()[:500]
    note = (permission_note or meta.get("license") or
            "Provider-sourced data imported under the provider's published terms.").strip()[:500]
    url = source_url or _default_source_url(provider_name, meta)
    validate_source(url, retrieved, note)
    return import_history(
        connection, data, url, retrieved, note, dry_run, audit=audit, file_format="json",
        provider=provider_name, adjusted=bool(meta.get("adjusted")), currency="USD",
        source_attribution=attribution,
    )


def _default_source_url(provider_name, meta):
    known = {
        "twelve_data": "https://twelvedata.com/terms",
        "finnhub": "https://finnhub.io/terms-of-service",
        "yahoo": "https://finance.yahoo.com/quote/",
        "binance": "https://www.binance.com/en/terms",
        "kraken": "https://www.kraken.com/legal",
        "coinbase": "https://www.coinbase.com/legal/user_agreement",
        "frankfurter": "https://www.frankfurter.app/docs",
        "sec_edgar": "https://www.sec.gov/os/accessing-edgar-data",
        "world_bank": "https://data.worldbank.org",
        "treasury": "https://fiscaldata.treasury.gov/api-documentation/",
        "defillama": "https://defillama.com/pro-api",
        "fear_greed": "https://alternative.me/crypto/fear-and-greed-index/",
        "mfapi": "https://www.mfapi.in",
    }
    return known.get(provider_name, f"https://{provider_name.replace('_', '-')}.example.invalid/provider")


def fetch_and_import(connection, engine, symbol, venue, asset_class="equity", *, start, end,
                     retrieved_on=None, adjusted=False, provider=None, target_currency="USD",
                     source_url=None, permission_note=None, dry_run=False, audit=None):
    """Fetch daily provider history, convert to USD when needed, and import for replay/backtests."""
    kind = "crypto" if str(asset_class).lower() == "crypto" and str(venue).upper() == "CRYPTO" else REPLAY_CLASSES.get(str(asset_class or "equity").lower())
    if kind is None:
        raise InvalidRequest("Replay/backtest imports currently accept USD equity, ETF, or crypto (venue CRYPTO) identities.")
    result = engine.history(symbol, start, end, interval="1d", adjusted=adjusted,
                            asset_class=kind, provider=provider)
    result = convert_history_currency(engine, result, target_currency)
    retrieved = retrieved_on or datetime.now(timezone.utc).date().isoformat()
    return import_result(
        connection, result, symbol, venue, kind, retrieved,
        source_url=source_url, permission_note=permission_note, dry_run=dry_run, audit=audit,
    )


def register_market_data_cli(app):
    @app.cli.command("fetch-history")
    @click.argument("symbol")
    @click.option("--venue", default="XNAS", show_default=True)
    @click.option("--asset-class", default="equity", show_default=True)
    @click.option("--start", required=True)
    @click.option("--end", required=True)
    @click.option("--provider", default=None)
    @click.option("--retrieved-on", default=None)
    @click.option("--adjusted", is_flag=True, help="Import adjusted prices (do not mix with dividend replay).")
    @click.option("--dry-run", is_flag=True)
    def fetch_history_command(symbol, venue, asset_class, start, end, provider, retrieved_on, adjusted, dry_run):
        """Fetch daily provider bars and import them into replay/backtests with provenance."""
        from .. import market_data_engine  # noqa: PLC0415

        engine = market_data_engine()
        try:
            message = fetch_and_import(
                get_db(), engine, symbol, venue, asset_class, start=start, end=end,
                retrieved_on=retrieved_on or date.today().isoformat(), adjusted=adjusted,
                provider=provider, dry_run=dry_run,
            )
        except Exception as error:  # noqa: BLE001 - CLI error output without secrets
            raise click.ClickException(str(error)) from error
        click.echo(message)

    @app.cli.command("provider-health")
    def provider_health_command():
        """Show configured market data providers and their last request status."""
        from .. import market_data_engine  # noqa: PLC0415

        for row in market_data_engine().provider_statuses():
            quota = (f" quota={row['quota_remaining']}/{row['quota_limit']}"
                     if row.get("quota_remaining") is not None else "")
            click.echo(f"{row['name']}: {row['status']} (configured={row['configured']}){quota}")
