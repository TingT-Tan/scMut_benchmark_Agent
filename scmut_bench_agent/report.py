"""Saved-result reporting through the fixed R module; read-only VCF inspection."""

import base64, gzip, hashlib, json, shutil, subprocess, zipfile
from pathlib import Path
from collections import Counter, defaultdict
from .presentation import table, write_tsv, DEFAULT_REFERENCE_LABELS as labels
from .inputs import Bed, inspect_vcf
from .references import reference_ids, reference_order, pair, direction, labels_for

ROOT = Path(__file__).resolve().parents[1]


def render(source, out, rscript, reference_labels=None, cell_type=None):
    out = Path(out)
    source = Path(source)
    labels = dict(globals()["labels"])
    labels.update(reference_labels or {})
    config = json.loads((source / "config.json").read_text())
    data = json.loads((source / "results.json").read_text())
    refs=reference_order(data["per_sample"],config.get("truths",[]))
    labels=labels_for(refs,reference_labels)
    ref_pair=pair(refs)
    import re
    if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+ -]*", x) for x in labels.values()):
        raise ValueError("Reference display names must use letters, digits, spaces, _, ., + or -")
    if len(set(labels.values())) != len(labels):
        raise ValueError("Reference display names must be unique")
    t = out / "tables"
    f = out / "figures"
    p = out / "provenance"
    for d in (t, f, f / "per_sample", p):
        d.mkdir(parents=True, exist_ok=True)
    checks = []
    counts = []
    sets = {}
    cache = {}
    technical = []
    fc = (
        {l.split("\t")[0] for l in open(config["fasta"] + ".fai")}
        if config.get("fasta") and Path(config["fasta"] + ".fai").exists()
        else set()
    )
    for role, rows in [("caller", config["calls"]), ("reference", config["truths"])]:
        for row in rows:
            bed = Bed(row.get("bed") or config.get("bed"))
            key = (row["vcf"], bed.path)
            if key not in cache:
                v, info = inspect_vcf(row, bed, config["filter"])
                raw = Counter()
                cc = set()
                assembly = []
                with (
                    gzip.open(row["vcf"], "rt")
                    if row["vcf"].endswith(".gz")
                    else open(row["vcf"])
                ) as stream:
                    for line in stream:
                        if line.startswith("##assembly="):
                            assembly.append(line.strip().split("=", 1)[1])
                        if line.startswith("#"):
                            continue
                        x = line.split("\t")
                        ref, alt = x[3:5]
                        cc.add(x[0])
                        if "," in alt:
                            raw["Multiallelic"] += 1
                        elif set(ref + alt) <= set("ACGT") and ref != alt:
                            raw[
                                (
                                    "SNV"
                                    if len(ref) == len(alt) == 1
                                    else (
                                        "Indel"
                                        if len(ref) != len(alt)
                                        else "Unsupported"
                                    )
                                )
                            ] += 1
                        else:
                            raw["Unsupported"] += 1
                style = lambda c: {x.startswith("chr") for x in c}
                compatible = (not fc or cc <= fc) and (
                    not bed.path or style(cc) == style(bed.intervals)
                )
                cache[key] = (v, info, raw, assembly, compatible)
            v, info, raw, assembly, compatible = cache[key]
            name = row.get("caller") or labels.get(
                row.get("reference_id"), row.get("reference_id")
            )
            checks.append(
                {
                    "Sample": row["sample"],
                    "Caller or reference": name,
                    "Declared assembly": row.get("build")
                    or "; ".join(assembly)
                    or "Unknown",
                    "Contig naming": (
                        "Compatible naming" if compatible else "Review compatibility"
                    ),
                    "Normalization status": (
                        "Header provenance; not normalized here"
                        if info["normalization_header"]
                        else "Unconfirmed; not normalized here"
                    ),
                    "SNV records": raw["SNV"],
                    "Indel records": raw["Indel"],
                    "Multiallelic records": raw["Multiallelic"],
                    "Unsupported records": raw["Unsupported"],
                    "Status": "Review assembly / sample aliases",
                }
            )
            technical.append(
                dict(path=row["vcf"], sample=row["sample"], role=role, info=info)
            )
            if role == "caller":
                sets[(row["sample"], row["caller"])] = v
                counts.append(
                    {
                        "Sample": row["sample"],
                        "tool": row["caller"],
                        "n": len(v),
                        "unique_positions": len({(a[0], a[1]) for a in v}),
                    }
                )
    if cell_type is not None:
        write_tsv(t / "plot_scope.tsv", [{"cell_type":cell_type}])
    write_tsv(t / "input_checks.tsv", checks)
    write_tsv(t / "variant_counts.tsv", counts)
    perf = [r for r in data["per_sample"] if r["mode"] == "reference"]
    conc = data["concordance"]
    summ = data["summaries"]
    sens = data["reference_sensitivity"]
    plot_sens=[r for r in sens if ref_pair and (r.get("reference_a"),r.get("reference_b"))==ref_pair]
    for name, rows in [
        ("performance", perf),
        ("summaries", summ),
        ("jaccard_by_sample", conc),
        ("reference_sensitivity", sens),
    ]:
        write_tsv(t / (name + ".tsv"), rows)
    mapped = [
        dict(
            Sample=r["sample"],
            Tool=r["caller"],
            Precision=r["precision"],
            Sensitivity=r["recall"],
            F_measure=r["f1"],
            Reference=labels[r["reference_id"]],
        )
        for r in perf
    ]
    write_tsv(t / "plot_performance.tsv", mapped)
    groups = defaultdict(list)
    for r in conc:
        groups[tuple(sorted((r["caller_a"], r["caller_b"])))].append(r)
    means = [
        dict(
            caller_a=a,
            caller_b=b,
            jaccard=(
                sum(r["jaccard"] for r in rr if r["jaccard"] is not None)
                / sum(r["jaccard"] is not None for r in rr)
                if any(r["jaccard"] is not None for r in rr)
                else None
            ),
            N=sum(r["jaccard"] is not None for r in rr),
        )
        for (a, b), rr in groups.items()
    ]
    write_tsv(t / "jaccard_mean.tsv", means)
    deltas = [
        dict(
            Sample=r["sample"],
            Tool=r["caller"],
            Metric=m,
            Delta=r["delta_" + k + "_pp"],
            Direction=direction(ref_pair,labels),
        )
        for r in plot_sens
        for k, m in [("precision", "Precision"), ("recall", "Recall"), ("f1", "F1")]
    ]
    write_tsv(t / "plot_sensitivity.tsv", deltas)
    ranks = []
    for r in perf:
        if r["f1"] is None:
            continue
        g = [
            x
            for x in perf
            if (x["sample"], x["reference_id"]) == (r["sample"], r["reference_id"])
            and x["f1"] is not None
        ]
        ranks.append(
            dict(
                Sample=r["sample"],
                Tool=r["caller"],
                Reference=labels[r["reference_id"]],
                Rank=1 + sum(x["f1"] > r["f1"] for x in g),
            )
        )
    write_tsv(t / "plot_ranks.tsv", ranks)
    fixed = Path(__file__).parent / "plotting/fixed_plots.R"
    driver = Path(__file__).parent / "plotting/pipeline_driver.R"
    cmd = [rscript, str(driver), str(fixed), str(out)]
    for attempt in (1, 2):
        with (p / f"R_run_{attempt}.log").open("w") as log:
            subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=True)
        hashes = {
            str(x.relative_to(out)): hashlib.sha256(x.read_bytes()).hexdigest()
            for x in list(f.rglob("*.png")) + list(t.glob("*jitter.tsv"))
        }
        if attempt == 1:
            first = hashes
        else:
            assert first == hashes, "Plot repeatability failed"
    assert all(
        r["eligible_calls"] == len(sets[(r["sample"], r["caller"])]) for r in perf
    )
    for r in conc:
        a = sets[(r["sample"], r["caller_a"])]
        b = sets[(r["sample"], r["caller_b"])]
        assert (len(a & b) / len(a | b) if a | b else None) == r["jaccard"]
    (p / "technical_record.txt").write_text(
        repr(config)
        + "\n"
        + repr(technical)
        + "\n"
        + repr(json.loads((source / "plan.json").read_text()).get("versions", {}))
    )
    for x in (fixed, driver):
        shutil.copy2(x, p / x.name)
    (p / "plot_module_version.txt").write_text(
        "Fixed R module 1.0.0\nSource: scmut_code/04-fig2.Rmd\nModule SHA256: "
        + hashlib.sha256(fixed.read_bytes()).hexdigest()
    )
    (p / "reference_labels.tsv").write_text(
        "Internal ID\tDisplay name\n"
        + "".join(k + "\t" + v + "\n" for k, v in labels.items())
    )
    (p / "validation.txt").write_text(
        "Saved performance and Jaccard tables reused without modification.\nScanned deduplicated caller sets match saved eligible_calls.\nAll saved Jaccards match scanned sets.\nTwo consecutive fixed R runs: PNG hashes and jitter coordinates identical.\nPair means average sample Jaccards.\nSee pairwise eligibility status files.\n"
    )
    def img(stem):
        from .presentation import esc
        image = f / (stem + ".png")
        if not image.is_file():
            return "<p>Figure unavailable for this data: " + esc(stem) + "</p>"
        return "<img style='max-width:100%;width:620px' src='data:image/png;base64," + base64.b64encode(image.read_bytes()).decode() + "'>"
    details = (
        lambda title, body: "<details><summary>"
        + title
        + "</summary>"
        + body
        + "</details>"
    )
    body = "<h1>scmut Benchmark Results</h1><h2>Step 1. Analysis overview</h2>" + table(
        [
            {
                "Sample count": len({r["sample"] for r in config["calls"]}),
                "Caller count": len({r["caller"] for r in config["calls"]}),
                "Platform": ", ".join(sorted({r["platform"] for r in config["calls"]})),
                "Analysis level": ", ".join(
                    sorted({r["level"] for r in config["calls"]})
                ),
                "Variant scope": "Biallelic SNV record-ALT",
                "Reference sets": "; ".join(
                    labels.get(r, r)
                    for r in sorted(
                        {r["reference_id"] for r in perf if r.get("reference_id")}
                    )
                )
                or "None",
                "Evaluation regions": "Sample-specific callable BED regions" if all(r.get("bed") or config.get("bed") for r in config["calls"]) else "Whole input or mixed region scope; see configuration",
            }
        ],
        [
            "Sample count",
            "Caller count",
            "Platform",
            "Analysis level",
            "Variant scope",
            "Reference sets",
            "Evaluation regions",
        ],
    )
    body += (
        "<h2>Step 2. Input checks</h2><p>Counts below are input records, before FILTER and region selection. Normalization was not performed during these checks. Assembly declarations and sample-header aliases require review.</p>"
        + table(checks, list(checks[0]))
    )
    body += "<h2>Step 3. Results</h2><h3>3.1 Variant counts</h3>" + img(
        "variant_counts"
    )
    best = max(counts, key=lambda r: r["n"])
    if not any(r["n"] for r in counts):
        body += "<p>No eligible variants remain in the evaluation regions. Performance and concordance with empty denominators are undefined.</p>"
    body += (
        (f"<p>The largest eligible allele-record set was {best['tool']} in {best['Sample']} ({best['n']:,}). Counts use unique CHROM/POS/REF/ALT records within each sample's evaluation region.</p>" if best["n"] > 0 else "<p>All caller counts are zero within the evaluation regions.</p>")
        + details("Detailed variant counts", table(counts, list(counts[0])))
    )
    body += "<h3>3.2 Caller concordance</h3>"
    valid_means = [r for r in means if r["jaccard"] is not None]
    if valid_means:
        body += img("jaccard_mean")
    best = max(valid_means, key=lambda r: r["jaccard"]) if valid_means else None
    if best:
        body += (f"<p>{best['caller_a']} and {best['caller_b']} had the highest mean Jaccard ({best['jaccard']:.3f}; n={best['N']}). Means use defined sample-level Jaccards.</p>" + details("Effective sample counts", table(means, list(means[0]))))
    else:
        body += "<p>No defined pairwise concordance is available.</p>"
    body += "<h3>3.3 Caller performance</h3>"
    if not perf:
        body += "<p>Skipped: no matched reference set. Precision, Recall and F1 are unavailable.</p>"
    for ref, label in labels.items():
        if not any(r["reference_id"] == ref for r in summ):
            continue
        ss = [r for r in summ if r["reference_id"] == ref]
        valid = [r for r in ss if r["f1_macro"] is not None]
        populations = [{(r["sample"], r.get("unit", r["sample"])) for r in perf if r["reference_id"] == ref and r["caller"] == x["caller"] and r["f1"] is not None} for x in ss]
        comparable = bool(populations) and all(x == populations[0] for x in populations)
        top = max(valid, key=lambda r: r["f1_macro"]) if len(valid) >= 2 and comparable else None
        body += (
            "<h4>"
            + label
            + "</h4>"
            + img(label + "_PR")
            + img(label + "_F1")
            + (f"<p>{top['caller']} had the highest F1 ({top['f1_macro']:.3f}).</p>" if top else "<p>A highest-F1 comparison is unavailable: requires at least two callers with defined metrics and the same sample/unit populations.</p>")
        )
        body += table(
            [
                dict(
                    Caller=r["caller"],
                    N=r["samples"],
                    Precision=r["precision_macro"],
                    Recall=r["recall_macro"],
                    F1=r["f1_macro"],
                )
                for r in ss
            ],
            ["Caller", "N", "Precision", "Recall", "F1"],
        )
        body += details(
            "Per-sample performance",
            table(
                [r for r in perf if r["reference_id"] == ref],
                [
                    "sample",
                    "caller",
                    "tp_call",
                    "tp_truth",
                    "fp",
                    "fn",
                    "precision",
                    "recall",
                    "f1",
                ],
            ),
        )
    body += "<h3>3.4 Pairwise F1 comparison</h3>"
    if not perf:
        body += "<p>Skipped: pairwise F1 requires defined matched-reference performance metrics.</p>"
    from .presentation import esc
    for ref, label in labels.items():
        status = t / (label + "_pairwise_status.txt")
        if status.exists():
            note = status.read_text().strip()
            content = img(label + "_pairwise") if note == "Enabled" else "<p>" + esc(note) + "</p>"
            body += details(esc(label), content)
    if ref_pair and any(r.get("delta_" + m + "_pp") is not None for r in plot_sens for m in ("precision", "recall", "f1")):
        body += (
            "<h2>Step 4. Optional analyses</h2><h3>Reference-set sensitivity</h3><p>"+esc(direction(ref_pair,labels))+"; paired samples are listed in the detailed table. Changes are percentage points.</p>"
            + img("reference_sensitivity")
            + img("reference_ranks")
        )
        rr = []
        for c in sorted({r["caller"] for r in perf}):
            for s in sorted({r["sample"] for r in perf}):
                z = {
                    r["Reference"]: r["Rank"]
                    for r in ranks
                    if r["Tool"] == c and r["Sample"] == s
                }
                rr.append(
                    {
                        "Sample": s,
                        "Caller": c,
                        labels[ref_pair[0]]+" rank": z.get(labels[ref_pair[0]]),
                        labels[ref_pair[1]]+" rank": z.get(labels[ref_pair[1]]),
                    }
                )
        body += details("Per-sample ranks", table(rr, list(rr[0]))) + details(
            "Paired changes", table(deltas, list(deltas[0]))
        )
    else:
        body += "<h2>Step 4. Optional analyses</h2><p>No compatible paired reference results are available.</p>"
    body += '<h2>Step 5. Downloads and methods</h2><p><a href="figures.zip">Download figures</a> · <a href="tables.zip">Download result tables</a> · <a href="complete_results.zip">Download complete results</a></p>'
    body += details(
        "Methods and reproducibility",
        "<p>Precision = TP_call/(TP_call+FP); Recall = TP_truth/(TP_truth+FN); F1 is their harmonic mean. Tables use arithmetic means of defined per-sample metrics; missing values are excluded. F1 plots order callers by median, with fixed-order tie breaking. Reference names are supplied in the input metadata.</p><p>Unique biallelic SNV ALT records use record FILTER and sample callable BED. Jaccard uses exact allele sets. Reference matching uses RTG vcfeval on site-only records with --sample ALT,ALT --squash-ploidy. GT and FORMAT FT are ignored. Separate ALT records remain separate. Genome assembly, sample aliases, and same-locus ALT representation remain validation considerations. No normalization was performed for this report.</p><p>RTG 3.13; fixed R module 1.0.0. R session versions and plotting provenance accompany the download. Input sequence checks do not establish patient identity.</p>",
    )
    if cell_type is not None and config['backend']=='snv-demo':
        body = '<p>Synthetic demonstration: restricted exact biallelic SNV allele-set backend; RTG was not executed.</p>' + body
        body = body.replace('Reference matching uses RTG vcfeval on site-only records with --sample ALT,ALT --squash-ploidy.', 'Reference matching uses restricted exact SNV allele sets in this demonstration.')
        body = body.replace('RTG 3.13; fixed R module', 'RTG not used; fixed R module')
    (out / "report.html").write_text(
        "<!doctype html><html lang='en'><meta charset='utf-8'><style>body{font:15px/1.5 Arial;margin:30px auto;max-width:1200px;padding:20px}table{border-collapse:collapse;font-size:12px}td,th{border:1px solid #ccd;padding:7px}details{margin:15px 0;padding:10px;border:1px solid #ccd}.table-wrap{overflow:auto}h1,h2,h3{color:#15556c}</style>"
        + body
        + "</html>"
    )
    for name, folder in [("figures", f), ("tables", t)]:
        shutil.make_archive(str(out / name), "zip", out, str(folder.relative_to(out)))
    with zipfile.ZipFile(out / "complete_results.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for x in out.rglob("*"):
            if x.is_file() and x.suffix != ".zip":
                z.write(x, x.relative_to(out))
    print(out / "report.html")
