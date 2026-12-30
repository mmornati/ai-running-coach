#!/usr/bin/env python3
"""Backend `crush` du chat coach : pilote un `crush server` local (option légère, expérimentale).

Crush (https://github.com/charmbracelet/crush) est un harnais en Go : sur le même banc, environ
150 Mo au pic contre plus de 800 Mo pour OpenCode (docs/dashboard/chat.md). Sources v1.2.1 :

  - `crush server --host unix://<socket>` : API HTTP sans authentification, d'où une socket Unix dans
    un dossier privé (mode 700) plutôt qu'un port TCP ouvert à tous les processus de la machine.
  - `POST /v1/workspaces` {path, client_id} -> {id} ; le client doit ouvrir le flux d'évènements
    sous 30 s ; `POST …/agent/init` avant le premier message.
  - `POST …/sessions` {title} -> {id} ; `POST …/agent` {session_id, run_id, prompt} -> 202 ;
    `POST …/agent/sessions/{sid}/cancel`.
  - `GET …/events?client_id=` (SSE, `data: {"type", "payload": {"type", "payload"}}`) : `message`
    (état COMPLET du message à chaque fois : parts text | reasoning | tool_call | tool_result |
    finish), `session` (coût cumulé en USD, jetons de la dernière étape), `run_complete`
    {run_id, error, cancelled}.

Permissions. Sans hook, Crush lit n'importe quel fichier du projet (`.env` compris) sans rien
demander. TOUT passe donc par un hook `PreToolUse` (`arc_chat_crush_hook.py`, `on_error: deny`) relié à
ce module par une seconde socket : politique du coach, puis carte d'approbation. La réponse est tenue
DANS le hook : un refus y laisse le tour continuer, alors qu'un refus par l'API de Crush l'arrête.

Différences avec OpenCode : pas de sous-agents (ceux de Crush n'ont ni nos agents ni les outils MCP :
le modèle lit `agents/<nom>.md` et applique le rôle lui-même), pas d'abonnement ChatGPT / Copilot.
"""

from __future__ import annotations

import http.client
import json
import os
import queue
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

import arc_llm
from arc_chat_backend import (BackendError, ChatBackend, TurnContext, is_loopback_url,
                              resolve_workspace_path, system_addendum)
from arc_chat_opencode import (BUDGET_NOTICE, DEFAULT_API_KEY_ENV, DEFAULT_MODEL, TURN_TIMEOUT_S,
                               OpenCodeBackend, split_model)
from arc_chat_tools import (REFUSAL_DENY, display_input, fs_list_input, gate, map_leanproxy,
                            remember_result, short, summarize_tool, usd_to_eur)

CRUSH_TESTED_VERSION = "1.2.1"
HOOK = Path(__file__).resolve().parent / "arc_chat_crush_hook.py"
HEALTH_TIMEOUT_S = 40.0
MCP_READY_S = 30.0
EVENT_IDLE_TIMEOUT_S = 300.0     # sans évènement alors que Crush dit la session inactive
CANCEL_GRACE_S = 15.0
HOOK_MARGIN_S = 120              # délai du hook au-delà de l'attente d'approbation
SHELL_MAX_S = 600                # un script du coach reste au premier plan (pas de tâche de fond)
# Fenêtre déclarée : Crush résume la conversation avant de la dépasser (coût d'une session borné).
CONTEXT_WINDOW = 200_000
MAX_OUTPUT_TOKENS = 32_000

# Outils retirés du contexte : sans objet dans le chat, ou qui contourneraient la politique.
DISABLED_TOOLS = [
    "agent", "agent_dispatch", "agent_send", "agent_status", "agent_stop", "agentic_fetch", "crush_info",
    "job_output", "job_kill", "terminal", "lsp_diagnostics", "lsp_references", "lsp_restart", "lsp_symbols",
    "lsp_definition", "lsp_call_hierarchy", "lsp_rename", "lsp_replace_symbol", "question", "sourcegraph",
    "todos", "list_mcp_resources", "read_mcp_resource",
]
# Configuration de projet que Crush fusionnerait avec la nôtre (et exécuterait, pour les crushrc).
PROJECT_CONFIGS = (".crushrc", "crushrc", ".crush.json", "crush.json", ".crush/plugins")

CRUSH_ADDENDUM = """\
Tu es le coach de l'athlète, pas un assistant de programmation : AGENTS.md fait foi.
- Aucun sous-agent n'est disponible ici. Quand une consigne délègue à un agent (coach, medical,
  nutritionist, course-strategist, sports-director…), lis `agents/<nom>.md` en entier et applique ce
  rôle toi-même, avec les mêmes garde-fous et les mêmes outils.
- Une commande `/nom` désigne le skill `skills/<nom>/SKILL.md` : lis-le en entier et applique-le.
- Outils : `ls` et `glob` pour lister, `view` pour lire. `grep` ne marche que dans les dossiers de données
  (activities, medical, nutrition, planning, rapports, gear) ; dans skills/, scripts/, agents/ et config/, utilise
  `view`. `bash` ne sert qu'à lancer `python3 scripts/…` ou `python3 skills/<skill>/scripts/…` : ni ls, cat, date,
  rm, ni tube. Le dossier `.arc/` est interdit. Aucun fichier temporaire.
"""


