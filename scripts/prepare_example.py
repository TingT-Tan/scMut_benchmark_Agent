#!/usr/bin/env python3
"""Resolve portable example paths into a local, credential-free workspace file."""
import argparse,json,os,shutil
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--sif',default=os.environ.get('SCMUT_SIF'));a=p.parse_args()
if not a.sif:p.error('Set SCMUT_SIF or pass --sif')
sif=Path(a.sif).expanduser().resolve()
if not sif.is_file():p.error('SIF file not found')
runtime=shutil.which('apptainer') or shutil.which('singularity')
if not runtime:p.error('Install Apptainer or Singularity first')
root=Path(__file__).resolve().parents[1];inputs=root/'examples/benchmark_inputs';out=root/'outputs/agent'
s={'allowed_roots':[str(inputs)],'output_root':str(out),'sif':str(sif),'singularity':runtime,'snapshot_bytes':268435456,'max_files':5000,'job_timeout':1200,'llm_summary':True,'interpretation_timeout':100}
f=inputs/'settings.local.json';f.write_text(json.dumps(s,indent=2)+'\n');f.chmod(0o600);print('Prepared',f)
