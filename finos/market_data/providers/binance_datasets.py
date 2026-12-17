"""Binance public historical dataset downloads (keyless ZIP klines)."""

import csv
import io
import zipfile
from datetime import date, timedelta

from ..base import InvalidRequest, NoDataError, ProviderError
from .base import Provider, as_float, bar
from .binance import binance_symbol

BASE = "https://data.binance.vision/data/spot"
INTERVALS = {"1m", "5m", "15m", "30m", "1h", "4h", "1d", "1wk", "1mo"}
MAX_CHUNKS = 60


def _month_starts(start, end):
    current = date.fromisoformat(start).replace(day=1)
    final = date.fromisoformat(end)
    while current <= final:
        yield current
        current = (current.replace(day=28) + timedelta(days=4)).replace(day=1)


def parse_kline_zip(content, start=None, end=None):
    """Parse a Binance Vision kline ZIP into normalized bars."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as error:
        raise ProviderError("binance_datasets", "downloaded dataset was not a valid ZIP archive") from error
    names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
    if not names:
        raise ProviderError("binance_datasets", "dataset ZIP contained no CSV file")
    bars = []
    text = archive.read(names[0]).decode("utf-8-sig", "replace")
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 6:
            continue
        stamp = row[0].strip()
        if not stamp.replace(".", "", 1).isdigit():
            continue  # header row
        try:
            milliseconds = float(stamp) > 10_000_000_000
            from datetime import datetime, timezone  # noqa: PLC0415

            seconds = float(stamp) / (1000 if milliseconds else 1)
            day = datetime.fromtimestamp(seconds, tz=timezone.utc).date().isoformat()
            if start and day < start:
                continue
            if end and day > end:
                continue
            bars.append(bar(day, row[1], row[2], row[3], row[4], row[5]))
        except (ValueError, OverflowError, OSError):
            continue
    unique = {}
    for item in bars:
        unique[item["date"]] = item
    return sorted(unique.values(), key=lambda item: item["date"])


class BinanceDatasetsProvider(Provider):
    name = "binance_datasets"
    label = "Binance Historical Public Datasets"
    homepage = "https://data.binance.vision"
    env_vars = ()
    requires_key = False
    capabilities = ("history",)
    attribution = "Historical kline archives from Binance public data (data.binance.vision)."
    license_note = "Public historical archives; verify Binance terms before redistribution or commercial use."
    rate_limit = (20, 60.0)
    timeout = 30
    max_retries = 1

    def probe(self):
        content = self._bytes(f"{BASE}/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-2024-01.zip")
        return self.result({"ok": bool(content)}, market_status="eod", currency="USDT")

    def history(self, symbol, start, end, interval="1d", adjusted=True, asset_class=None):
        start, end = self.require_range(start, end)
        if interval not in INTERVALS:
            raise InvalidRequest("Unsupported interval for Binance datasets.")
        pair = binance_symbol(symbol)
        chunks = []
        if interval == "1d" and (date.fromisoformat(end) - date.fromisoformat(start)).days > 62:
            months = list(_month_starts(start, end))
            if len(months) > MAX_CHUNKS:
                raise InvalidRequest("Request a shorter date range for Binance monthly dataset downloads.")
            chunks = [f"{BASE}/monthly/klines/{pair}/{interval}/{pair}-{interval}-{month.strftime('%Y-%m')}.zip"
                      for month in months]
        else:
            day = date.fromisoformat(start)
            final = date.fromisoformat(end)
            days = []
            while day <= final:
                days.append(day)
                day += timedelta(days=1)
            if len(days) > MAX_CHUNKS:
                raise InvalidRequest("Request at most 60 daily archive files at a time.")
            chunks = [f"{BASE}/daily/klines/{pair}/{interval}/{pair}-{interval}-{item.isoformat()}.zip"
                      for item in days]
        bars = []
        for url in chunks:
            try:
                content = self._bytes(url)
            except ProviderError as error:
                if error.status_code == 404:
                    continue
                raise
            bars.extend(parse_kline_zip(content, start, end))
        unique = {item["date"]: item for item in bars}
        bars = sorted(unique.values(), key=lambda item: item["date"])
        if not bars:
            self.no_data(f"historical dataset bars for {pair}")
        return self.result(bars, currency="USDT", as_of=bars[-1]["date"], market_status="historical",
                           adjusted=False, interval=interval, archived=True,
                           adjustment_note="Binance Vision klines are unadjusted public archives.")
