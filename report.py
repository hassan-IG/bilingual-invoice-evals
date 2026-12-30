"""Build a self-contained, script-free invoice evaluation report."""

from html import escape


def _value(data: object) -> str:
    if data is None:
        return '<span class="muted">Missing</span>'
    if data == "":
        return '<span class="muted">Empty</span>'
    return f'<bdi dir="auto">{escape(str(data))}</bdi>'


def _metric(label: str, count: int, total: int) -> str:
    percentage = f"{count / total:.1%}" if total else "N/A"
    return f"""<div class="metric"><dt>{label}</dt>
    <dd><strong>{percentage}</strong> {count} of {total}</dd>
    <dd class="meter"><progress aria-label="{label}" max="{total or 1}" value="{count}"></progress></dd></div>"""


def _document(case: dict, fields: list, review: bool, expanded: bool) -> str:
    errors = case["errors"]
    language = {"ar": "Arabic", "en": "English", "mixed": "Bilingual"}[case["language"]]
    balance = {True: "Balanced", False: "Unbalanced", None: "Unchecked"}[case["balanced"]]
    count = len(errors)
    status = "Matched"
    if case["missing"]:
        status = "Missing prediction"
    elif count:
        status = f'{count} field{"s" if count != 1 else ""} to review'
    elif review:
        status = "Check arithmetic"

    rows = []
    for key in fields:
        reason = "Missing prediction" if case["missing"] else errors.get(key)
        note = f'<small>{escape(reason)}</small>' if reason else ""
        prediction = case["predicted"].get(key) if not case["missing"] else None
        rows.append(f"""<tr class="{'error' if reason else 'ok'}">
            <th scope="row">{_value(key)}</th><td>{_value(case['expected'][key])}</td>
            <td>{_value(prediction)}{note}</td></tr>""")

    return f"""<details class="{'review' if review else 'pass'}"{' open' if expanded else ''}>
      <summary><span class="id">{_value(case['id'])}</span>
        <span class="language">{language}</span><span>{_value(case['challenge'])}</span>
        <span class="status">{status}</span></summary>
      <div class="body"><div><h3>Source invoice</h3>
        <pre dir="auto">{escape(case['text'])}</pre></div>
        <div><h3>Field comparison</h3>
        <table aria-label="Field comparison"><thead><tr><th scope="col">Field</th>
        <th scope="col">Expected</th><th scope="col">Predicted</th></tr></thead>
        <tbody>{''.join(rows)}</tbody></table>
        <p class="muted">Predicted subtotal + tax = total &middot; <b>{balance}</b></p></div>
      </div></details>"""


def _comparison(comparison: dict) -> str:
    if not comparison:
        return ""
    parts = ["<section><h2>Changes since baseline</h2>"]
    for key, label in (("fixed", "Fixed"), ("regressed", "Newly incorrect")):
        items = comparison[key]
        parts.append(f"<h3>{label} ({len(items)})</h3>")
        if items:
            parts.append("<ul>")
            for item in items:
                document, field = item.rsplit(".", 1)
                parts.append(f"<li>{_value(document)} &mdash; {_value(field)}</li>")
            parts.append("</ul>")
        else:
            parts.append("<p>None</p>")
    return "".join(parts) + "</section>"


def render_html(report: dict) -> str:
    """Render document and field matches separately from the arithmetic check."""
    cases, fields = report["cases"], report["fields"]
    matched = sum(not c["missing"] and not c["errors"] for c in cases)
    misses = {key: sum(c["missing"] or key in c["errors"] for c in cases) for key in fields}
    total = len(fields) * len(cases)
    checks = [c["balanced"] for c in cases if c["balanced"] is not None]
    counts = "".join(
        f'<li>{_value(key)} <b>{n}</b></li>' for key, n in misses.items()
    )
    documents, reviews = [], 0
    for case in cases:
        review = case["missing"] or bool(case["errors"]) or case["balanced"] is False
        documents.append(_document(case, fields, review, review and reviews == 0))
        reviews += review
    toggle = f"""<input type="checkbox" id="only" checked>
        <label for="only">Only show documents needing review ({reviews})</label>""" if reviews else ""
    note = '<p class="notice">Demo with four deliberate mistakes in fictional invoices. These results illustrate the scorer.</p>' if report.get("demo") else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Bilingual Invoice Evals</title><style>{_STYLE}</style></head>
