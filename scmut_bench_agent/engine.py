"""Deterministic calculations; no model calls or model-derived numbers."""

import csv
import itertools
import json
import os
import platform
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path

from . import __version__
from .inputs import Bed, Fasta, InputError, dump, identity_conflict, inspect_vcf, sha

SEMANTICS = {
    "population": "Unique uppercase biallelic A/C/G/T SNV ALT records; record FILTER only; BED 0-based half-open; no truth intersection prefilter",
    "matching": "Concordance/snv-demo: exact CHROM,POS,REF,ALT sets. RTG: local haplotype matching on derived site-only records (--sample ALT,ALT --squash-ploidy). Split records at one position may compete for a haploid path; RTG need not equal exact set matching. No contig renaming.",
    "genotypes": "Genotype, phase, FORMAT FT and dosage are ignored. ALT records with 0/0 or missing GT are included. This is allele-record benchmarking, not genotype accuracy.",
    "threshold": "All retained records, fixed before inspection; no optimized QUAL/GQ cutoff. RTG split VCF counts, never the best-F1 summary row.",
    "precision": "TP_call/(TP_call+FP); null if denominator zero",
    "recall": "TP_truth/(TP_truth+FN); null if denominator zero",
    "f1": "2*precision*recall/(precision+recall); zero when both defined and zero, otherwise null if undefined",
    "concordance": "Pairwise intersection/union (Jaccard); null for two empty sets; not accuracy",
    "summary": "Unweighted macro mean of defined per-unit metrics; counts of defined units shown; never pool platforms/levels/references; units within a sample are not independent replicates",
}


def group_key(r):
    return r["sample"], r["platform"], r["level"], r["unit"]


def metrics(tp_call, fp, fn, tp_truth=None):
    tp_truth = tp_call if tp_truth is None else tp_truth
    p = tp_call / (tp_call + fp) if tp_call + fp else None
    r = tp_truth / (tp_truth + fn) if tp_truth + fn else None
    f = None if p is None or r is None else (2 * p * r / (p + r) if p + r else 0.0)
    return {
        "tp_call": tp_call,
        "tp_truth": tp_truth,
        "fp": fp,
        "fn": fn,
        "precision": p,
        "recall": r,
        "f1": f,
    }


def exact_metrics(calls, truth):
    return metrics(len(calls & truth), len(calls - truth), len(truth - calls))


def concordance(a, b):
    return {
        "intersection": len(a & b),
        "union": len(a | b),
        "only_a": len(a - b),
        "only_b": len(b - a),
        "jaccard": len(a & b) / len(a | b) if a | b else None,
    }


