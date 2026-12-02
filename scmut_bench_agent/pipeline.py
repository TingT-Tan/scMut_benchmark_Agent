"""Config-driven offline CLI: existing engine -> fixed R plots -> static report."""

import argparse, json, os, platform, shutil, subprocess, sys
from pathlib import Path
from .inputs import load_config, dump, InputError, sha
from .engine import Engine, software_versions
from .report import render


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    args = parser.parse_args(argv)
    path = Path(args.config).resolve()
    spec = json.loads(path.read_text())
    if "smartseq" in spec:
        from .smartseq import run_pipeline
        return run_pipeline(path, spec)
    allowed = {"evaluation", "output", "sample_beds", "reference_labels", "rscript"}
    if set(spec) - allowed:
        raise InputError("Unknown pipeline keys: " + str(set(spec) - allowed))
    missing_keys = {"evaluation", "output"} - set(spec)
    if missing_keys:
        raise InputError("Missing pipeline keys: " + ", ".join(sorted(missing_keys)))
    resolve = lambda x: str((path.parent / x).resolve())
    cfg = load_config(resolve(spec["evaluation"]))
    if cfg.get("workflow_comparison") or cfg.get("r_plot"):
        raise InputError("Use fixed R modules; omit workflow_comparison and r_plot")
    if len({(r["platform"], r["level"]) for r in cfg["calls"]}) != 1:
        raise InputError("Use a separate run for each platform/level")
    level = cfg["calls"][0]["level"]
    if level not in ("pool", "celltype"):
        raise InputError("This CLI supports pool or 10x celltype level")
    beds = {s: resolve(p) for s, p in spec.get("sample_beds", {}).items()}
    for row in cfg["calls"] + cfg["truths"]:
        if row["sample"] in beds:
            if row.get("bed") and row["bed"] != beds[row["sample"]]:
                raise InputError("Conflicting BED assignments")
            row["bed"] = beds[row["sample"]]
    if level == "celltype":
        from .celltype import validate
        validate(cfg)
    rscript = spec.get("rscript", "Rscript")
    rscript = shutil.which(rscript)
    if not rscript:
        raise InputError("Rscript not found")
    required = ["rtg", "bcftools"] if cfg["backend"] == "rtg" else ["bcftools"]
    missing = [x for x in required if not shutil.which(x)]
    if missing:
        raise InputError("Missing tools: " + ", ".join(missing))
    packages = 'for(p in c("ggplot2","dplyr","tidyr","pheatmap","scales")) {if(!requireNamespace(p,quietly=TRUE)) stop(paste("Missing R package",p))}'
    subprocess.run([rscript, "--vanilla", "-e", packages], check=True)
    out = Path(resolve(spec["output"]))
    if out.exists():
        raise InputError("Output exists; select a new directory: " + str(out))
    out.mkdir(parents=True)
    backend = out / "benchmark"
    backend.mkdir()
    dump(out / "pipeline_config.json", spec)
    dump(backend / "config.json", cfg)
    versions = software_versions(cfg)
    dump(
        backend / "plan.json",
        {
            "planner": "offline deterministic pipeline",
            "versions": versions,
            "config": cfg,
            "actions": [
                "inspect",
                "evaluate",
                "diagnose reference_rankings",
                "fixed_R_plot",
                "static_report",
            ],
        },
    )
    if level == "celltype":
        from .celltype import run as run_celltype
        commands = run_celltype(cfg, out, rscript, spec.get("reference_labels"))
        dump(out / "pipeline_outcome.json", {"status":"complete", "model_used":False, "versions":versions, "backend_commands":commands, "input_config_sha256":sha(path)})
        print("Complete: " + str(out / "report.html"), flush=True)
        return
    e = Engine(cfg, backend)
    print("Input inspection", flush=True)
    e.inspect()
    if any(x["severity"] == "error" for x in e.findings):
        raise InputError("Input inspection failed; see benchmark/findings.json")
    print("Benchmark", flush=True)
    e.evaluate()
    if cfg["truths"]:
        e.diagnose(["reference_rankings"])
    print("Fixed R plots and static report", flush=True)
    render(backend, out, rscript, spec.get("reference_labels"))
    dump(
        out / "pipeline_outcome.json",
        {
            "status": "complete",
            "model_used": False,
            "versions": versions,
            "python": sys.executable,
            "Rscript": rscript,
            "backend_commands": len(e.commands),
            "input_config_sha256": sha(path),
        },
    )
    print("Complete: " + str(out / "report.html"), flush=True)


if __name__ == "__main__":
    main()
