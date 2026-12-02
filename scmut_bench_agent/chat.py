"""Terminal UI; model transport and validated tools live in chat_client.py."""

import csv
import json
import shutil
import uuid
from pathlib import Path
from .inputs import InputError


def terminal_chat(run):
    run = Path(run).resolve()
    source = run / "tables/performance.tsv"
    if not source.is_file():
        raise InputError("Run has no tables/performance.tsv")
    with source.open() as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        if not {"sample", "caller", "reference_id", "precision", "recall", "f1"} <= set(
            reader.fieldnames or []
        ):
            raise InputError("This run has no reference performance table to query.")
    with source.open() as handle:
        if any(r.get("level") in ("celltype","cell") for r in csv.DictReader(handle,delimiter="\t")):
            raise InputError("Cell-type or single-cell results require chat --agent to retain the appropriate unit/patient hierarchy.")
    if not shutil.which("codex"):
        raise InputError(
            "Install/login to Codex on the host before using chat; see README."
        )
    from .chat_client import Client, DEFAULT_LABELS

    config = run / "pipeline_config.json"
    if config.is_file():
        mapping = json.loads(config.read_text()).get("reference_labels", {})
        labels = {
            display: internal for internal, display in mapping.items()
        } or DEFAULT_LABELS
    else:
        labels = DEFAULT_LABELS
    logdir = run / "chat_sessions" / uuid.uuid4().hex
    client = None
    try:
        client = Client(logdir, source=source, labels=labels, run_id=run.name)
        print(
            f"Report: {run.name}. Enter a question; /quit exits. Queries use this run only.",
            flush=True,
        )
        while True:
            try:
                prompt = input("You> ").strip()
            except EOFError:
                break
            if prompt in ("/quit", "/exit"):
                break
            if not prompt:
                continue
            result = client.ask(prompt)
            for call in result["tool_calls"]:
                print(
                    "Tool: "
                    + call["tool"]
                    + " "
                    + json.dumps(call["arguments"], ensure_ascii=False),
                    flush=True,
                )
            print("Assistant> " + result["answer"], flush=True)
            print(
                "Scope: " + json.dumps(result["selection"], ensure_ascii=False),
                flush=True,
            )
        print("Session record: " + str(logdir / "session.json"), flush=True)
    finally:
        if client is not None:
            client.close()