<body><main>
<header><h1>Bilingual Invoice Evals</h1><span lang="ar" dir="rtl">تقييم الفواتير</span></header>{note}
<dl>{_metric("All fields matched", matched, len(cases))}
{_metric("Individual fields matched", total - sum(misses.values()), total)}
{_metric("Balanced predictions", sum(checks), len(checks))}</dl>
<p class="muted">Missing documents count as misses for every field.
Arithmetic includes only predictions with three readable amounts.</p>
{_comparison(report.get("comparison", {}))}
<h2>Misses by field</h2><ul>{counts}</ul>
<section><h2>Documents ({len(cases)})</h2>{toggle}
<div class="list">{''.join(documents) or '<p>No documents to evaluate.</p>'}</div>
</section></main></body></html>"""


_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f4f7f7;color:#142f3a;font:15px/1.5 system-ui,sans-serif;
  font-variant-numeric:tabular-nums;overflow-wrap:anywhere;accent-color:#007368}
main{max-width:1160px;width:94%;margin:32px auto 72px}
header,dl,li{display:flex;align-items:center;justify-content:space-between;gap:12px}
header{border-top:5px solid #08776c;padding:20px 0;flex-wrap:wrap;color:#0c4650}
h1,h2,h3,dl,dd,pre,ul{margin:0}
h1{font-size:clamp(24px,4vw,34px);letter-spacing:-.035em}
header span{font:23px Arial,sans-serif}
h2{font-size:18px;margin:28px 0 10px}
h3,dt{font-size:14px;font-weight:600}
dl,li,details{border:1px solid #d2dfdf;border-radius:10px;background:white}
dl{background:#103d45;color:#dbf0ef;border:0;padding:24px;gap:30px}
.metric{flex:1}\n.notice{border-left:4px solid #007368;padding:9px 14px;background:#dff2ed;margin:0 0 15px;color:#164d49}
strong{color:white;font-size:clamp(24px,3vw,34px);margin-right:6px;letter-spacing:-.03em}
progress{display:block;width:100%;height:5px;border:none;border-radius:5px;overflow:hidden;
  margin-top:10px;appearance:none;background:#345b60}
progress::-webkit-progress-bar{background:#345b60}
progress::-webkit-progress-value{background:#7ee2c0}
progress::-moz-progress-bar{background:#7ee2c0}
.muted{font-size:13px;color:#526672;margin:10px 0 0}
ul{list-style:none;padding:0;display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
li{padding:10px 14px;font-size:14px}
li b{font-size:17px}
input,label,summary{cursor:pointer}
input{margin:0 6px 0 0;vertical-align:middle;width:17px;height:17px}
label{font-size:14px}
#only:checked~.list .pass{display:none}
details{margin-top:10px}
summary{display:grid;grid-template-columns:12px minmax(100px,1fr) 80px 3fr auto;
  align-items:center;gap:14px;list-style:none;padding:15px}
summary::-webkit-details-marker{display:none}
summary:before{content:"";border:solid #48646c;border-width:0 2px 2px 0;
  width:6px;height:6px;transform:rotate(-45deg)}
details[open] summary:before{transform:rotate(45deg)}
summary:hover{color:#00665b}
.id{font-weight:650}
.language{color:#526672;font-size:13px}
.status{background:#e0f6ed;color:#075947;padding:4px 10px;border-radius:6px;font-size:13px;font-weight:600}
.review .status,.error{background:#fff2e5;color:#893506}
.body{display:grid;grid-template-columns:2fr 3fr;gap:24px;padding:18px;border-top:1px solid #d2dfdf}
pre,table{margin-top:9px;font-size:14px}
pre{background:#f0f5f6;padding:14px;border-radius:6px;white-space:pre-wrap;unicode-bidi:plaintext;
  font:15px/1.8 ui-monospace,monospace}
table{width:100%;table-layout:fixed;border-collapse:collapse;text-align:left}
th,td{padding:8px;vertical-align:top;border-bottom:1px solid #dde6e7}
th{font-weight:600}
thead{background:#edf3f4;color:#455d66}
small{display:block;font-size:13px;margin-top:4px;font-weight:600}
@media(max-width:780px){
  .body{grid-template-columns:100%}
  ul{grid-template-columns:repeat(2,1fr)}
  dl{gap:12px;padding:16px}
  summary{grid-template-columns:12px 1fr auto;gap:6px 10px}
  summary span:nth-child(3){grid-column:2/-1}
  .status{grid-column:2/-1;justify-self:start}
}
@media(max-width:560px){
  main{margin-top:12px}
  dl{display:block}
  .metric+.metric{margin-top:18px}
  .metric{display:grid;grid-template-columns:1fr auto;align-items:center}
  .metric dd{font-size:13px}
  .meter{grid-column:1/-1}
  progress{margin-top:3px}
  li,.body{padding:10px}
  th,td{padding:6px 4px;font-size:13px}
}
@media print{
  input,label{display:none}
  #only:checked~.list .pass{display:block}
  details{break-inside:avoid}
  details::details-content{content-visibility:visible}
  dl,strong{background:white;color:#142f3a}
}
"""
