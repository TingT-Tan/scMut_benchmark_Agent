"""Read-only input parsing. No indexing or normalization of original files."""

import bisect
import csv
import gzip
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


class InputError(ValueError):
    pass


def read_json(path):
    return json.loads(Path(path).read_text())


def dump(path, obj):
    Path(path).write_text(
        json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def open_text(path):
    return gzip.open(path, "rt") if str(path).endswith(".gz") else open(path)


def table(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def resolve(path, base):
    return str((base / path).resolve()) if path else None


def load_config(path):
    p = Path(path).resolve()
    c = read_json(p)
    allowed = {
        "manifest",
        "truth_manifest",
        "backend",
        "fasta",
        "sdf",
        "bed",
        "filter",
        "max_steps",
        "variation_threshold",
        "attachments",
        "description",
        "evaluation_mode",
        "backend_memory",
        "backend_threads",
        "backend_timeout",
        "r_plot",
        "workflow_comparison",
    }
    if set(c) - allowed:
        raise InputError(f"Unknown configuration keys: {sorted(set(c) - allowed)}")
    if "manifest" not in c:
        raise InputError("manifest is required")
    for k in ("manifest", "truth_manifest", "fasta", "sdf", "bed"):
        if c.get(k):
            c[k] = resolve(c[k], p.parent)
    c.setdefault("backend", "rtg")
    c.setdefault("filter", "PASS_or_dot")
    c.setdefault("max_steps", 8)
    c.setdefault("variation_threshold", 0.2)
    c.setdefault("evaluation_mode", "record-alt")
    c.setdefault("backend_memory", "1G")
    c.setdefault("backend_threads", 1)
    c.setdefault("backend_timeout", 600)
    if c["evaluation_mode"] != "record-alt":
        raise InputError(
            "Only explicitly labeled record-alt mode is implemented; GT is not used for inclusion or matching"
        )
    if not isinstance(c["backend_memory"], str) or not re.fullmatch(
        r"[1-9][0-9]*[MGmg]", c["backend_memory"]
    ):
        raise InputError("backend_memory must be a positive integer followed by M or G")
    for k in ("backend_threads", "backend_timeout"):
        if type(c[k]) is not int or c[k] < 1:
            raise InputError(f"{k} must be a positive integer")
    if c.get("r_plot"):
        r = c["r_plot"]
        if not isinstance(r, dict) or set(r) != {"source", "rscript"}:
            raise InputError("r_plot needs exactly source (original Rmd) and rscript")
        for k in r:
            r[k] = resolve(r[k], p.parent)
    if c.get("workflow_comparison"):
        w = c["workflow_comparison"]
        if (
            not isinstance(w, dict)
            or set(w) != {"caller", "bookdown_dir"}
            or not (
                isinstance(w["caller"], str)
                or (
                    isinstance(w["caller"], list)
                    and w["caller"]
                    and all(isinstance(x, str) for x in w["caller"])
                )
            )
        ):
            raise InputError(
                "workflow_comparison needs caller (name or list) and bookdown_dir"
            )
        w["bookdown_dir"] = resolve(w["bookdown_dir"], p.parent)
        if c["backend"] != "rtg" or c["max_steps"] < 6:
            raise InputError(
                "workflow_comparison requires rtg backend and max_steps >=6"
            )
    if c["backend"] not in ("rtg", "snv-demo") or c["filter"] not in (
        "PASS_or_dot",
        "PASS",
    ):
        raise InputError(
            "backend must be rtg or snv-demo; filter must be PASS_or_dot or PASS"
        )
    if type(c["max_steps"]) is not int or not 4 <= c["max_steps"] <= 20:
        raise InputError("max_steps must be an integer in [4,20]")
    if (
        not isinstance(c["variation_threshold"], (int, float))
        or not 0 <= c["variation_threshold"] <= 1
    ):
        raise InputError("variation_threshold must be in [0,1]")
    for a in c.setdefault("attachments", []):
        if set(a) != {"path", "kind", "description"} or a["kind"] not in (
            "annotation",
            "precomputed",
        ):
            raise InputError(
                "attachments need path, kind (annotation/precomputed), description"
            )
        a["path"] = resolve(a["path"], p.parent)
    c["calls"] = table(c["manifest"])
    c["truths"] = table(c["truth_manifest"]) if c.get("truth_manifest") else []
    for rows, kind, source in (
        (c["calls"], "call", c["manifest"]),
        (c["truths"], "truth", c.get("truth_manifest")),
    ):
        for i, r in enumerate(rows):
            required = (
                {"sample", "caller", "platform", "level", "vcf"}
                if kind == "call"
                else {"sample", "reference_id", "vcf"}
            )
            if not required <= r.keys() or any(not r[k] for k in required):
                raise InputError(f"{kind} row {i+1} needs {sorted(required)}")
            for k in ("vcf", "bed"):
                if r.get(k):
                    r[k] = resolve(r[k], Path(source).parent)
            if kind == "call" and (
                r["platform"] not in ("10x", "Smart-seq2")
                or r["level"] not in ("pool", "celltype", "cell")
            ):
                raise InputError(
                    "Explicit platform (10x/Smart-seq2) and level (pool/celltype/cell) required; never infer from alleles"
                )
            r.setdefault("unit", r["sample"])
    if not c["calls"]:
        raise InputError("Manifest has no callsets")
    keys = [
        (r["sample"], r["platform"], r["level"], r["unit"], r["caller"])
        for r in c["calls"]
    ]
    if len(keys) != len(set(keys)):
        raise InputError(
            "Duplicate sample/platform/level/unit/caller; use unit for cell or celltype identity"
        )
    tkeys = [(r["sample"], r["reference_id"]) for r in c["truths"]]
    if len(tkeys) != len(set(tkeys)):
        raise InputError("Duplicate sample/reference_id in truth manifest")
    return c


class Bed:
    """0-based half-open BED; merged intervals and logarithmic membership."""

    def __init__(self, path=None):
        self.path = path
        self.intervals = defaultdict(list)
        if path:
            with open(path) as f:
                for n, line in enumerate(f, 1):
                    if not line.strip() or line.startswith(("#", "track", "browser")):
                        continue
                    t = line.split()
                    try:
                        chrom, start, end = t[0], int(t[1]), int(t[2])
                        if start < 0 or end <= start:
                            raise ValueError()
                    except (ValueError, IndexError):
                        raise InputError(f"Invalid BED line {n}: {path}") from None
                    self.intervals[chrom].append((start, end))
            if not self.intervals:
                raise InputError(f"BED has no intervals: {path}")
            for chrom, intervals in self.intervals.items():
                merged = []
                for start, end in sorted(intervals):
                    if merged and start <= merged[-1][1]:
                        merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
                    else:
                        merged.append((start, end))
                self.intervals[chrom] = merged
        self.starts = {k: [a for a, b in v] for k, v in self.intervals.items()}

    def contains(self, chrom, pos):
        if not self.path:
            return True
        i = bisect.bisect_right(self.starts.get(chrom, []), pos - 1) - 1
        return i >= 0 and pos - 1 < self.intervals[chrom][i][1]


class Fasta:
    """Read existing .fai without modifying FASTA. Small unindexed FASTA supported."""

    def __init__(self, path):
        self.path = path
        self.index, self.sequences = {}, {}
        if Path(path + ".fai").is_file():
            for line in Path(path + ".fai").read_text().splitlines():
                t = line.split("\t")
                self.index[t[0]] = tuple(map(int, t[1:5]))
        else:
            if Path(path).stat().st_size > 10_000_000:
                raise InputError(
                    "Large FASTA requires an existing .fai; prototype never indexes original inputs"
                )
            name = None
            for line in Path(path).read_text().splitlines():
                if line.startswith(">"):
                    name = line[1:].split()[0]
                    self.sequences[name] = ""
                elif name:
                    self.sequences[name] += line.strip().upper()
        self.handle = open(path, "rb")

    def base(self, chrom, pos):
        if self.sequences:
            seq = self.sequences.get(chrom, "")
            return seq[pos - 1 : pos] if pos > 0 else ""
        if chrom not in self.index:
            return ""
        length, offset, bases, width = self.index[chrom]
        if not 1 <= pos <= length:
            return ""
        self.handle.seek(offset + (pos - 1) // bases * width + (pos - 1) % bases)
        return self.handle.read(1).decode().upper()

    def close(self):
        self.handle.close()


def vcf_samples(path):
    with open_text(path) as f:
        for l in f:
            if l.startswith("#CHROM\t"):
                return l.rstrip().split("\t")[9:]
    raise InputError(f"Missing #CHROM header: {path}")


def inspect_vcf(row, bed, policy, fasta=None):
    counts = Counter()
    variants, contigs, refs = set(), set(), []
    header, norm, last, seen_contigs = None, False, None, set()
    sorted_ok = True
    with open_text(row["vcf"]) as f:
        for n, line in enumerate(f, 1):
            if line.startswith("##"):
                norm |= line.startswith("##bcftools_normCommand=")
                if line.startswith(("##reference=", "##assembly=")):
                    refs.append(line.strip())
                continue
            if line.startswith("#CHROM\t"):
                if header is not None:
                    raise InputError(f"Repeated VCF header: {row['vcf']}")
                header = line.rstrip("\n").split("\t")
                if header[:8] != [
                    "#CHROM",
                    "POS",
                    "ID",
                    "REF",
                    "ALT",
                    "QUAL",
                    "FILTER",
                    "INFO",
                ]:
                    raise InputError(f"Invalid VCF columns: {row['vcf']}")
                continue
            if line.startswith("#") or not line.strip():
                continue
            if header is None:
                raise InputError(f"Record before VCF header: {row['vcf']}")
            t = line.rstrip("\n").split("\t")
            try:
                chrom, pos, ref, alt, filt = t[0], int(t[1]), t[3], t[4], t[6]
                if pos < 1 or len(t) != len(header):
                    raise ValueError()
            except (IndexError, ValueError):
                raise InputError(f"Malformed VCF record {n}: {row['vcf']}") from None
            counts["records"] += 1
            formats = dict(zip(t[8].split(":"), t[9].split(":"))) if len(t) > 9 else {}
            gt = formats.get("GT")
            counts["GT_" + genotype_category(gt)] += 1
            if formats.get("FT") not in (None, ".", "PASS"):
                counts["FORMAT_FT_failed"] += 1
            contigs.add(chrom)
            if last:
                if (
                    chrom == last[0]
                    and pos < last[1]
                    or chrom != last[0]
                    and chrom in seen_contigs
                ):
                    sorted_ok = False
            seen_contigs.add(chrom)
            last = chrom, pos
            if "," in alt:
                counts["excluded_multiallelic"] += 1
                continue
            if (
                len(ref) != 1
                or len(alt) != 1
                or ref not in "ACGT"
                or alt not in "ACGT"
                or ref == alt
            ):
                counts["excluded_non_SNV"] += 1
                continue
            counts["biallelic_SNV_records"] += 1
            if fasta and fasta.base(chrom, pos) != ref:
                counts["reference_mismatch"] += 1
            if filt not in (("PASS", ".") if policy == "PASS_or_dot" else ("PASS",)):
                counts["excluded_filter"] += 1
                continue
            if not bed.contains(chrom, pos):
                counts["excluded_region"] += 1
                continue
            key = chrom, pos, ref, alt
            if key in variants:
                counts["duplicate_eligible_records"] += 1
            variants.add(key)
    if header is None:
        raise InputError(f"Missing VCF header: {row['vcf']}")
    samples = header[9:]
    selected = row.get("vcf_sample")
    if selected and selected not in samples:
        raise InputError(f"vcf_sample {selected} absent from {row['vcf']}: {samples}")
    if len(samples) > 1 and not selected:
        raise InputError(f"Multi-sample VCF requires vcf_sample: {row['vcf']}")
    if len(samples) > 1:
        raise InputError(
            "Multi-sample records not supported in record-ALT prototype; export a single sample first"
        )
    counts["eligible_unique_SNVs"] = len(variants)
    alleles_by_site = defaultdict(set)
    for chrom, pos, ref, alt in variants:
        alleles_by_site[(chrom, pos, ref)].add(alt)
    colocated = sorted(
        (c, p, r, sorted(a)) for (c, p, r), a in alleles_by_site.items() if len(a) > 1
    )
    counts["eligible_sites_with_multiple_ALT_records"] = len(colocated)
    return variants, {
        "path": row["vcf"],
        "biological_sample": row["sample"],
        "vcf_samples": samples,
        "selected_sample": selected or (samples[0] if samples else None),
        "counts": dict(counts),
        "contigs": sorted(contigs),
        "coordinate_sorted": sorted_ok,
        "normalization_header": norm,
        "reference_metadata": refs,
        "normalization_assessment": "Biallelic SNVs require no left alignment; other representations excluded, normalization not certified",
        "colocated_ALT_examples": colocated[:10],
        "reference_bases_checked": bool(fasta),
    }


def identity_conflict(label, biological):
    # Detect explicit patient IDs; generic names and suffix aliases remain unverified.
    a = re.match(r"^(P\d+)_cSCC(?:_|$)", label or "")
    b = re.match(r"^(P\d+)_cSCC(?:_|$)", biological)
    return bool(a and b and a[1] != b[1])


def genotype_category(gt):
    if gt is None or gt in (".", "./.", ".|."):
        return "missing"
    alleles = re.split(r"[/|]", gt)
    if "." in alleles:
        return "partial_missing"
    if all(a == "0" for a in alleles):
        return "hom_ref"
    return "non_ref"