def query_executable(name, args, timeout=60):
    path = shutil.which(name)
    result = {
        "executable": path,
        "resolved_executable": str(Path(path).resolve()) if path else None,
        "argv": ([path] + args) if path else [],
        "returncode": None,
        "stdout": "",
        "stderr": "",
        "status": "not_installed",
    }
    if not path:
        return result
    try:
        p = subprocess.run(
            result["argv"], text=True, capture_output=True, timeout=timeout
        )
        result.update(
            returncode=p.returncode,
            stdout=p.stdout,
            stderr=p.stderr,
            status=(
                "ok"
                if p.returncode == 0 and (p.stdout.strip() or p.stderr.strip())
                else "query_failed"
            ),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        result.update(
            status=(
                "timeout"
                if isinstance(exc, subprocess.TimeoutExpired)
                else "launch_failed"
            ),
            error=str(exc),
        )
        for k in ("stdout", "stderr"):
            value = getattr(exc, k, None)
            if value:
                result[k] = (
                    value.decode(errors="replace")
                    if isinstance(value, bytes)
                    else value
                )
    return result


def software_versions(config=None):
    versions = {"scmut-bench-agent": __version__, "python": platform.python_version()}
    memory = (config or {}).get("backend_memory", "1G")
    versions["version_queries"] = {}
    for name, args in (
        ("rtg", [f"RTG_MEM={memory}", "version"]),
        ("bcftools", ["--version"]),
    ):
        q = query_executable(name, args)
        versions["version_queries"][name] = q
        output = q["stdout"].strip() or q["stderr"].strip()
        versions[name] = (
            "\n".join(output.splitlines()[:2]) if q["status"] == "ok" else q["status"]
        )
    if config and config.get("r_plot"):
        versions["version_queries"]["Rscript"] = query_executable(
            config["r_plot"]["rscript"], ["--version"]
        )
        versions["R_source_sha256"] = (
            sha(config["r_plot"]["source"])
            if Path(config["r_plot"]["source"]).is_file()
            else None
        )
    # Replay protects code as well as tool versions.
    versions["source_sha256"] = {
        p.name: sha(p) for p in sorted(Path(__file__).parent.glob("*.py"))
    }
    versions["R_adapter_sha256"] = {
        p.name: sha(p) for p in sorted(Path(__file__).parent.glob("*.R"))
    }
    return versions


def replay_versions(versions):
    """Keep full query evidence on disk; compare stable identities, not host RAM banners."""
    v = json.loads(json.dumps(versions))
    for q in v.get("version_queries", {}).values():
        if q["status"] == "ok":
            q["stdout"] = "\n".join(q["stdout"].splitlines()[:2])
            q["stderr"] = "\n".join(q["stderr"].splitlines()[:2])
    return v


def fingerprints(c):
    paths = {c["manifest"]}
    paths.update(c.get(k) for k in ("truth_manifest", "fasta", "bed") if c.get(k))
    for r in c["calls"] + c["truths"]:
        paths.add(r["vcf"])
        if r.get("bed"):
            paths.add(r["bed"])
    paths.update(a["path"] for a in c["attachments"])
    if c.get("r_plot"):
        paths.add(c["r_plot"]["source"])
    if c.get("fasta") and Path(c["fasta"] + ".fai").exists():
        paths.add(c["fasta"] + ".fai")
    if c.get("sdf"):
        if not Path(c["sdf"]).is_dir():
            paths.add(c["sdf"])
        paths.update(str(p) for p in Path(c["sdf"]).rglob("*") if p.is_file())
    result = {}
    for p in sorted(paths):
        if not Path(p).is_file():
            result[p] = {"missing": True}
        else:
            result[p] = {"sha256": sha(p), "bytes": Path(p).stat().st_size}
    return result


class Engine:
    def __init__(self, config, out):
        self.c, self.out = config, Path(out)
        self.findings, self.inventory, self.groups = [], [], defaultdict(list)
        self.sets, self.truth_sets, self.beds = {}, {}, {}
        self.results = {
            "per_sample": [],
            "concordance": [],
            "summaries": [],
            "supplementary": [],
            "backend_checks": [],
            "interpretations": [],
            "reference_sensitivity": [],
        }
        self.inspected = self.evaluated = self.diagnosed = self.reported = (
            self.compared
        ) = False
        self.r_plots = None
        self.commands = []

    def finding(self, severity, code, message):
        self.findings.append({"severity": severity, "code": code, "message": message})

    def inspect(self):
        required_paths = [r["vcf"] for r in self.c["calls"] + self.c["truths"]]
        required_paths += [
            r["bed"] for r in self.c["calls"] + self.c["truths"] if r.get("bed")
        ]
        required_paths += [self.c[k] for k in ("fasta", "bed") if self.c.get(k)]
        required_paths += [a["path"] for a in self.c["attachments"]]
        for p in sorted(set(required_paths)):
            if not Path(p).is_file():
                self.finding(
                    "error", "missing_input", f"Required configured input missing: {p}"
                )
        if self.c.get("sdf") and not Path(self.c["sdf"]).is_dir():
            self.finding(
                "error",
                "missing_sdf",
                f'Reference SDF directory missing: {self.c["sdf"]}',
            )
        if any(f["severity"] == "error" for f in self.findings):
            self.inspected = True
            dump(self.out / "inventory.json", [])
            dump(self.out / "findings.json", self.findings)
            return {"errors": len(self.findings), "findings": self.findings}
        fasta = Fasta(self.c["fasta"]) if self.c.get("fasta") else None
        try:
            for i, r in enumerate(self.c["calls"]):
                self.groups[group_key(r)].append(i)
            for g, indexes in sorted(self.groups.items()):
                sample = g[0]
                truths = [
                    (i, r)
                    for i, r in enumerate(self.c["truths"])
                    if r["sample"] == sample
                ]
                rows = [self.c["calls"][i] for i in indexes] + [r for i, r in truths]
                bedpaths = {r["bed"] for r in rows if r.get("bed")}
                if self.c.get("bed"):
                    bedpaths.add(self.c["bed"])
                if len(bedpaths) > 1:
                    raise InputError(
                        f"Different BEDs in primary comparison {g}; use separate configurations"
                    )
                bed = Bed(next(iter(bedpaths), None))
                self.beds[g] = bed
                builds = {r["build"] for r in rows if r.get("build")}
                if len(builds) > 1:
                    raise InputError(
                        f"Conflicting declared builds in {g}: {sorted(builds)}"
                    )
                self.finding(
                    "info",
                    "analysis_scope",
                    f"{g}: manifest declares {g[1]} / {g[2]}; mode={'reference' if truths else 'concordance'}",
                )
                if g[1] == "Smart-seq2" and g[2] == "cell":
                    self.finding(
                        "warning",
                        "unvalidated_Smart_seq2_cell_scope",
                        "Smart-seq2 per-cell metadata parsing is not a validated full benchmark: per-unit truth/callable sets and patient-level aggregation are not implemented. Synthetic fixtures do not establish support.",
                    )
                if not truths:
                    self.finding(
                        "warning",
                        "no_truth",
                        f"{g}: no sample-matched truth; precision/recall are unavailable",
                    )
                    if len(indexes) < 2:
                        self.finding(
                            "error",
                            "insufficient_callers",
                            f"{g}: need at least two callers for no-truth concordance",
                        )
                if not bed.path:
                    self.finding(
                        "warning",
                        "no_callable_bed",
                        f"{g}: no independently defined callable BED; full supplied SNV call/truth population; callability not established",
                    )
                self.finding(
                    "warning",
                    "build_not_certified",
                    f"{g}: declared builds={sorted(builds)}; chromosome names cannot establish build compatibility. FASTA REF checks={bool(fasta)}; SDF/FASTA assembly identity remains user responsibility",
                )
                local_infos = []
                for kind, idx, row in [
                    ("call", i, self.c["calls"][i]) for i in indexes
                ] + [("truth", i, r) for i, r in truths]:
                    cachekey = kind, idx, bed.path
                    if cachekey not in self.sets:
                        variants, info = inspect_vcf(row, bed, self.c["filter"], fasta)
                        self.sets[cachekey] = variants
                        info.update(
                            {
                                "kind": kind,
                                "index": idx,
                                "group": list(g),
                                "bed": bed.path,
                            }
                        )
                        self.inventory.append(info)
                        counts = info["counts"]
                        if counts.get("reference_mismatch"):
                            self.finding(
                                "error",
                                "reference_mismatch",
                                f"{row['vcf']}: {counts['reference_mismatch']} SNV REF bases disagree with FASTA",
                            )
                        if not variants:
                            self.finding(
                                "warning",
                                "empty_callset",
                                f"{row['vcf']}: zero eligible SNVs",
                            )
                        if not info["coordinate_sorted"]:
                            self.finding(
                                "warning",
                                "unsorted",
                                f"{row['vcf']}: not coordinate sorted; derived SNVs will be deterministically sorted",
                            )
                        if counts.get("excluded_non_SNV") or counts.get(
                            "excluded_multiallelic"
                        ):
                            self.finding(
                                "warning",
                                "restricted_population",
                                f"{row['vcf']}: non-SNV/multiallelic records excluded under frozen configuration; see inventory counts",
                            )
                        if counts.get("duplicate_eligible_records"):
                            self.finding(
                                "warning",
                                "duplicates",
                                f"{row['vcf']}: repeated eligible alleles deduplicated",
                            )
                        if counts.get("eligible_sites_with_multiple_ALT_records"):
                            self.finding(
                                "warning",
                                "colocated_ALT_records",
                                f"{row['vcf']}: {counts['eligible_sites_with_multiple_ALT_records']} eligible sites have multiple separate biallelic ALT records; RTG haploid paths can compete here. Primary population unchanged; exact-allele comparison is a separate backend diagnostic.",
                            )
                        labels = info["vcf_samples"]
                        for label in labels:
                            if identity_conflict(label, row["sample"]) or (
                                label in {x["sample"] for x in self.c["calls"]}
                                and label != row["sample"]
                            ):
                                self.finding(
                                    "error",
                                    "sample_conflict",
                                    f"Header {label} conflicts with manifest biological sample {row['sample']}",
                                )
                            elif label != row["sample"]:
                                self.finding(
                                    "warning",
                                    "sample_alias",
                                    f"Manifest maps {row['sample']} to header {label} ({row['vcf']}); biological identity not independently verified",
                                )
                        if not info["normalization_header"]:
                            self.finding(
                                "info",
                                "normalization_unknown",
                                f"{row['vcf']}: no bcftools norm provenance; SNV restriction is checked, general normalization unknown",
                            )
                    else:
                        info = next(
                            x
                            for x in self.inventory
                            if x["kind"] == kind
                            and x["index"] == idx
                            and x["bed"] == bed.path
                        )
                    local_infos.append(info)
                named = [(x["path"], set(x["contigs"])) for x in local_infos]
                if bed.path:
                    named.append((bed.path, set(bed.intervals)))
                for (pa, a), (pb, b) in itertools.combinations(named, 2):
                    canon = lambda s: {x.removeprefix("chr") for x in s}
                    if (
                        a
                        and b
                        and a != b
                        and canon(a) & canon(b)
                        and any(
                            (x.removeprefix("chr") in canon(b) and x not in b)
                            for x in a
                        )
                    ):
                        self.finding(
                            "error",
                            "contig_naming",
                            f"Inconsistent contig naming: {pa} vs {pb}; no automatic renaming",
                        )
                    elif a and b and not a & b:
                        self.finding(
                            "error",
                            "disjoint_contigs",
                            f"No shared contigs: {pa} vs {pb}; cannot interpret zero overlap",
                        )
            used_samples = {g[0] for g in self.groups}
            for r in self.c["truths"]:
                if r["sample"] not in used_samples:
                    self.finding(
                        "warning",
                        "unused_truth",
                        f"Truth for {r['sample']} not applied to any other sample",
                    )
            if self.c["truths"] and self.c["backend"] == "rtg":
                if not shutil.which("rtg") or not shutil.which("bcftools"):
                    self.finding(
                        "error",
                        "missing_backend",
                        "RTG reference mode requires rtg and bcftools",
                    )
                if not self.c.get("sdf"):
                    self.finding(
                        "error",
                        "missing_sdf",
                        "RTG reference mode requires a reference SDF; no silent fallback to demonstration backend",
                    )
            for a in self.c["attachments"]:
                self.finding(
                    "info",
                    "attachment",
                    f"{a['kind']}: {a['path']}; archived for context only, not merged into primary metrics: {a['description']}",
                )
            if not fasta:
                self.finding(
                    "warning",
                    "no_fasta",
                    "No FASTA supplied: REF bases unverified; chromosome naming does not prove build compatibility",
                )
            self.inspected = True
        finally:
            if fasta:
                fasta.close()
        dump(self.out / "inventory.json", self.inventory)
        dump(self.out / "findings.json", self.findings)
        return {
            "groups": len(self.groups),
            "inputs": len(self.inventory),
            "errors": sum(x["severity"] == "error" for x in self.findings),
            "findings": self.findings,
        }

    def run_command(self, args, log):
        # No shell, no user-supplied command templates, all writes inside run directory.
        args = list(args)
        if Path(args[0]).name == "rtg":
            args.insert(1, "RTG_MEM=" + self.c.get("backend_memory", "1G"))
        args[0] = shutil.which(args[0]) or args[0]
        self.commands.append(args)
        dump(self.out / "backend_commands.json", self.commands)
        with open(log, "w") as f:
            try:
                r = subprocess.run(
                    args,
                    stdout=f,
                    stderr=subprocess.STDOUT,
                    timeout=self.c.get("backend_timeout", 600),
                )
            except subprocess.TimeoutExpired:
                raise InputError(
                    f"Backend timed out after {self.c.get('backend_timeout',600)} seconds; see {log}"
                ) from None
        if r.returncode:
            raise InputError(f"Backend exited {r.returncode}; see {log}")

    def prepare_sites(self, variants, path):
        contigs = sorted({x[0] for x in variants})
        with open(path, "w") as f:
            f.write("##fileformat=VCFv4.2\n")
            for chrom in contigs:
                f.write(f"##contig=<ID={chrom}>\n")
            f.write("#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n")
            for chrom, pos, ref, alt in sorted(variants):
                f.write(f"{chrom}\t{pos}\t.\t{ref}\t{alt}\t.\tPASS\t.\n")
        compressed = str(path) + ".gz"
        self.run_command(
            ["bcftools", "view", "--no-version", "-Oz", "-o", compressed, str(path)],
            str(path) + ".compress.log",
        )
        self.run_command(
            ["bcftools", "index", "-t", compressed], str(path) + ".index.log"
        )
        return compressed

    def rtg_metrics(self, calls, truth, tag):
        work = self.out / "backend" / tag
        work.mkdir(parents=True, exist_ok=True)
        # Empty-set cases have unambiguous counts, and RTG need not accept empty files.
        if not calls or not truth:
            return metrics(0, len(calls), len(truth)), "rtg-boundary-counts", None
        cp = self.prepare_sites(calls, work / "calls.vcf")
        tp = self.prepare_sites(truth, work / "truth.vcf")
        complete = work / "rtg" / "done"
        expected = [
            work / "rtg" / n
            for n in ("tp.vcf.gz", "tp-baseline.vcf.gz", "fp.vcf.gz", "fn.vcf.gz")
        ]
        if not (complete.is_file() and all(p.is_file() for p in expected)):
            cmd = [
                "rtg",
                "vcfeval",
                "-b",
                tp,
                "-c",
                cp,
                "-t",
                self.c["sdf"],
                "-o",
                str(work / "rtg"),
                "--sample",
                "ALT,ALT",
                "--squash-ploidy",
                "--all-records",
                "--no-roc",
                "--threads",
                str(self.c.get("backend_threads", 1)),
            ]
            # Both populations already restricted to identical fixed BED; SNVs have no anchor span.
            self.run_command(cmd, work / "rtg.log")
        from .inputs import open_text

        def count(name):
            with open_text(work / "rtg" / name) as f:
                return sum(1 for l in f if l.strip() and not l.startswith("#"))

        tc, tb, fp, fn = [
            count(n)
            for n in ("tp.vcf.gz", "tp-baseline.vcf.gz", "fp.vcf.gz", "fn.vcf.gz")
        ]
        if tc + fp != len(calls) or tb + fn != len(truth):
            raise InputError(
                f"RTG counts do not cover the frozen SNV population in {tag}; inspect backend logs"
            )
        exact = exact_metrics(calls, truth)
        check = dict(
            tag=tag,
            rtg_tp_call=tc,
            rtg_tp_truth=tb,
            exact_allele_tp=len(calls & truth),
            rtg_minus_exact_tp=tc - len(calls & truth),
            exact_allele_counts={
                k: exact[k] for k in ("tp_call", "tp_truth", "fp", "fn")
            },
            differs_from_exact=(tc != exact["tp_call"] or tb != exact["tp_truth"]),
            meaning="Supplementary backend semantics check, not a replacement for RTG. Colocated ALT records can compete for haploid paths.",
        )
        return metrics(tc, fp, fn, tb), "rtg", check

    def evaluate(self):
        if not self.inspected or any(x["severity"] == "error" for x in self.findings):
            raise InputError(
                "Evaluation blocked by input validation; see findings.json"
            )
        for gi, (g, indexes) in enumerate(sorted(self.groups.items())):
            sample, plat, level, unit = g
            bed = self.beds[g]
            base = dict(sample=sample, platform=plat, level=level, unit=unit)
            callsets = {i: self.sets[("call", i, bed.path)] for i in indexes}
            for ia, ib in itertools.combinations(indexes, 2):
                self.results["concordance"].append(
                    dict(
                        base,
                        caller_a=self.c["calls"][ia]["caller"],
                        caller_b=self.c["calls"][ib]["caller"],
                        **concordance(callsets[ia], callsets[ib]),
                    )
                )
            truths = [
                (i, r) for i, r in enumerate(self.c["truths"]) if r["sample"] == sample
            ]
            for i in indexes:
                caller = self.c["calls"][i]["caller"]
                if not truths:
                    self.results["per_sample"].append(
                        dict(
                            base,
                            caller=caller,
                            mode="concordance",
                            eligible_calls=len(callsets[i]),
                        )
                    )
                for ti, t in truths:
                    truth = self.sets[("truth", ti, bed.path)]
                    if self.c["backend"] == "rtg":
                        m, backend, check = self.rtg_metrics(
                            callsets[i], truth, f"g{gi}-call{i}-truth{ti}"
                        )
                        if check:
                            self.results["backend_checks"].append(
                                dict(
                                    base,
                                    caller=caller,
                                    reference_id=t["reference_id"],
                                    **check,
                                )
                            )
                    else:
                        m, backend = (
                            exact_metrics(callsets[i], truth),
                            "snv-demo (restricted exact allele set comparison)",
                        )
                    self.results["per_sample"].append(
                        dict(
                            base,
                            caller=caller,
                            reference_id=t["reference_id"],
                            mode="reference",
                            evaluation_mode="record-alt",
                            backend=backend,
                            eligible_calls=len(callsets[i]),
                            eligible_truth=len(truth),
                            **m,
                        )
                    )
        buckets = defaultdict(list)
        for r in self.results["per_sample"]:
            if r["mode"] == "reference":
                buckets[
                    (r["platform"], r["level"], r["reference_id"], r["caller"])
                ].append(r)
        for (p, l, ref, caller), rows in sorted(buckets.items()):
            s = dict(
                platform=p,
                level=l,
                reference_id=ref,
                caller=caller,
                units=len(rows),
                samples=len({r["sample"] for r in rows}),
            )
            for k in ("precision", "recall", "f1"):
                v = [r[k] for r in rows if r[k] is not None]
                s[k + "_macro"] = sum(v) / len(v) if v else None
                s[k + "_defined_units"] = len(v)
            self.results["summaries"].append(s)
        # Only rank callers sharing exactly the same population for each stratum.
        rank_groups = defaultdict(list)
        for s in self.results["summaries"]:
            rank_groups[(s["platform"], s["level"], s["reference_id"])].append(s)
        for key, rows in rank_groups.items():
            populations = [
                {(r["sample"], r["unit"]) for r in buckets[(*key, s["caller"])]}
                for s in rows
            ]
            complete = all(p == populations[0] for p in populations)
            for s in rows:
                s["rank_f1"] = (
                    (
                        1
                        + sum(
                            o["f1_macro"] > s["f1_macro"]
                            for o in rows
                            if o["f1_macro"] is not None
                        )
                    )
                    if complete and len(rows) > 1 and s["f1_macro"] is not None
                    else None
                )
            if not complete:
                self.finding(
                    "warning",
                    "unequal_population",
                    f"{key}: caller populations differ; macro rankings suppressed",
                )
        self.evaluated = True
        self.save_results()
        return {
            "result_rows": len(self.results["per_sample"]),
            "concordance_pairs": len(self.results["concordance"]),
            "next": "diagnose or report",
        }

    def diagnose(self, checks):
        if not self.evaluated:
            raise InputError("Diagnostics require computed results")
        supplementary = []
        rows = [r for r in self.results["per_sample"] if r["mode"] == "reference"]
        if "variation" in checks:
            grouped = defaultdict(list)
            for r in rows:
                if r["f1"] is not None:
                    grouped[
                        (r["platform"], r["level"], r["reference_id"], r["caller"])
                    ].append(r)
            for key, rr in sorted(grouped.items()):
                # First average units within each sample; no pseudoreplication.
                samplevals = defaultdict(list)
                for r in rr:
                    samplevals[r["sample"]].append(r["f1"])
                vals = {s: sum(v) / len(v) for s, v in samplevals.items()}
                if len(vals) >= 2:
                    spread = max(vals.values()) - min(vals.values())
                    supplementary.append(
                        dict(
                            kind="sample_variation",
                            stratum=list(key),
                            sample_mean_f1=vals,
                            range=spread,
                            threshold=self.c["variation_threshold"],
                            applicable=True,
                            reason="At least two samples have defined F1; range is descriptive and no significance test is performed.",
                            flagged=spread >= self.c["variation_threshold"],
                            inference="descriptive range; no significance test",
                        )
                    )
        if "reference_rankings" in checks:
            bygroup = defaultdict(lambda: defaultdict(dict))
            for r in rows:
                if r["f1"] is not None:
                    bygroup[group_key(r)][r["reference_id"]][r["caller"]] = r["f1"]
            for g, refs in sorted(bygroup.items()):
                for a, b in itertools.combinations(sorted(refs), 2):
                    shared = sorted(refs[a].keys() & refs[b].keys())
                    for caller in shared:
                        if {a, b} == {"WES_GATK_FreeBayes_shared", "WES_hap_PASS3"}:
                            ref_a, ref_b = "WES_hap_PASS3", "WES_GATK_FreeBayes_shared"
                        else:
                            ref_a, ref_b = a, b
                        aa = next(
                            r
                            for r in rows
                            if group_key(r) == g
                            and r["caller"] == caller
                            and r["reference_id"] == ref_a
                        )
                        bb = next(
                            r
                            for r in rows
                            if group_key(r) == g
                            and r["caller"] == caller
                            and r["reference_id"] == ref_b
                        )
                        deltas = {
                            ("delta_" + k + "_pp"): (
                                100 * (bb[k] - aa[k])
                                if aa[k] is not None and bb[k] is not None
                                else None
                            )
                            for k in ("precision", "recall", "f1")
                        }
                        self.results["reference_sensitivity"].append(
                            dict(
                                sample=g[0],
                                platform=g[1],
                                level=g[2],
                                unit=g[3],
                                caller=caller,
                                reference_a=ref_a,
                                reference_b=ref_b,
                                contrast_label=(
                                    "GATK＋FreeBayes 交集参考减去 GATK 参考"
                                    if {a, b}
                                    == {"WES_GATK_FreeBayes_shared", "WES_hap_PASS3"}
                                    else f"{ref_b} minus {ref_a}"
                                ),
                                **deltas,
                            )
                        )
                    changes = []
                    for ca, cb in itertools.combinations(shared, 2):
                        da, db = refs[a][ca] - refs[a][cb], refs[b][ca] - refs[b][cb]
                        if da * db < 0:
                            changes.append([ca, cb])
                    if len(shared) < 2:
                        supplementary.append(
                            dict(
                                kind="reference_ranking",
                                group=list(g),
                                references=[a, b],
                                shared_callers=shared,
                                applicable=False,
                                reason="Requires at least two common callers with defined metrics under both references.",
                                reversed_pairs=[],
                                flagged=None,
                            )
                        )
                    else:
                        supplementary.append(
                            dict(
                                kind="reference_ranking",
                                group=list(g),
                                references=[a, b],
                                shared_callers=shared,
                                reversed_pairs=changes,
                                applicable=True,
                                reason="At least two common callers have defined metrics under both references.",
                                flagged=bool(changes),
                                inference="within-unit pairwise ordering reversals; ties are not reversals",
                            )
                        )
                if len(refs) < 2:
                    supplementary.append(
                        dict(
                            kind="reference_ranking",
                            group=list(g),
                            references=sorted(refs),
                            shared_callers=[],
                            applicable=False,
                            reason=f"Requires at least two reference sets with defined metrics; found {len(refs)}.",
                            flagged=None,
                            reversed_pairs=[],
                        )
                    )
            if not bygroup:
                supplementary.append(
                    dict(
                        kind="reference_ranking",
                        applicable=False,
                        reason="No units with defined reference metrics.",
                        flagged=None,
                        reversed_pairs=[],
                    )
                )
        if "variation" in checks:
            allstrata = {
                (r["platform"], r["level"], r["reference_id"], r["caller"])
                for r in rows
            }
            assessed = {
                tuple(x["stratum"])
                for x in supplementary
                if x.get("kind") == "sample_variation" and x.get("applicable") is True
            }
            for key in sorted(allstrata - assessed):
                matching = [
                    r
                    for r in rows
                    if (r["platform"], r["level"], r["reference_id"], r["caller"])
                    == key
                    and r["f1"] is not None
                ]
                n = len({r["sample"] for r in matching})
                if n < 2:
                    supplementary.append(
                        dict(
                            kind="sample_variation",
                            stratum=list(key),
                            applicable=False,
                            flagged=None,
                            reason=f"Requires at least two samples with defined F1; found {n}.",
                        )
                    )
        self.results["supplementary"] = supplementary
        self.diagnosed = True
        self.save_results()
        return {
            "supplementary_rows": len(supplementary),
            "flags": sum(bool(x.get("flagged")) for x in supplementary),
        }

    def save_results(self):
        display_metric = lambda value: "NA" if value is None else f"{value:.3f}"
        interpretations = []
        for s in self.results["summaries"]:
            rank = f", rank {s['rank_f1']}" if s["rank_f1"] is not None else ""
            interpretations.append(
                {
                    "text": f"{s['caller']} has macro precision={display_metric(s['precision_macro'])}, recall={display_metric(s['recall_macro'])}, F1={display_metric(s['f1_macro'])}{rank} for {s['platform']}/{s['level']}/{s['reference_id']} across {s['units']} units; relative to supplied reference only.",
                    "table": "summaries.tsv",
                    "selector": {
                        k: s[k] for k in ("platform", "level", "reference_id", "caller")
                    },
                }
            )
        if not self.results["summaries"] and self.evaluated:
            interpretations.append(
                {
                    "text": "No sample-matched truth was used. Caller agreement is descriptive and cannot establish accuracy, precision or recall.",
                    "table": "concordance.tsv",
                }
            )
        for s in self.results["supplementary"]:
            if s["flagged"] and s["kind"] == "reference_ranking":
                interpretations.append(
                    {
                        "text": f"{' / '.join(s['group'])}: caller ordering reverses for {s['reversed_pairs']} between {s['references']}; reference-dependent descriptive finding.",
                        "table": "supplementary.tsv",
                    }
                )
            elif s["flagged"] and s["kind"] == "sample_variation":
                interpretations.append(
                    {
                        "text": f"{s['stratum']}: sample-mean F1 range {s['range']:.4f} reaches the predefined threshold {s['threshold']}; descriptive variation only.",
                        "table": "supplementary.tsv",
                    }
                )
        differing = [
            r for r in self.results["backend_checks"] if r["differs_from_exact"]
        ]
        if differing:
            interpretations.append(
                {
                    "text": f"{len(differing)} RTG comparisons differ from exact allele-set intersections. The primary RTG results are retained; inspect colocated ALT records and the backend semantics check before interpretation.",
                    "table": "backend_checks.tsv",
                }
            )
        for r in self.results.get("workflow_comparison", []):
            if r["workflow"] == "engine_record_ALT_SNV":
                delta = ", ".join(
                    f"{k}={v:+d}" for k, v in r["delta_vs_original_SNV"].items()
                )
                interpretations.append(
                    {
                        "text": f"{r['sample']} / {r['caller']} / {r['reference_id']}: SNV engine minus original SNV classification subset ({delta}); values are from the workflow comparison table. Complete-variant counts are a separate population.",
                        "table": "workflow_comparison.tsv",
                    }
                )
        self.results["interpretations"] = interpretations
        dump(self.out / "results.json", self.results)
        dump(self.out / "findings.json", self.findings)
        dump(self.out / "backend_commands.json", self.commands)
        for name in (
            "per_sample",
            "concordance",
            "summaries",
            "supplementary",
            "backend_checks",
            "reference_sensitivity",
            "workflow_comparison",
            "workflow_policy",
            "workflow_inputs",
            "workflow_difference_summary",
            "workflow_historical",
            "workflow_agreement",
        ):
            rows = self.results.get(name, [])
            with open(self.out / (name + ".tsv"), "w", newline="") as f:
                if rows:
                    fields = list(dict.fromkeys(k for r in rows for k in r))
                    w = csv.DictWriter(f, fields, delimiter="\t", lineterminator="\n")
                    w.writeheader()
                    for r in rows:
                        w.writerow(
                            {
                                k: (
                                    json.dumps(v, sort_keys=True)
                                    if isinstance(v, (dict, list))
                                    else ("NA" if v is None else v)
                                )
                                for k, v in r.items()
                            }
                        )
