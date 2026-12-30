"""Score structured invoice predictions, export a blind test or run an offline demo."""

import argparse
import hashlib
import json
from pathlib import Path

from report import render_html
from scoring import changes, read_json, score, validate

DATASET = Path(__file__).resolve().parent / "data" / "cases.json"


def blind_ids(cases):
    # Keep labels and challenge names out of the model input. Stable across reordering.
    aliases = {}
    for case in cases:
        key = "doc-" + hashlib.sha256(case["text"].encode()).hexdigest()[:12]
        if key in aliases:
            raise ValueError("duplicate invoice text or document ID collision")
        aliases[key] = case["id"]
    return aliases


def export_inputs(cases):
    by_id = {c["id"]: c["text"] for c in cases}
    return {alias: by_id[real] for alias, real in blind_ids(cases).items()}


def predictions(path, cases):
    raw = read_json(path)
    if not isinstance(raw, dict):
        raise ValueError("use one JSON object keyed by document ID")
    aliases = blind_ids(cases)
    lookup = {}
    for key, values in raw.items():
        real = aliases.get(key, key)
        if real in lookup:
            raise ValueError(f"two predictions for {real}")
        lookup[real] = values
    return lookup


def demo(cases):
    # Four deliberate mistakes for the walkthrough. No model has been run.
    demo_values = {c["id"]: c["expected"].copy() for c in cases}
    examples = {
        "ar-discount": {"invoice_id": "731"},
        "en-partial": {"total": "275.00"},
        "mixed-deposit": {"issue_date": "2026-01-08"},
        "mixed-currency": {"currency": "AED"},
    }
    for key, replacements in examples.items():
        if key in demo_values:
            demo_values[key].update(replacements)
    return demo_values


def summary(result):
    stats = result["summary"]
    n, correct = stats["total_fields"], stats["correct_fields"]
    docs, exact = stats["total_invoices"], stats["perfect_invoices"]
    print(f"Fields matched   {correct}/{n} ({correct/n:.1%})")
    print(f"Invoices matched {exact}/{docs} ({exact/docs:.1%})")
    print(f"Arithmetic       {stats['balanced']} balanced, {stats['unbalanced']} unbalanced, "
          f"{stats['balance_unknown']} unchecked")
    for language, group in sorted(stats["by_language"].items()):
        print(f"  {language}  fields {group['correct_fields']}/{group['total_fields']}  "
              f"invoices {group['perfect_invoices']}/{group['total_invoices']}")
    for case in result["cases"]:
        if case["errors"]:
            print(f"  {case['id']}  {', '.join(case['errors'])}")
    for label, fields in result.get("comparison", {}).items():
        print(f"{label.capitalize()} ({len(fields)})  {', '.join(fields) or 'None'}")


def save_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def check_paths(inputs, outputs):
    used = {p.resolve() for p in inputs if p}
    for path in outputs:
        if path:
            if path.resolve() in used:
                raise ValueError(f"input and output paths must be distinct ({path})")
            used.add(path.resolve())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export", help="save unlabelled invoices for extraction")
    export.add_argument("output", type=Path)
    sample = commands.add_parser("demo", help="score illustrative predictions with known errors")
    run = commands.add_parser("score", help="evaluate a JSON object keyed by invoice case")
    for command in (run, sample):
        command.add_argument("--json", type=Path, metavar="FILE", help="save full results")
        command.add_argument("--html", type=Path, metavar="FILE", help="save offline report")
    run.add_argument("predictions", type=Path)
    run.add_argument("--baseline", type=Path, help="compare against another predictions file")
    run.add_argument("--fail-on-regression", action="store_true",
                     help="exit 1 for any newly incorrect field (requires --baseline)")
    run.add_argument("--require-perfect", action="store_true",
                     help="exit 1 for any mismatch, including omitted invoices")
    args = parser.parse_args(argv)
    try:
        cases = read_json(DATASET)
        validate(cases)
        if args.command == "export":
            check_paths([DATASET], [args.output])
            save_json(args.output, export_inputs(cases))
            print(f"Exported {len(cases)} unlabelled invoices to {args.output}")
            return 0
        check_paths([DATASET, getattr(args, "predictions", None), getattr(args, "baseline", None)],
                    [args.html, args.json])
        failed = False
        if args.command == "demo":
            result = score(cases, demo(cases))
            result["demo"] = True
            print("Demo with four deliberate errors. These are illustrative predictions.")
        else:
            if args.fail_on_regression and args.baseline is None:
                parser.error("--fail-on-regression requires --baseline")
            result = score(cases, predictions(args.predictions, cases))
            failed = args.require_perfect and any(c["errors"] for c in result["cases"])
            if args.baseline:
                before = score(cases, predictions(args.baseline, cases))
                result["comparison"] = changes(before, result)
                if args.fail_on_regression and result["comparison"]["regressed"]:
                    failed = True
        summary(result)
        if args.json:
            save_json(args.json, result)
        if args.html:
            args.html.write_text(render_html(result), encoding="utf-8")
        return int(failed)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