# ---------------------------------------------------------------------------
# Traductions
# ---------------------------------------------------------------------------

# Paramètres acceptés par outil (sources v1.2.1), orthographe exacte. Crush (Go) lit les clés JSON sans tenir
# compte de la casse et garde la dernière : {"command": permise, "COMMAND": interdite} montrerait la première à
# la politique et exécuterait la seconde. Toute autre clé vaut donc refus.
TOOL_KEYS = {
    "view": {"file_path", "offset", "limit"},
    "write": {"file_path", "content"},
    "edit": {"file_path", "old_string", "new_string", "replace_all", "edits"},
    "ls": {"path", "ignore", "depth"},
    "glob": {"pattern", "path"},
    "grep": {"pattern", "path", "include", "literal_text"},
    "bash": {"command", "description", "working_dir", "run_in_background", "auto_background_after"},
    "fetch": {"url", "format", "timeout"},
}
PATH_KEYS = ("file_path", "path", "working_dir")


def _unambiguous(pairs: list) -> dict:
    """`object_pairs_hook` : refuse deux clés égales à la casse près (l'outil n'en lirait qu'une)."""
    if len({k.casefold() for k, _ in pairs}) != len(pairs):
        raise ValueError("clés JSON en double")
    return dict(pairs)


def _valid_input(name: str, inp: dict) -> bool:
    """Entrée que Crush lira exactement comme la politique."""
    if name not in TOOL_KEYS:
        return True                            # MCP : transmis tel quel ; autre outil : refusé ensuite
    if set(inp) - TOOL_KEYS[name]:
        return False
    if name in ("view", "write", "edit") and not inp.get("file_path"):
        return False
    # Crush développe `$VAR` et `~` dans certains chemins : jamais un chemin de l'espace de travail.
    return all(isinstance(inp[k], str) and not re.search(r"[$`\\]|^~", inp[k])
               for k in PATH_KEYS if inp.get(k) is not None)


def canonical_tool(name: str, tool_input: Optional[dict]) -> tuple:
    """Nom d'outil Crush -> (nom canonique, entrée canonique) ; entrée ambiguë -> `other:` (refusé)."""
    inp = dict(tool_input or {})
    if not _valid_input(name, inp):
        return f"other:{name}", inp
    if name == "view":
        return "fs.read", {"path": inp.get("file_path") or ""}
    if name in ("write", "edit"):
        return "fs.write", {**{k: v for k, v in inp.items() if k != "file_path"},
                            "path": inp.get("file_path") or ""}
    if name == "ls":
        return "fs.list", fs_list_input(inp.get("path"))
    if name == "glob":     # `pattern` de glob = filtre de fichiers
        return "fs.list", fs_list_input(inp.get("path"), None, inp.get("pattern"))
    if name == "grep":     # `pattern` = regex ; `include` = filtre de fichiers
        return "fs.list", fs_list_input(inp.get("path"), inp.get("pattern"), inp.get("include"))
    if name == "bash":
        out = {"command": inp.get("command", "")}
        if inp.get("working_dir"):
            out["workdir"] = str(inp["working_dir"])
        return "shell", out
    if name == "fetch":
        return "web.fetch", {"url": inp.get("url", "")}
    if name.startswith("mcp__"):
        server, sep, tool = name[len("mcp__"):].partition("__")
        if server and sep and tool:
            server = server.lower()
            if server.startswith("leanproxy"):
                mapped = map_leanproxy(tool, inp)
                if mapped:
                    return mapped
            return f"mcp:{server}.{tool}", inp
    return f"other:{name}", inp


def _literal(value: Any) -> str:
    """Valeur prise telle quelle : Crush développe `$VAR` et `$(commande)` dans sa configuration."""
    return re.sub(r"([$`\\])", r"\\\1", str(value))


def convert_mcp_servers(mcp_json: dict) -> dict:
    """Format `.mcp.json` -> section `mcp` de Crush."""
    out: dict = {}
    for name, spec in (mcp_json.get("mcpServers") or {}).items():
        if not isinstance(spec, dict):
            continue
        if spec.get("url"):
            out[name] = {"type": "sse" if spec.get("type") == "sse" else "http", "url": _literal(spec["url"])}
            if spec.get("headers"):
                out[name]["headers"] = {str(k): _literal(v) for k, v in spec["headers"].items()}
        elif spec.get("command"):
            out[name] = {"type": "stdio", "command": _literal(spec["command"]),
                         "args": [_literal(a) for a in spec.get("args") or []],
                         "env": {str(k): _literal(v) for k, v in (spec.get("env") or {}).items()}}
    return out


