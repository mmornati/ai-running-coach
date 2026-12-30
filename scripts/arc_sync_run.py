#!/usr/bin/env python3
"""Un tour de coach sans personne devant l'écran, par la même couche que le chat.

La synchronisation automatique passe ici par le backend choisi (`crush`, `opencode`), avec la même
politique de permissions (`config/chat-policy.toml`), réduite à ce que permet `arc_sync_tools.py` : ni web,
ni écriture distante, ni téléchargement, et les seules commandes de la synchronisation. Tout ce qui
demanderait l'accord de l'athlète est refusé.

    arc_sync_run.py --workspace W --backend crush --model M [--base-url URL] [--api-key-env NOM] [--prompt P]

La consigne vient de --prompt, sinon de l'entrée standard.

Sortie : une ligne JSON {"ok", "result", "reason", "error", "cost_eur", "cost_usd", "tools", "refused"}, où `result`
est le texte écrit après le dernier appel d'outil. Code 0 si le tour est allé au bout, 1 sinon.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
import uuid
from pathlib import Path
from typing import Callable, Tuple

import coach_setup
from arc_chat_backend import BackendError, TurnContext, load_backend
from arc_chat_policy import Policy
from arc_health_source import data_source, effective_health_source
from arc_index import load_config
from arc_sync_tools import (GARMIN_WRITE_PREFIXES, SYNC_PYTHON_COMMANDS, SYNC_WRITE_PATHS,
                            health_denied_tools, write_tools)

ENGINE = Path(__file__).resolve().parent.parent
MAX_STEPS = 80                    # garde-fou contre une boucle : étapes du modèle par synchronisation


def sync_command(script: str, args: list) -> bool:
    """Commande de `SYNC_PYTHON_COMMANDS` ? "" = sans argument, None = tous les arguments."""
    for name, prefixes in SYNC_PYTHON_COMMANDS:
        if name == script:
            return prefixes is None or (args[0] if args else "") in prefixes
    return False


def sync_policy(workspace: Path) -> Tuple[Policy, Callable[[str, dict], str]]:
    """(politique, décision) : celle du chat, plus les refus propres à une exécution sans surveillance."""
    policy = Policy.load(ENGINE, workspace)
    policy.command_filter = sync_command
    policy.write_dirs = [p[:-3] for p in SYNC_WRITE_PATHS if p.endswith("/**")]
    policy.arc_files = tuple(p for p in SYNC_WRITE_PATHS if not p.endswith("/**"))
    index_rules = policy.shell_scripts["scripts/arc_index.py"]
    index_rules["read_options"] = [*index_rules.get("read_options", ()), "--garmin-gear-json"]
    settings = load_config(workspace)
    source = data_source(settings)
    other_health = effective_health_source(settings, warn=False)[0] == "openwearables"
    denied = {t for name in ("garmin", "intervals", "strava", "coros") for t in write_tools(name)}
    denied.update(health_denied_tools(source, other_health))

    def decide(tool: str, tool_input: dict) -> str:
        if tool.startswith("web."):
            return "deny"
        name = tool.partition(".")[2] if tool.startswith("mcp:") else ""
        if name and (name in denied or name.startswith(GARMIN_WRITE_PREFIXES)):
            return "deny"
        return policy.decide(tool, tool_input)

    return policy, decide


def run(workspace: Path, config: dict, prompt: str, language: str = "fr", trace=None) -> dict:
    """Exécute le tour et rend le résultat ; le serveur du backend est toujours arrêté."""
    # Hérité par les scripts que lance le modèle : ils refusent alors ce qui agit hors des données.
    os.environ["ARC_LLM_SANDBOX"] = "1"
    config = {**config, "headless": True}
    out = {"ok": False, "result": "", "reason": "", "error": "", "cost_eur": None, "tools": 0, "refused": []}
    text: list = []
    lock = threading.Lock()
    policy, sync_decide = sync_policy(workspace)

    def emit(kind: str, payload: dict) -> None:
        with lock:
            if trace:
                trace(kind, payload)
            if kind == "text_delta":
                text.append(payload.get("text") or "")
            elif kind == "tool_start":
                out["tools"] += 1
                text.clear()
            elif kind == "usage":
                out["cost_eur"] = payload.get("cost_eur")
            elif kind == "error":
                out["error"] = str(payload.get("message") or "")
            elif kind == "done":
                out["reason"] = str(payload.get("reason") or "")

    def decide(tool: str, tool_input: dict) -> str:
        verdict = sync_decide(tool, tool_input)
        if verdict != "allow":
            with lock:
                out["refused"].append({"tool": tool, "verdict": verdict, "input": str(tool_input)[:200]})
        return "allow" if verdict == "allow" else "deny"      # personne pour approuver

    backend = load_backend(str(config.get("backend") or "crush"), workspace, config)
    ctx = TurnContext(session_id="sync-" + uuid.uuid4().hex[:8], workspace=workspace, config=config, emit=emit,
                      decide=decide, request_approval=lambda *_: "deny", language=language,
                      shell_hint=policy.shell_hint, shell_refused_arg=policy.shell_refused_arg)
    previous = signal.signal(signal.SIGTERM, lambda *_: ctx.cancelled.set())
    try:
        backend.run_turn(ctx, prompt)
    except BackendError as exc:
        out["error"] = str(exc)
    finally:
        signal.signal(signal.SIGTERM, previous)
        backend.shutdown()
    out["result"] = "".join(text).strip()
    out["ok"] = out["reason"] == "end_turn" and not out["error"] and bool(out["result"])
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--backend", default="crush", choices=("crush", "opencode"))
    parser.add_argument("--model", required=True)
    parser.add_argument("--base-url", default="")
    parser.add_argument("--api-key-env", default="")
    parser.add_argument("--timeout", type=int, default=900, help="durée maximale du tour, en secondes")
    parser.add_argument("--budget", type=float, help="arrête le tour au-delà de ce coût, en euros")
    parser.add_argument("--usd-eur-rate", type=float, default=0.92)
    parser.add_argument("--language", default="fr")
    parser.add_argument("--prompt", help="consigne (défaut : entrée standard)")
    args = parser.parse_args()
    config = {"backend": args.backend, "model": args.model, "base_url": args.base_url,
              "api_key_env": args.api_key_env, "turn_timeout_s": args.timeout,
              "max_turns": MAX_STEPS, "usd_eur_rate": args.usd_eur_rate}
    if args.budget is not None:
        config["turn_budget_eur"] = args.budget
    workspace = coach_setup.workspace_root(args.workspace)
    crush_bin = (load_config(workspace).get("chat") or {}).get("crush_bin")
    if crush_bin:
        config["crush_bin"] = crush_bin
    prompt = sys.stdin.read() if args.prompt is None else args.prompt
    result = run(workspace, config, prompt, args.language)
    # daily-sync.sh compte en dollars, comme pour les autres exécuteurs, puis convertit au même taux.
    result["cost_usd"] = None if result["cost_eur"] is None else round(result["cost_eur"] / args.usd_eur_rate, 6)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
