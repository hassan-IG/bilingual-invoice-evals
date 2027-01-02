import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from html.parser import HTMLParser
from pathlib import Path

from evaluate import DATASET, blind_ids, demo, export_inputs, main, predictions, save_json
from report import render_html
from scoring import FIELDS, changes, normalize, read_json, score, validate


class AmountsAndText(unittest.TestCase):
    def test_arabic_and_persian_digits(self):
        self.assertEqual(normalize("total", "١٢٬٣٤٥٫٧٥"), "12345.75")
        self.assertEqual(normalize("tax", "\u200f ۲٫۵\u061c"), "2.50")
        self.assertEqual(normalize("total", "1,004.2"), "1004.20")
        self.assertEqual(normalize("tax", "0"), "0.00")

    def test_no_guessing_or_silent_rounding(self):
        for price in ["", "12,34", "10.001", "1.500,50", ".30", "-15", "1e2", "5 AED", "NaN"]:
            with self.subTest(price=price), self.assertRaises(ValueError):
                normalize("total", price)

    def test_id_preserves_structure(self):
        self.assertEqual(normalize("invoice_id", " ٠٠٠٧٣١ "), "000731")
        self.assertNotEqual(normalize("invoice_id", "ab/007"), "AB/007")
        self.assertNotEqual(normalize("invoice_id", "A-0002"), "A-2")

    def test_date_and_currency(self):
        self.assertEqual(normalize("issue_date", "٢٠٢٤-٠٢-٢٩"), "2024-02-29")
        self.assertEqual(normalize("currency", " aed "), "AED")
        for value in ("2026-02-29", "03/05/26", "20261201", "2026-5-1"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize("issue_date", value)


class Cases(unittest.TestCase):
    def setUp(self):
        self.cases = read_json(DATASET)
        self.answers = {row["id"]: row["expected"].copy() for row in self.cases}

    def test_full_coverage_and_balances(self):
        report = score(self.cases, self.answers)
        self.assertEqual({r["language"] for r in self.cases}, {"ar", "en", "mixed"})
        self.assertGreaterEqual(len(self.cases), 16)
        self.assertEqual(report["summary"]["correct_fields"], len(self.cases) * 6)
        self.assertEqual(report["summary"]["perfect_invoices"], len(self.cases))
        self.assertEqual(report["summary"]["balanced"], len(self.cases))

    def test_historical_credit_reference_is_not_current_invoice(self):
        key = "mixed-prior-credit-reference"
        case = next(row for row in self.cases if row["id"] == key)
        expected = case["expected"]
        self.assertEqual(expected, {
            "invoice_id": "000582", "issue_date": "2026-04-19", "currency": "AED",
            "subtotal": "320.00", "tax": "16.00", "total": "336.00",
        })
        correct = {**expected, "invoice_id": "٠٠٠٥٨٢", "issue_date": "٢٠٢٦-٠٤-١٩"}
        report = score([case], {key: correct})
        self.assertEqual(report["summary"]["correct_fields"], 6)
        self.assertTrue(report["cases"][0]["balanced"])
        for field, historical_value in (("invoice_id", "٠٠٠٤١٧"), ("issue_date", "2026-04-02")):
            with self.subTest(field=field):
                wrong = {**correct, field: historical_value}
                report = score([case], {key: wrong})
                self.assertEqual(report["cases"][0]["errors"], {field: "Value differs"})
                self.assertEqual(report["summary"]["correct_fields"], 5)
                self.assertEqual(report["summary"]["perfect_invoices"], 0)
                self.assertEqual(report["summary"]["balanced"], 1)

    def test_missing_document_counts_as_six_misses(self):
        del self.answers["ar-discount"]
        report = score(self.cases, self.answers)["summary"]
        self.assertEqual(report["missing_invoices"], 1)
        self.assertEqual(report["total_fields"] - report["correct_fields"], 6)
        self.assertEqual(report["balance_unknown"], 1)

    def test_missing_field_and_noncanonical_value(self):
        self.answers["ar-discount"].update(tax=None, subtotal="1,00", total="٩٤٥٫٠٠")
        row = next(r for r in score(self.cases, self.answers)["cases"] if r["id"] == "ar-discount")
        self.assertEqual(set(row["errors"]), {"tax", "subtotal"})
        self.assertIsNone(row["balanced"])

    def test_unknown_keys_and_wrong_types_rejected(self):
        for pred in ({"unknown": {}}, {"ar-paid": {"tax": 2}}, {"ar-paid": {"due": "12.00"}},
                     {"ar-paid": None}, []):
            with self.subTest(pred=pred), self.assertRaises(ValueError):
                score(self.cases, pred)

    def test_synthetic_demo_and_balance(self):
        report = score(self.cases, demo(self.cases))
        self.assertEqual(report["summary"]["perfect_invoices"], len(self.cases) - 4)
        self.assertEqual(report["summary"]["unbalanced"], 1)
        self.assertEqual(report["summary"]["correct_fields"], len(self.cases) * 6 - 4)

    def test_duplicate_ids_and_unbalanced_answers_fail(self):
        with self.assertRaises(ValueError):
            validate(self.cases + [self.cases[0]])
        bad = deepcopy(self.cases)
        bad[0]["expected"]["total"] = "99999.99"
        with self.assertRaises(ValueError):
            validate(bad)

    def test_no_challenge_names_in_export(self):
        blind = export_inputs(self.cases)
        self.assertEqual(len(blind), len(self.cases))
        self.assertEqual(set(blind.values()), {c["text"] for c in self.cases})
        self.assertFalse(set(blind) & set(self.answers))
        self.assertEqual(export_inputs(self.cases[::-1]), blind)

    def test_regression_even_with_net_improvement(self):
        before = score(self.cases, demo(self.cases))
        self.answers["en-inclusive"]["currency"] = "EUR"
        after = score(self.cases, self.answers)
        diff = changes(before, after)
        self.assertEqual(len(diff["fixed"]), 4)
        self.assertEqual(diff["regressed"], ["en-inclusive.currency"])

    def test_html_field_tables_have_distinct_escaped_names_and_scopes(self):
        class Tables(HTMLParser):
            def __init__(self):
                super().__init__()
                self.tables = []
                self.current = None

            def handle_starttag(self, tag, attrs):
                if tag == "table":
                    self.current = {"attributes": attrs, "scopes": []}
                    self.tables.append(self.current)
                elif tag == "th" and self.current is not None:
                    self.current["scopes"].append(dict(attrs).get("scope"))

            def handle_endtag(self, tag):
                if tag == "table":
                    self.current = None

        cases = self.cases[:2]
        report = score(cases, {case["id"]: self.answers[case["id"]] for case in cases})
        # Exercise the renderer's escaping directly, independently of the
        # dataset validator's restriction to lowercase ASCII slugs.
        report["cases"][1]["id"] = "synthetic-\"'&<>"
        names = [f"Field comparison: {case['id']}" for case in report["cases"]]
        parser = Tables()
        parser.feed(render_html(report))
        parser.close()
        self.assertEqual(parser.tables, [
            {"attributes": [("aria-label", name)],
             "scopes": ["col"] * 3 + ["row"] * len(FIELDS)}
            for name in names
        ])

    def test_html_escapes_model_output(self):
        self.answers["ar-paid"]["invoice_id"] = '<script>alert(1)</script>'
        html = render_html(score(self.cases, self.answers))
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("dir=\"auto\"", html)
        self.assertIn('class="review" open', html)


class Cli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cases = read_json(DATASET)
        self.input = self.root / "predictions.json"
        self.old = self.root / "previous.json"
        self.report = self.root / "report.html"
        self.results = self.root / "result.json"

    def invoke(self, *args):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return main(list(map(str, args)))

    def test_end_to_end_blind(self):
        self.assertEqual(self.invoke("export", self.input), 0)
        by_text = {c["text"]: c["expected"] for c in self.cases}
        output = {key: by_text[text] for key, text in read_json(self.input).items()}
        save_json(self.old, output)
        self.assertEqual(self.invoke("score", self.old, "--json", self.results,
                                    "--require-perfect", "--html", self.report), 0)
        self.assertIn("100.0%", self.report.read_text(encoding="utf-8"))
        self.assertEqual(read_json(self.results)["fields"], list(FIELDS))

    def test_invalid_input_and_duplicate_keys(self):
        for raw in ('{"x": {}, "x": {}}', '{"a":{"total":"5","total":"9"}}', '{"a":NaN}', '['):
            self.input.write_text(raw, encoding="utf-8")
            with self.assertRaises(SystemExit) as exc:
                self.invoke("score", self.input)
            self.assertEqual(exc.exception.code, 2)

    def test_alias_and_real_key_cannot_both_score(self):
        alias, real = next(iter(blind_ids(self.cases).items()))
        save_json(self.input, {alias: {}, real: {}})
        with self.assertRaises(ValueError):
            predictions(self.input, self.cases)

    def test_thresholds_and_regression(self):
        save_json(self.old, demo(self.cases))
        save_json(self.input, {})
        self.assertEqual(self.invoke("score", self.input, "--require-perfect"), 1)
        self.assertEqual(self.invoke("score", self.input, "--baseline", self.old,
                                     "--fail-on-regression", "--json", self.results), 1)
        self.assertGreater(len(read_json(self.results)["comparison"]["regressed"]), 0)
        self.assertEqual(self.invoke("score", self.old, "--baseline", self.input,
                                     "--fail-on-regression"), 0)

    def test_prevent_overwriting_inputs(self):
        save_json(self.input, {})
        with self.assertRaises(SystemExit):
            self.invoke("score", self.input, "--html", self.input)
        self.assertEqual(read_json(self.input), {})
