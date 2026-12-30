# Bilingual Invoice Evals

[العربية](README.ar.md) · [Extraction prompt](examples/prompt.md) · [Benchmark protocol](docs/benchmark.md) · [Open tasks](https://github.com/hassan-IG/bilingual-invoice-evals/contribute) · [Version 1.0.0](CHANGELOG.md)

**Would your invoice reader extract GBP 450 or GBP 275?** Both appear on the same invoice. The customer has already paid GBP 175. The total is still GBP 450.

Test an AI model, prompt, or rules engine against **17 fictional invoices** in Arabic, English, and mixed text. Check six fields per invoice, inspect mistakes in an offline HTML report, and catch regressions when you change your extractor. The evaluator uses only Python 3.10+ and its standard library. It makes no network requests and requires no API key.

## Try it in one command

From the project directory, run the demo and open `report.html` in a browser.

```sh
python3 evaluate.py demo --html report.html
```

The demo starts with the answer key and deliberately changes four fields. Its figures illustrate the scoring method. They do not measure any model.

| Example | Correct answer | Deliberate mistake |
| --- | --- | --- |
| Arabic invoice number `٠٠٠٧٣١` | `000731` | `731` |
| Partially paid English invoice | `450.00` | `275.00` |
| Bilingual invoice with a deposit receipt | `2026-01-26` | `2026-01-08` |
| USD invoice with an AED conversion | `USD` | `AED` |

The result is **98 of 102 fields correct** but only **13 of 17 invoices fully correct**. An arithmetic check alone catches just one of these mistakes. Expand a document in the report to compare its text with both sets of values.

## Score your own extractor

1. Run `python3 evaluate.py export inputs.json`. This creates a JSON object mapping opaque document IDs to invoice text. It excludes the answers, language labels, and descriptions of the challenges.
2. Give your extractor the exported file and [sample prompt](examples/prompt.md). Save the resulting JSON as `predictions.json`. Keep the document IDs unchanged. Only use the exported fictional data if testing a hosted service.
3. Run the scorer and open the local report.

```sh
python3 evaluate.py score predictions.json --html report.html --json results.json
```

A prediction for one invoice looks like this. Include all the exported documents for a full run. Each value is a string or `null`.

```json
{
  "doc-985d920dd062": {
    "invoice_id": "000731",
    "issue_date": "2026-02-18",
    "currency": "AED",
    "subtotal": "900.00",
    "tax": "45.00",
    "total": "945.00"
  }
}
```

### Try one invoice without an extractor

From the repository root, choose one shell below. Use `python3` in place of
`python` if needed. Both examples export the fictional invoices into a new
temporary folder and use the ID for invoice 000731 from that export. The
first prediction deliberately gives the wrong total.

**PowerShell**

```powershell
$work = Join-Path ([IO.Path]::GetTempPath()) ("Invoice demo " + [guid]::NewGuid())
New-Item -ItemType Directory -Path $work | Out-Null
python evaluate.py export "$work/inputs.json"
$sample = '{"doc-985d920dd062":{"invoice_id":"000731","issue_date":"2026-02-18","currency":"AED","subtotal":"900.00","tax":"45.00","total":"940.00"}}'
Set-Content "$work/predictions.json" $sample -Encoding utf8
python evaluate.py score "$work/predictions.json" --html "$work/before.html"
Set-Content "$work/predictions.json" ($sample.Replace("940.00", "945.00")) -Encoding utf8
python evaluate.py score "$work/predictions.json" --html "$work/after.html"
$work
```

**POSIX shell**

```sh
work=$(mktemp -d "${TMPDIR:-/tmp}/Invoice demo.XXXXXXXX")
python evaluate.py export "$work/inputs.json"
printf '%s\n' '{"doc-985d920dd062":{"invoice_id":"000731","issue_date":"2026-02-18","currency":"AED","subtotal":"900.00","tax":"45.00","total":"940.00"}}' > "$work/predictions.json"
python evaluate.py score "$work/predictions.json" --html "$work/before.html"
sed 's/940\.00/945.00/' "$work/predictions.json" > "$work/corrected.json"
python evaluate.py score "$work/corrected.json" --html "$work/after.html"
printf '%s\n' "$work"
```

Open `before.html` and `after.html` in the printed folder. In the first report,
look for `ar-discount`. Its total is 940.00 instead of 945.00. Correcting it
raises the field score from **5/102 to 6/102** and the invoice score from
**0/17 to 1/17**. The other 16 invoices have no predictions, so their 96
fields still count as misses. No model or account is required.

## Compare two versions

Save the old and new extractor outputs from the same inputs. Supply the two **prediction files** to the scorer. The terminal and JSON report list each newly correct and newly incorrect field. This catches cases where an overall gain hides a new mistake.

```sh
python3 evaluate.py score predictions-new.json --baseline predictions-old.json --fail-on-regression --json results.json
```

The command returns `0` for a completed evaluation, `1` if a requested check fails, and `2` for invalid input or a command error. Use `--require-perfect` to fail on any mismatch. Without either check, a low score still returns `0`. Named output files are replaced on each run.

## Scoring rules

| Field | What counts as correct |
| --- | --- |
| `invoice_id` | The invoice number, preserving leading zeros, case, separators, and internal spaces. |
| `issue_date` | The calendar date of issue, formatted as `YYYY-MM-DD`. |
| `currency` | The three-letter invoice currency code. Letter case is ignored. |
| `subtotal` | Net amount after discounts, including invoiced delivery, before tax. |
| `tax` | Printed tax for this invoice, including any line-level rounding. |
| `total` | Gross amount before deducting payments and excluding previous balances. |

Arabic-Indic and Eastern Arabic-Indic digits are converted to ASCII. Directional formatting marks and surrounding whitespace are ignored. Money is compared exactly in minor units without rounding. The scorer accepts nonnegative values with up to two decimal places, Arabic marks such as `١٬٢٣٤٫٥٠`, or `1,234.50`. Convert decimal-comma source amounts such as `1.470,00` to `1470.00` in the prediction.

Each field counts equally. Missing or null values are misses. A missing invoice counts as six misses. Unknown fields, duplicate keys, unknown IDs, or non-string values other than null cause an input error. For local debugging, the scorer also accepts case slugs from [the answer file](data/cases.json). Use one ID per invoice.

The arithmetic check separately tests whether predicted subtotal plus tax equals predicted total. It skips a document if any amount is missing or unreadable. Internally consistent predictions can still be wrong.

## Scope and contributions

The collection covers 5 Arabic, 5 English, and 7 bilingual invoices across AED, AUD, EGP, EUR, GBP, SAR, and USD. It tests extraction from text after OCR. Images, tables as visual layouts, standalone credit note documents, and currencies requiring three decimal places are outside this version. The small public test set is useful for regression checks. Use a larger independent sample before estimating production accuracy.

## Pick a first contribution

You can help without a paid account. Use the [contribution guide](CONTRIBUTING.md) and choose a problem that matches your experience.

- **Arabic or accounting**. [Create an invoice with a misleading historical credit reference](https://github.com/hassan-IG/bilingual-invoice-evals/issues/1).
- **Python or Unicode**. [Test direction marks inside Persian and Arabic numbers](https://github.com/hassan-IG/bilingual-invoice-evals/issues/5).
- **Documentation**. [Make a cross-platform walkthrough](https://github.com/hassan-IG/bilingual-invoice-evals/issues/2).
- **Reporting**. [Break down accuracy by language](https://github.com/hassan-IG/bilingual-invoice-evals/issues/3) or [show changes in the HTML report](https://github.com/hassan-IG/bilingual-invoice-evals/issues/4).

If you have an idea, describe the failure in the issue before writing code. Use only invented examples. Run all checks locally with the following command.

```sh
python3 -m unittest discover -s tests -v
```

Code and fictional examples are available under the [MIT license](LICENSE).