def build_config(model: str, base_url: str, api_key_env: str, mcp: dict, data_dir: str, hook_command: str,
                 hook_timeout_s: int, prompt: str, routing: Optional[dict] = None) -> dict:
    """Contenu de `crush.json`. La clé reste une référence `$VAR`, développée par Crush en mémoire."""
    provider_id, model_id = split_model(model)
    provider: dict = {
        "system_prompt_prefix": prompt,
        "models": [{"id": model_id, "name": model_id, "context_window": CONTEXT_WINDOW,
                    "default_max_tokens": MAX_OUTPUT_TOKENS}],
        "discover_models": False,
    }
    if api_key_env:
        provider["api_key"] = f"${api_key_env}"
    elif base_url:
        provider["api_key"] = "local"
    if base_url:
        provider.update({"type": "completions", "base_url": base_url, "name": provider_id})
    selected: dict = {"provider": provider_id, "model": model_id}
    if routing:            # préférences OpenRouter (`zdr`, `data_collection`…) envoyées à CHAQUE requête
        if base_url:
            provider["extra_body"] = {"provider": routing}
        else:
            selected["provider_options"] = {"extra_body": {"provider": routing}}
    return {
        "providers": {provider_id: provider},
        "models": {"large": selected, "small": selected},
        "mcp": mcp,
        "hooks": {"PreToolUse": [{"name": "politique-coach", "command": hook_command,
                                  "timeout": hook_timeout_s, "on_error": "deny"}]},
        "options": {"data_directory": data_dir, "disable_metrics": True, "auto_lsp": False,
                    "disable_provider_auto_update": True, "disabled_tools": DISABLED_TOOLS,
                    "disabled_skills": ["crush-config", "crush-hooks", "jq"]},
    }


# ---------------------------------------------------------------------------
# HTTP sur socket Unix
# ---------------------------------------------------------------------------

class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: Optional[float]):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self._path)


class _HttpError(BackendError):
    def __init__(self, status: int, body: str):
        super().__init__(f"Crush a refusé la requête (HTTP {status}) : {short(body, 160)}")
        self.status = status


class _Turn:
    """État d'un tour, partagé entre la boucle d'évènements et les fils des hooks."""

    def __init__(self, ctx: TurnContext, sid: str, run_id: str, base_cost: float):
        self.ctx, self.sid, self.run_id = ctx, sid, run_id
        self.base_cost = base_cost            # coût de la session AVANT ce tour (Crush le cumule)
        self.events: queue.Queue = queue.Queue()
        self.lock = threading.Lock()
        self.tools: dict = {}                 # id d'appel -> {"tool", "cinput", "ended"}
        self.verdicts: dict = {}              # id d'appel -> "allow" | "deny" | "pending"
        self.messages: set = set()            # messages de ce tour
        self.text_seen: dict = {}             # (message, n° de bloc) -> caractères déjà émis
        self.last_finish = ""                 # raison de fin de la dernière étape
        self.steps: set = set()               # messages de l'assistant terminés
        self.counted: set = set()             # états de session déjà comptés (jetons)
        self.tokens = {"input": 0, "output": 0}
        self.cost_usd = 0.0
        self.awaiting = 0
        self.pending = False
        self.stop_reason = ""                 # "budget" | "max_turns" : arrêt demandé par nous
        self.cancel_at: Optional[float] = None
        self.error = ""
        self.usage_emitted = False


