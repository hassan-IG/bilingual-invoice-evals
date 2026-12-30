"""Deterministic scoring for Arabic and English invoice extraction."""

import json
import re
from datetime import date
from pathlib import Path

FIELDS = ("invoice_id", "issue_date", "currency", "subtotal", "tax", "total")
MONEY = FIELDS[3:]
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
DIRECTION = dict.fromkeys(map(ord, "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"))
SEPARATORS = str.maketrans("٬٫", ",.")
PRICE = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,2})?")


def unique_keys(pairs):
    obj = {}
    for key, val in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key {key!r}")
        obj[key] = val
    return obj


def reject_constant(value):
    raise ValueError(f"invalid JSON constant {value}")


def read_json(path: Path):
    """Reject ambiguous input instead of silently overwriting duplicate IDs."""
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys,
                      parse_constant=reject_constant)


def normalize(field: str, raw: str) -> str:
    value = raw.translate(DIRECTION).translate(DIGITS).strip()
    if not value:
        raise ValueError("Empty value")
    if field in MONEY:
        price = value.translate(SEPARATORS)
        if len(price) > 64 or not PRICE.fullmatch(price):
            raise ValueError("Invalid amount or grouping")
        whole, _, fraction = price.replace(",", "").partition(".")
        return f"{int(whole)}.{fraction.ljust(2, '0')}"
    if field == "issue_date":
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("Expected YYYY-MM-DD")
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            raise ValueError("Invalid calendar date") from None
    if field == "currency":
        if not re.fullmatch("[a-zA-Z]{3}", value):
            raise ValueError("Expected a three-letter currency code")
        return value.upper()
    if field == "invoice_id":
        return value
    raise ValueError(f"unknown field {field}")


def balanced(values: dict) -> bool | None:
    """Amounts are normalized first. Use integer minor units for exact addition."""
    if not all(k in values for k in MONEY):
        return None
    net, tax, total = (int(values[k].replace(".", "")) for k in MONEY)
    return net + tax == total


def validate(cases: list) -> None:
    if not isinstance(cases, list) or not cases:
        raise ValueError("cases must be a nonempty list")
    seen = set()
    for i, case in enumerate(cases, 1):
        if not isinstance(case, dict) or set(case) != {"id", "language", "text", "challenge", "expected"}:
            raise ValueError(f"case {i} has an invalid schema")
        key = case["id"]
        if (not isinstance(key, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", key)
                or key in seen):
            raise ValueError(f"invalid or duplicate case ID at position {i}")
        seen.add(key)
        if case["language"] not in ("ar", "en", "mixed"):
            raise ValueError(f"{key} has an invalid language")
        if not all(isinstance(case[k], str) and case[k].strip() for k in ("text", "challenge")):
            raise ValueError(f"{key} needs invoice text and a challenge")
        answer = case["expected"]
        if not isinstance(answer, dict) or set(answer) != set(FIELDS):
            raise ValueError(f"{key} needs exactly the six expected fields")
        for field, value in answer.items():
            if not isinstance(value, str) or normalize(field, value) != value:
                raise ValueError(f"{key}.{field} needs a canonical string")
        if not balanced(answer):
            raise ValueError(f"{key} has inconsistent expected amounts")


def score_case(case: dict, predicted: dict, missing: bool) -> dict:
    key = case["id"]
    if not isinstance(predicted, dict):
        raise ValueError(f"{key} must be a JSON object")
    unknown = set(predicted).difference(FIELDS)
    if unknown:
        raise ValueError(f"{key} has unknown fields {sorted(unknown)!r}")
    errors, cleaned = {}, {}
    for field in FIELDS:
        value = predicted.get(field)
        if value is None:
            errors[field] = "Missing invoice" if missing else "Missing field"
            continue
        if not isinstance(value, str):
            raise ValueError(f"{key}.{field} must be a string or null")
        try:
            cleaned[field] = normalize(field, value)
        except ValueError as exc:
            errors[field] = str(exc)
            continue
        if cleaned[field] != case["expected"][field]:
            errors[field] = "Value differs"
    return {**case, "predicted": predicted, "missing": missing, "errors": errors,
            "balanced": balanced(cleaned)}


def score(cases: list, predictions: dict) -> dict:
    validate(cases)
    if not isinstance(predictions, dict):
        raise ValueError("predictions must be a JSON object keyed by case ID")
    unknown = set(predictions).difference(c["id"] for c in cases)
    if unknown:
        raise ValueError(f"unknown case IDs {sorted(unknown)!r}")
    rows = [score_case(c, predictions.get(c["id"], {}), c["id"] not in predictions)
            for c in cases]
    by_language = {}
    for row in rows:
        group = by_language.setdefault(row["language"], {
            "correct_fields": 0, "total_fields": 0,
            "perfect_invoices": 0, "total_invoices": 0,
        })
        group["total_fields"] += len(FIELDS)
        group["correct_fields"] += len(FIELDS) - len(row["errors"])
        group["total_invoices"] += 1
        group["perfect_invoices"] += int(not row["errors"])
    correct = {f: sum(f not in r["errors"] for r in rows) for f in FIELDS}
    return {
        "fields": list(FIELDS),
        "summary": {
            "correct_fields": sum(correct.values()),
            "total_fields": len(rows) * len(FIELDS),
            "perfect_invoices": sum(not r["errors"] for r in rows),
            "total_invoices": len(rows),
            "missing_invoices": sum(r["missing"] for r in rows),
            "correct_by_field": correct,
            "by_language": by_language,
            "balanced": sum(r["balanced"] is True for r in rows),
            "unbalanced": sum(r["balanced"] is False for r in rows),
            "balance_unknown": sum(r["balanced"] is None for r in rows),
        },
        "cases": rows,
    }


def changes(previous: dict, current: dict) -> dict:
    """Identify individual regressions even when total accuracy improves."""
    def misses(result):
        return {row["id"] + "." + f for row in result["cases"] for f in row["errors"]}

    before, after = misses(previous), misses(current)
    return {"fixed": sorted(before - after), "regressed": sorted(after - before)}
