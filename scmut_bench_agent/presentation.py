"""HTML table formatting and full-precision TSV output; no calculations."""

import csv
import html
from pathlib import Path

DEFAULT_REFERENCE_LABELS = {
    "WES_hap_PASS3": "GATK-only",
    "WES_GATK_FreeBayes_shared": "GATK+FreeBayes",
}


def esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def fmt(value):
    if value is None:
        return "NA"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def write_tsv(path, rows):
    path = Path(path)
    if not rows:
        path.write_text("not_applicable\tNo rows\n", encoding="utf-8")
        return
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fields, delimiter="\t", lineterminator="\n", extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(rows)


def table(rows, columns, headers=None):
    if not rows:
        return "<p>Not available for the supplied data.</p>"
    labels = headers or columns
    head = "".join(f"<th>{esc(label)}</th>" for label in labels)
    body = []
    for row in rows:
        body.append(
            "<tr>"
            + "".join(f"<td>{esc(fmt(row.get(key)))}</td>" for key in columns)
            + "</tr>"
        )
    return (
        "<div class='table-wrap'><table><thead><tr>"
        + head
        + "</tr></thead><tbody>"
        + "".join(body)
        + "</tbody></table></div>"
    )