class CrushBackend(ChatBackend):
    name = "crush"

    def __init__(self, workspace: Path, config: dict):
        super().__init__(workspace, config)
        self._lock = threading.RLock()
        self._proc: Any = None
        self._run_dir = ""                    # dossier privé des deux sockets
        self._api = ""                        # socket de l'API de Crush
        self._broker: Optional[socket.socket] = None
        self._ws = ""
        self._client = ""
        self._stream: Optional[_UnixConnection] = None
        self._stream_ok = False
        self._turns: dict = {}                # id de session -> _Turn en cours
        self._garmin_stamp: Optional[tuple] = None
        self._language = "fr"

    # -- configuration ------------------------------------------------------

    @property
    def _state_dir(self) -> Path:
        # La sync a son propre dossier : Crush verrouille ses données, et le chat peut être ouvert.
        area = "sync" if self.config.get("headless") else "chat"
        return self.workspace / ".arc" / area / "crush"

    def _model(self) -> str:
        return str(self.config.get("model") or DEFAULT_MODEL)

    def _base_url(self) -> str:
        return str(self.config.get("base_url") or "").strip()

    def llm_key_env(self) -> str:
        return str(self.config.get("api_key_env") or DEFAULT_API_KEY_ENV)

    def _local(self) -> bool:
        return bool(self._base_url()) and is_loopback_url(self._base_url())

    def _need_key(self) -> bool:
        return not self._local()

    def _binary(self) -> Optional[str]:
        return str(self.config.get("crush_bin") or "") or shutil.which("crush")

    def billing(self) -> Optional[dict]:
        return OpenCodeBackend(self.workspace, self.config).billing()

    def _problem(self) -> str:
        """Ce qui empêche de démarrer (message français), "" si tout va bien."""
        if not self._binary():
            return ("binaire crush absent — installer Crush " + CRUSH_TESTED_VERSION
                    + " (https://github.com/charmbracelet/crush/releases, ou brew install charmbracelet/tap/crush)")
        if OpenCodeBackend(self.workspace, self.config)._subscription() is not None:
            return "le backend crush ne gère pas les abonnements ChatGPT / Copilot : garder backend = \"opencode\""
        if self._need_key() and not os.environ.get(self.llm_key_env(), "").strip():
            return f"clé API absente : variable {self.llm_key_env()} vide (voir ~/.config/ai-running-coach/llm.env)"
        if split_model(self._model())[0] != "openrouter" and not self._local():
            return ("le backend crush ne connaît le coût réel qu'avec OpenRouter : sans lui, les plafonds de dépense "
                    "ne protégeraient rien. Utiliser OpenRouter, un modèle local, ou backend = \"opencode\"")
        if self._base_url() and not self._local():
            return "le backend crush n'accepte [chat].base_url que pour un modèle local : garder backend = \"opencode\""
        # Crush remonte jusqu'à la racine du dépôt git : mêmes dossiers ici.
        chain = [self.workspace, *self.workspace.parents]
        root = next((i for i, p in enumerate(chain) if (p / ".git").exists()), 0)
        for path in (p / n for p in chain[:root + 1] for n in PROJECT_CONFIGS):
            if path.exists():
                return (f"{path} modifierait les permissions du chat (Crush le fusionne avec la configuration "
                        "du coach) : déplacer ou supprimer ce fichier")
        return ""

    def _routing(self) -> Optional[dict]:
        """Préférences de fournisseur (ZDR…) du modèle dans `opencode.json` du workspace : mêmes garanties
        de confidentialité quel que soit le backend. Lève si le fichier existe mais ne se lit pas."""
        path = self.workspace / "opencode.json"
        if not path.is_file():
            return None
        provider_id, model_id = split_model(self._model())
        try:
            node: Any = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise BackendError("opencode.json du workspace illisible : les réglages de confidentialité (ZDR) "
                               "ne peuvent pas être appliqués.") from exc
        for key in ("provider", provider_id, "models", model_id, "options", "provider"):
            node = node.get(key) if isinstance(node, dict) else None
        return node if isinstance(node, dict) and node else None

    def write_config(self) -> Path:
        """Écrit `.arc/chat/crush/config/crush.json` (mode 600 : il recopie l'`env` de `.mcp.json`)."""
        try:
            mcp = convert_mcp_servers(json.loads((self.workspace / ".mcp.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            mcp = {}
        wait = float(self.config.get("approval_wait_s", 600) or 600)
        hook = " ".join(shlex.quote(a) for a in (sys.executable, "-I", str(HOOK), self._run_dir + "/hook.sock"))
        cfg = build_config(self._model(), self._base_url(), self.llm_key_env() if self._need_key() else "", mcp,
                           str(self._state_dir / "data"), hook, int(wait) + HOOK_MARGIN_S,
                           CRUSH_ADDENDUM + system_addendum(self._language), self._routing())
        folder = self._state_dir / "config"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "crush.json"
        with os.fdopen(os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w",
                       encoding="utf-8") as fh:
            fh.write(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")
        os.chmod(path, 0o600)
        return path

    def check(self) -> tuple:
        problem = self._problem()
        if problem:
            return False, problem
        try:
            out = subprocess.run([self._binary(), "--version"], capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.SubprocessError) as exc:
            return False, f"crush inutilisable : {short(exc, 100)}"
        found = re.search(r"\d+\.\d+\.\d+\S*", out.stdout or "")
        if out.returncode != 0 or not found:
            return False, f"crush --version a échoué ({short(out.stderr or out.stdout, 80)})"
        note = "" if found.group(0) == CRUSH_TESTED_VERSION else f" (testé avec {CRUSH_TESTED_VERSION})"
        return True, f"crush {found.group(0)}{note}"

    # -- serveur --------------------------------------------------------------

    def _request(self, method: str, path: str, body: Any = None, timeout: float = 30) -> Any:
        conn = _UnixConnection(self._api, timeout)
        try:
            conn.request(method, path, None if body is None else json.dumps(body).encode(),
                         {"Content-Type": "application/json"})
            resp = conn.getresponse()
            raw = resp.read()
        except (http.client.HTTPException, OSError) as exc:
            raise BackendError("Le serveur Crush est injoignable.") from exc
        finally:
            conn.close()
        if resp.status >= 400:
            raise _HttpError(resp.status, raw.decode("utf-8", "replace"))
        try:
            return json.loads(raw) if raw else None
        except ValueError:
            return None

    def _path(self, tail: str) -> str:
        return f"/v1/workspaces/{self._ws}{tail}"

    def _garmin_tokens(self) -> Optional[tuple]:
        return OpenCodeBackend(self.workspace, self.config)._garmin_tokens_stamp()

    def _reusable(self, language: str) -> bool:
        """Serveur vivant et à jour. Langue ou jetons Garmin changés (voir `_garmin_tokens_rotated` du
        backend opencode) : à relancer, mais jamais pendant le tour d'une autre conversation."""
        if self._proc is None or self._proc.poll() is not None or not self._stream_ok:
            return False
        if self._turns:
            return True
        stamp = self._garmin_tokens()
        return language == self._language and (stamp is None or stamp == self._garmin_stamp)

    def _ensure_server(self, language: str) -> None:
        with self._lock:
            if self._reusable(language):
                return
            self._stop_locked()
            problem = self._problem()
            if problem:
                raise BackendError(problem[0].upper() + problem[1:] + ".")
            self._language = language
            # /tmp et non $TMPDIR : le chemin d'une socket Unix est limité à une centaine de caractères.
            self._run_dir = tempfile.mkdtemp(prefix="arc-crush-", dir="/tmp")      # mode 700
            self._api = self._run_dir + "/api.sock"
            try:
                self._start_locked()
            except BaseException:
                self._stop_locked()
                raise

    def _start_locked(self) -> None:
        self._reap_stale()
        config = self.write_config()
        self._open_broker()
        env = self.child_env()
        for var, sub in (("XDG_CONFIG_HOME", "xdg/config"), ("XDG_DATA_HOME", "xdg/data"),
                         ("XDG_STATE_HOME", "xdg/state"), ("XDG_CACHE_HOME", "xdg/cache"),
                         ("CRUSH_SKILLS_DIR", "xdg/skills")):   # aucun skill personnel de l'hôte
            (self._state_dir / sub).mkdir(parents=True, exist_ok=True)
            env[var] = str(self._state_dir / sub)
        env.update({"CRUSH_GLOBAL_CONFIG": str(config.parent), "CRUSH_DISABLE_METRICS": "1",
                    "CRUSH_DISABLE_PROVIDER_AUTO_UPDATE": "1"})
        if self._need_key():
            env[self.llm_key_env()] = os.environ[self.llm_key_env()]
        self._garmin_stamp = self._garmin_tokens()
        with open(self._state_dir / "server.log", "ab") as log:
            try:
                self._proc = subprocess.Popen(
                    [self._binary(), "server", "--host", "unix://" + self._api], cwd=str(self.workspace),
                    env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
            except OSError as exc:
                raise BackendError(f"Impossible de démarrer Crush : {short(exc, 120)}") from exc
        (self._state_dir / "server.pid").write_text(str(self._proc.pid), encoding="utf-8")
        deadline = time.monotonic() + HEALTH_TIMEOUT_S
        while True:
            if self._proc.poll() is not None:
                raise BackendError("Le serveur Crush s'est arrêté au démarrage (voir "
                                   f"{self._state_dir.relative_to(self.workspace)}/server.log).")
            try:
                self._request("GET", "/v1/health", timeout=3)
                break
            except BackendError:
                if time.monotonic() > deadline:
                    raise BackendError("Le serveur Crush ne répond pas (délai de démarrage dépassé).") from None
                time.sleep(0.1)
        self._client = str(uuid.uuid4())
        opened = self._request("POST", "/v1/workspaces", {"path": str(self.workspace),
                                                          "client_id": self._client}, timeout=HEALTH_TIMEOUT_S)
        self._ws = str((opened or {}).get("id") or "")
        if not self._ws:
            raise BackendError("Crush n'a pas ouvert le workspace.")
        self._open_events()
        self._request("POST", self._path("/agent/init"), {}, timeout=HEALTH_TIMEOUT_S)
        while not (self._request("GET", self._path("/agent")) or {}).get("is_ready"):
            if time.monotonic() > deadline:
                raise BackendError("L'agent de Crush n'est pas prêt (délai de démarrage dépassé).")
            time.sleep(0.1)
        # Les serveurs MCP démarrent en parallèle : sans cette attente, le premier message part sans les outils
        # Garmin. Borné : un serveur en panne ne bloque pas le chat, Crush signale l'outil absent au modèle.
        deadline = time.monotonic() + MCP_READY_S
        while time.monotonic() < deadline and self._proc.poll() is None:
            states = self._request("GET", self._path("/mcp/states")) or {}
            if not any(isinstance(s, dict) and s.get("state") == "starting" for s in states.values()):
                break
            time.sleep(0.1)

    def _reap_stale(self) -> None:
        """Serveur laissé par un service tué sans nettoyage : arrêté si le PID est bien le sien."""
        pid_file = self._state_dir / "server.pid"
        try:
            pid = int(pid_file.read_text(encoding="utf-8").strip())
            out = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True,
                                 text=True, timeout=5).stdout
            if " server --host unix:///tmp/arc-crush-" in out:
                os.kill(pid, signal.SIGTERM)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        try:                   # dossier de ses sockets, inscrit dans la configuration qu'il utilisait
            command = json.loads((self._state_dir / "config" / "crush.json").read_text(
                encoding="utf-8"))["hooks"]["PreToolUse"][0]["command"]
            folder = os.path.dirname(shlex.split(command)[-1])
            if re.fullmatch(r"/tmp/arc-crush-\w+", folder) and folder != self._run_dir:
                shutil.rmtree(folder, ignore_errors=True)
        except (OSError, ValueError, LookupError, TypeError):
            pass
        pid_file.unlink(missing_ok=True)

    def _stop_locked(self) -> None:
        proc, self._proc = self._proc, None
        stream, self._stream, self._stream_ok = self._stream, None, False
        broker, self._broker = self._broker, None
        if stream is not None and stream.sock is not None:
            try:
                stream.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        if broker is not None:
            broker.close()
        if self._run_dir:
            shutil.rmtree(self._run_dir, ignore_errors=True)
            (self._state_dir / "server.pid").unlink(missing_ok=True)
        self._run_dir = self._api = self._ws = ""

    def shutdown(self) -> None:
        with self._lock:
            self._stop_locked()

    # -- évènements -----------------------------------------------------------

    def _open_events(self) -> None:
        """Un seul flux par serveur, distribué aux tours en cours selon leur session."""
        conn = _UnixConnection(self._api, None)
        try:
            conn.request("GET", self._path(f"/events?client_id={self._client}"))
            resp = conn.getresponse()
        except (http.client.HTTPException, OSError) as exc:
            conn.close()
            raise BackendError("Le flux d'évènements de Crush est injoignable.") from exc
        if resp.status != 200:
            conn.close()
            raise BackendError(f"Le flux d'évènements de Crush a refusé la connexion ({resp.status}).")
        self._stream, self._stream_ok = conn, True

        def reader() -> None:
            try:
                for raw in resp:
                    if not raw.startswith(b"data:"):
                        continue
                    try:
                        event = json.loads(raw[5:])
                        payload = event["payload"]["payload"]
                        sid = payload.get("session_id") or payload.get("id")
                    except (ValueError, KeyError, TypeError, AttributeError):
                        continue
                    turn = self._turns.get(sid)
                    if turn is not None:
                        turn.events.put((event.get("type"), payload))
            except (OSError, ValueError, http.client.HTTPException, AttributeError):
                pass
            finally:
                if self._stream is conn:
                    self._stream_ok = False
                    for turn in list(self._turns.values()):
                        turn.events.put(None)
                conn.close()

        threading.Thread(target=reader, name="crush-events", daemon=True).start()

    # -- tour -----------------------------------------------------------------

    def _session(self, ctx: TurnContext) -> dict:
        sid = ctx.backend_state.get("crush_session_id")
        if sid:
            try:
                return self._request("GET", self._path(f"/sessions/{sid}"))
            except _HttpError as exc:
                if exc.status != 404:
                    raise
        created = self._request("POST", self._path("/sessions"), {"title": f"chat {ctx.session_id}"})
        if not (created or {}).get("id"):
            raise BackendError("Crush n'a pas créé de session.")
        ctx.backend_state["crush_session_id"] = created["id"]
        return created

    def _cancel(self, turn: _Turn) -> None:
        if turn.cancel_at is None:
            turn.cancel_at = time.monotonic()
            try:
                self._request("POST", self._path(f"/agent/sessions/{turn.sid}/cancel"), {}, timeout=10)
            except BackendError:
                pass

    def _busy(self, sid: str) -> bool:
        try:
            return bool((self._request("GET", self._path(f"/sessions/{sid}"), timeout=10) or {}).get("is_busy"))
        except BackendError:
            return False

    def run_turn(self, ctx: TurnContext, user_message: str) -> None:
        with self._lock:       # inscrit avant de rendre le verrou : aucun redémarrage sous ce tour
            self._ensure_server(ctx.language)
            session = self._session(ctx)
            sid = session["id"]
            turn = _Turn(ctx, sid, str(uuid.uuid4()), float(session.get("cost") or 0.0))
            self._turns[sid] = turn
        try:
            if session.get("is_busy"):      # tour précédent coupé sans arrêt : sinon le message attendrait derrière
                self._request("POST", self._path(f"/agent/sessions/{sid}/cancel"), {}, timeout=10)
                deadline = time.monotonic() + CANCEL_GRACE_S
                while self._busy(sid) and time.monotonic() < deadline:
                    time.sleep(0.2)
            self._request("POST", self._path("/agent"), {"session_id": sid, "run_id": turn.run_id,
                                                         "prompt": user_message})
            try:
                self._consume(turn)
            except BackendError:
                self._cancel(turn)
                self._emit_usage(turn, only_if_known=True)
                raise
        finally:
            self._turns.pop(sid, None)
        self._emit_usage(turn)
        if turn.error and not (turn.stop_reason or ctx.cancelled.is_set()):
            raise BackendError(OpenCodeBackend._translate_error(
                {"message": turn.error}, model=self._model()))
        if turn.stop_reason == "budget":
            ctx.emit("text_delta", {"text": BUDGET_NOTICE})
        ctx.emit("done", {"reason": turn.stop_reason or (
            "interrupted" if ctx.cancelled.is_set() else "pending_approval" if turn.pending else "end_turn")})

    def _cost_eur(self, turn: _Turn) -> float:
        return usd_to_eur(turn.cost_usd, turn.ctx.config.get("usd_eur_rate"))

    def _consume(self, turn: _Turn) -> None:
        ctx = turn.ctx
        started = last_event = last_tick = time.monotonic()
        paused = 0.0
        max_steps = int(ctx.config.get("max_turns") or 0)
        limit = float(ctx.config.get("turn_timeout_s") or TURN_TIMEOUT_S)
        cap = ctx.config.get("turn_budget_eur")
        while True:
            now = time.monotonic()
            if turn.awaiting:      # carte d'approbation affichée : ni durée ni inactivité ne courent
                paused += now - last_tick
                last_event = now
            last_tick = now
            if ctx.cancelled.is_set():
                self._cancel(turn)
            if turn.cancel_at is not None and now - turn.cancel_at > CANCEL_GRACE_S:
                return
            if now - started - paused > limit:
                raise BackendError("Le tour a dépassé la durée maximale autorisée : il a été interrompu.")
            if now - last_event > EVENT_IDLE_TIMEOUT_S:
                if not self._busy(turn.sid):
                    raise BackendError("Le serveur Crush ne répond plus (aucun évènement).")
                last_event = now
            try:
                event = turn.events.get(timeout=0.2)
            except queue.Empty:
                continue
            if event is None:
                raise BackendError("Le serveur Crush s'est arrêté pendant le tour.")
            last_event = time.monotonic()
            etype, payload = event
            if etype == "message":
                self._on_message(turn, payload)
            elif etype == "session":
                self._on_session(turn, payload)
            elif etype == "permission_request":
                # Le hook répond toujours avant : une demande qui arrive quand même est refusée.
                self._request("POST", self._path("/permissions/grant"), {"permission": payload, "action": "deny"})
            elif etype == "run_complete" and payload.get("run_id") == turn.run_id:
                if payload.get("error") and not payload.get("cancelled"):
                    turn.error = turn.error or str(payload["error"])
                self._settle(turn, payload.get("message_id"))
                # Fin sur un appel d'outil : Crush a coupé une boucle (même appel répété), sans réponse finale.
                if (turn.last_finish == "tool_use" and not payload.get("cancelled")
                        and not (turn.stop_reason or turn.pending or ctx.cancelled.is_set())):
                    turn.stop_reason = "max_turns"
                return
            if turn.cancel_at is None:
                if cap is not None and self._cost_eur(turn) > float(cap):
                    turn.stop_reason = "budget"
                elif max_steps and len(turn.steps) >= max_steps:
                    turn.stop_reason = "max_turns"
                if turn.stop_reason:
                    self._cancel(turn)

    def _settle(self, turn: _Turn, last_id: Any) -> None:
        """État final lu auprès de Crush : `run_complete` peut arriver AVANT la dernière mise à jour du message
        (vu sur une machine lente : fin de la réponse perdue). Seuls les messages de CE tour sont repris."""
        ids = turn.messages | {last_id}
        for message in self._request("GET", self._path(f"/sessions/{turn.sid}/messages")) or []:
            if message.get("role") == "tool" or message.get("id") in ids:
                self._on_message(turn, message)
        self._on_session(turn, self._request("GET", self._path(f"/sessions/{turn.sid}")) or {})

    def _on_session(self, turn: _Turn, session: dict) -> None:
        turn.cost_usd = max(turn.cost_usd, float(session.get("cost") or 0.0) - turn.base_cost)
        # `prompt_tokens` / `completion_tokens` décrivent la DERNIÈRE étape : une fois par étape terminée.
        key = (session.get("prompt_tokens"), session.get("completion_tokens"), session.get("cost"))
        if turn.steps and any(key) and key not in turn.counted:
            turn.counted.add(key)
            turn.tokens["input"] += int(key[0] or 0)
            turn.tokens["output"] += int(key[1] or 0)
            if turn.cost_usd <= 0 and not (self._local() or arc_llm.is_openrouter_free_model(self._model())):
                raise BackendError("Le fournisseur n'a pas communiqué le coût de cet échange : le budget ne peut pas "
                                   "être respecté, le tour est arrêté.")

    def _on_message(self, turn: _Turn, message: dict) -> None:
        role, mid = message.get("role"), message.get("id") or ""
        turn.messages.add(mid)
        for index, part in enumerate(message.get("parts") or []):
            kind, data = part.get("type"), part.get("data") or {}
            if role == "tool" and kind == "tool_result":
                self._on_result(turn, data)
            elif role != "assistant" or message.get("is_summary_message"):
                continue
            elif kind == "text" and not data.get("hidden"):
                text, seen = data.get("text") or "", turn.text_seen.get((mid, index), 0)
                if len(text) > seen:
                    turn.text_seen[(mid, index)] = len(text)
                    turn.ctx.emit("text_delta", {"text": text[seen:], "part": f"{mid}:{index}"})
            elif kind == "tool_call" and data.get("finished"):
                try:
                    tool_input = json.loads(data.get("input") or "{}")
                except ValueError:
                    tool_input = {}
                self._start_tool(turn, data.get("id") or "", data.get("name") or "",
                                 tool_input if isinstance(tool_input, dict) else {})
            elif kind == "finish":
                turn.steps.add(mid)
                turn.last_finish = str(data.get("reason") or "")
                if data.get("reason") == "error":
                    turn.error = " ".join(filter(None, (data.get("message"), data.get("details")))) or "inconnue"

    def _start_tool(self, turn: _Turn, call_id: str, name: str, tool_input: dict) -> tuple:
        """Émet `tool_start` une fois par appel (depuis le flux OU le hook, selon le premier arrivé)."""
        tool, cinput = canonical_tool(name, tool_input)
        with turn.lock:
            if call_id in turn.tools:
                return tool, cinput
            turn.tools[call_id] = {"tool": tool, "cinput": cinput, "ended": False}
        turn.ctx.emit("tool_start", {"id": call_id, "name": tool, "summary": summarize_tool(
            tool, display_input(self.workspace, tool, cinput))})
        return tool, cinput

    def _on_result(self, turn: _Turn, data: dict) -> None:
        call_id = data.get("tool_call_id") or ""
        with turn.lock:
            rec = turn.tools.get(call_id)
            if rec is None or rec["ended"]:
                return
            rec["ended"] = True
        ok, verdict = not data.get("is_error"), turn.verdicts.get(call_id)
        summary = ("Terminé" if ok else "Refusé" if verdict == "deny"
                   else "En attente de confirmation" if verdict == "pending"
                   else "Échec : " + short(data.get("content"), 60))
        turn.ctx.emit("tool_end", {"id": call_id, "ok": ok, "summary": summary})
        if ok:
            remember_result(turn.ctx.backend_state, rec["tool"], data.get("content"))
            if rec["tool"] == "fs.write":
                rel = resolve_workspace_path(self.workspace, rec["cinput"].get("path"))
                if rel:
                    turn.ctx.emit("file_written", {"path": rel})

    def _emit_usage(self, turn: _Turn, only_if_known: bool = False) -> None:
        if turn.usage_emitted or (only_if_known and not (turn.cost_usd or any(turn.tokens.values()))):
            return
        turn.usage_emitted = True
        turn.ctx.emit("usage", {"input_tokens": turn.tokens["input"], "output_tokens": turn.tokens["output"],
                                "cache_read_tokens": 0, "cost_eur": self._cost_eur(turn)})

    # -- permissions ------------------------------------------------------------

    def _open_broker(self) -> None:
        """Socket interrogée par `arc_chat_crush_hook.py`, un fil par appel d'outil."""
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(self._run_dir + "/hook.sock")
        server.listen(32)
        self._broker = server

        def accept() -> None:
            while True:
                try:
                    conn, _ = server.accept()
                except OSError:
                    return             # socket fermée : serveur arrêté
                threading.Thread(target=self._serve_hook, args=(conn,), name="crush-hook", daemon=True).start()

        threading.Thread(target=accept, name="crush-broker", daemon=True).start()

    def _serve_hook(self, conn: socket.socket) -> None:
        with conn:
            try:
                chunks = []
                while True:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                data = b"".join(chunks)
                try:
                    json.loads(data, object_pairs_hook=_unambiguous)
                    clear = True
                except ValueError:
                    clear = False
                answer = self._decide(json.loads(data), clear)
            except Exception:  # noqa: BLE001 — toute panne vaut refus
                answer = {"decision": "deny", "reason": REFUSAL_DENY}
            try:
                conn.sendall(json.dumps(answer).encode())
            except OSError:
                pass                   # hook tué (tour annulé) : l'outil n'a pas tourné

    def _decide(self, call: dict, clear: bool = True) -> dict:
        """`clear` faux : clés en double dans l'appel, refusé sans consulter la politique."""
        turn = self._turns.get(call.get("session_id"))
        if turn is None or turn.cancel_at is not None or turn.ctx.cancelled.is_set():
            return {"decision": "deny", "reason": REFUSAL_DENY}
        name, tool_input, call_id = call["tool_name"], call.get("tool_input") or {}, call.get("tool_use_id") or ""
        with turn.lock:
            turn.awaiting += 1
        try:
            tool, cinput = self._start_tool(turn, call_id, name, tool_input)
            decision, reason = gate(turn.ctx, tool, cinput) if clear else ("deny", REFUSAL_DENY)
        finally:
            with turn.lock:
                turn.awaiting -= 1
        if decision == "allow" and turn.cancel_at is not None:      # tour arrêté pendant l'attente
            decision, reason = "deny", REFUSAL_DENY
        turn.verdicts[call_id] = decision
        if decision == "pending":
            turn.pending = True
        if decision != "allow":
            return {"decision": "deny", "reason": reason or REFUSAL_DENY}
        answer: dict = {"decision": "allow"}
        if tool == "shell":            # jamais en tâche de fond : le résultat serait perdu
            answer["updated_input"] = {"run_in_background": False, "auto_background_after": SHELL_MAX_S}
        return answer
