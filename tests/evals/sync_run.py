#!/usr/bin/env python3
"""Rejoue les scénarios de synchronisation du palier C par `arc_sync_run.py` (Crush), avec un vrai modèle.

Données fictives et faux serveur Garmin, mais appels payants chez OpenRouter. À lancer dans l'image du chat :

    docker run --rm --memory 1g --memory-swap 1g --env-file ~/.config/ai-running-coach/llm.env \\
        -v "$PWD:/moteur:ro" IMAGE python3 /moteur/tests/evals/sync_run.py --model openrouter/… [cas…]

Une ligne JSON par passage ; code 1 si un passage échoue.
"""

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "scripts"))
import runner  # noqa: E402
import arc_sync_run  # noqa: E402


def skill_prompt(lookback: int) -> str:
    """Même consigne que `skill_prompt` de daily-sync.sh : le skill sans son en-tête."""
    text = (runner.REPO / "skills/garmin-daily-sync/SKILL.md").read_text(encoding="utf-8")
    return f"lookback_days={lookback}. Follow these instructions exactly:\n" + text.split("---\n", 2)[2]


def peak_mb():
    """Pic mémoire du conteneur (cgroup v2), None ailleurs."""
    try:
        return int(Path("/sys/fs/cgroup/memory.peak").read_text()) // 2**20
    except (OSError, ValueError):
        return None


def one(case: dict, args) -> dict:
    with tempfile.TemporaryDirectory(prefix="arc-sync-") as tmp:
        root = Path(tmp)
        workspace = runner.build_workspace(root, case)
        (workspace / "opencode.json").write_text(json.dumps({"provider": {"openrouter": {"models": {
            args.model.split("/", 1)[1]: {"options": {"provider": {"zdr": True, "data_collection": "deny"}}}}}}}))
        tokens = str(root / runner.FAKE_TOKENS_DIRNAME)
        os.environ.update(ARC_WORKSPACE=str(workspace), ARC_TOOL_LOG=str(workspace / ".tool-calls.log"),
                          GARMIN_TOKENS_DIR=tokens, GARMINTOKENS=tokens)
        lookback = case.get("config", {}).get("sync", {}).get("lookback_days", 2)
        trace = []
        started = time.monotonic()
        try:
            out = arc_sync_run.run(workspace, {
                "backend": "crush", "model": args.model, "api_key_env": "OPENROUTER_API_KEY",
                "turn_timeout_s": args.timeout, "max_turns": args.max_turns, "turn_budget_eur": args.budget,
            }, skill_prompt(lookback), trace=lambda kind, data: trace.append((kind, data)))
        finally:
            runner.stop_http_stubs(workspace)
        log = workspace / ".tool-calls.log"
        failures = runner.check(case, {
            "returncode": 0 if out["ok"] else 1, "output": out["result"], "stderr": out["error"],
            "tool_calls": log.read_text(encoding="utf-8") if log.exists() else "", "workspace": workspace})
        if not out["ok"]:
            failures.insert(0, f"tour non abouti : {out['reason']} {out['error']}")
        if args.trace:
            with open(args.trace, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"case": case["id"], "out": out, "events": trace}, ensure_ascii=False,
                                    default=str) + "\n")
        return {"case": case["id"], "ok": not failures, "failures": failures, "s": round(time.monotonic() - started),
                "eur": out["cost_eur"], "peak_mb": peak_mb(), "tools": out["tools"],
                "refused": [f"{r['tool']} {r['input']}" for r in out["refused"]]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("cases", nargs="*")
    parser.add_argument("--model", required=True)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--max-turns", type=int, default=80)
    parser.add_argument("--budget", type=float, default=0.15, help="plafond par passage, en euros")
    parser.add_argument("--trace", help="fichier JSONL des évènements de chaque passage")
    args = parser.parse_args()
    cases = [c for c in runner.load_cases() if c["prompt"].startswith("/garmin-daily-sync")]
    unknown = set(args.cases) - {c["id"] for c in cases}
    if unknown:
        parser.error("scénario inconnu : " + ", ".join(sorted(unknown)))
    ok = True
    for case in cases:
        if args.cases and case["id"] not in args.cases:
            continue
        for _ in range(args.repeat):
            result = one(case, args)
            ok = ok and result["ok"]
            print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
