"""Strict local dataset decoding shared by CSV and JSON importers."""

import csv
import io
import json
from decimal import Decimal, InvalidOperation

MAX_BYTES = 2_000_000
MAX_ROWS = 20_000
NUMERIC_FIELDS = {"open", "high", "low", "close", "volume", "dividend"}
FORMATS = ("csv", "json")


def choose_format(filename):
    suffix = filename.rsplit(".", 1)[-1].casefold() if "." in filename else ""
    if suffix not in FORMATS:
        raise ValueError("Choose a CSV or JSON file.")
    return suffix


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON objects must have unique keys.")
        result[key] = value
    return result


def dataset_rows(data, header, file_format):
    if len(data) > MAX_BYTES:
        raise ValueError("Dataset files must be 2 MB or smaller.")
    try:
        source = data.decode("utf-8-sig")
    except UnicodeError as error:
        raise ValueError("Datasets must be valid UTF-8.") from error
    if file_format == "csv":
        try:
            reader = csv.reader(io.StringIO(source, newline=""), strict=True)
            if next(reader, None) != header:
                raise ValueError("Expected CSV columns: " + ", ".join(header))
            for index, row in enumerate(reader):
                if index >= MAX_ROWS or len(row) != len(header):
                    raise ValueError(f"Line {reader.line_num}: too many rows or unexpected column count.")
                yield f"Line {reader.line_num}", row
        except csv.Error as error:
            raise ValueError("Dataset must be valid CSV.") from error
    elif file_format == "json":
        try:
            records = json.loads(source, parse_float=Decimal, object_pairs_hook=unique_keys)
        except (json.JSONDecodeError, RecursionError, InvalidOperation) as error:
            raise ValueError("Dataset must be a valid JSON array of records.") from error
        if not isinstance(records, list) or len(records) > MAX_ROWS:
            raise ValueError(f"Enter a JSON array containing no more than {MAX_ROWS} records.")
        expected = set(header)
        for index, record in enumerate(records, 1):
            if not isinstance(record, dict) or record.keys() != expected:
                raise ValueError(f"Record {index}: expected fields " + ", ".join(header) + ".")
            fields = []
            for key in header:
                value = record[key]
                if isinstance(value, str) or (key in NUMERIC_FIELDS and type(value) in (int, Decimal)):
                    fields.append(str(value))
                else:
                    raise ValueError(f"Record {index}: invalid value type for {key}.")
            yield f"Record {index}", fields
    else:
        raise ValueError("Choose a supported dataset format.")
