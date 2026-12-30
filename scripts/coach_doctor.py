#!/usr/bin/env python3
"""coach_doctor.py — diagnostic d'installation en une commande (issue #31).

Vérifie l'installation SANS RIEN ÉCRIRE ni appeler le réseau *par défaut* :
âge/échéance des tokens Garmin, présence du binaire MCP `garmin` (voir
`--probe-mcp` pour un vrai handshake, opt-in), validité TOML de
`config/workspace*.toml`, complétude du profil athlète (FC max / FC de repos),
fraîcheur de l'index dérivé `.arc/coach.db`, nombre de fichiers hors contrat,
planification du daily-sync (cron/launchd), configuration ntfy, lecteur FIT
(`fitparse` dans l'environnement MCP de `[data].source`), pin du serveur
intervals.icu (`intervals_mcp_pin`, #165), et — chat avec
le coach / sync sur une API — cohérence runner/backend/modèle/clé (`llm_config`),
service du chat (`chat_service`), présence d'OpenCode (`opencode_cli`), bot Telegram
(`telegram` : liste blanche, jeton hors dépôt en mode 600, service vivant — jamais le jeton affiché),
conversation Telegram par abonnement (`telegram_chat`, expérimental : prérequis, plugin Channels, politique
`allowlist`, bot distinct de `telegram`, session active — jamais un jeton affiché),
connexion Strava (`strava_connection`, #164), pesées Garmin (`weight_sync`, #222) et santé Open Wearables
(`openwearables`, #220 : configuration et clé d'API en mode 600 — valeur jamais affichée ; joignabilité
testée AUTOMATIQUEMENT quand `[health].source = "openwearables"` et que la configuration est complète —
l'instance est celle de l'athlète ; `--no-probe-ow` pour rester hors ligne).

Usage :
    scripts/coach_doctor.py                 # tableau ✅/⚠️/❌ en français
    scripts/coach_doctor.py --json          # sortie machine (schéma ci-dessous)
    scripts/coach_doctor.py --workspace DIR
    scripts/coach_doctor.py --now 2026-09-24T12:00:00+00:00   # horloge injectable
    scripts/coach_doctor.py --tokens-dir DIR                  # override des tokens Garmin
    scripts/coach_doctor.py --check garmin_token              # une seule vérification (#32)
    scripts/coach_doctor.py --probe-mcp     # handshake MCP réel — CONTACTE Garmin Connect
    scripts/coach_doctor.py --probe-llm     # connexion IA : appel réseau minimal vers le fournisseur (#268)
    scripts/coach_doctor.py --no-probe-ow   # Open Wearables : configuration seule, aucun appel réseau
    scripts/coach_doctor.py --family PATH   # registre du mode famille (ou ARC_FAMILY — voir ci-dessous)

MODE FAMILLE (#127, docs/family.md) — quand un registre `family.toml` est donné EXPLICITEMENT (`--family` ou
`ARC_FAMILY`), quatre vérifications SUPPLÉMENTAIRES sont ajoutées à la fin (jamais sans registre explicite, jamais
avec `--check`, jamais quand `ARC_LOCK_WORKSPACE=1` : un doctor lancé depuis le chat d'un membre ne doit pas
décrire les autres membres) :
`family_registry` (registre valide, `error` sinon), `family_tokens` (deux membres `garmin` qui partagent le
même dossier de jetons → `warning`), `family_ntfy` (même topic ntfy → `warning`) et `family_sync` (membre sans
synchronisation planifiée détectée → `info`). Schéma JSON inchangé : seules des entrées `checks` s'ajoutent.

Aucun champ de ce script n'affiche jamais le CONTENU d'un token — seuls des
métadonnées (chemins, dates d'échéance, nombre de jours restants) apparaissent
en sortie, table ou JSON.

Code de sortie : **1** si au moins une vérification est ❌ (`status: "error"`),
sinon **0** — un avertissement (`warning`) ou une information (`info`) ne fait
jamais échouer la commande : ce sont des dégradations connues (RPE de repli,
notifications désactivées, daily-sync non installé...), pas des pannes.

SCHÉMA JSON (`--json`) — réutilisé tel quel par la story #32 (alerte ntfy
avant expiration des tokens, qui appelle ce script avec `--json`, éventuellement
`--check garmin_token` pour ne payer que ce coût-là) :

    {
      "generated_at": "<ISO8601>",
      "workspace": "<chemin absolu>",
      "ok": <bool>,                    # aucune vérification en "error"
      "checks": [
        {
          "id": "garmin_token" | "garmin_mcp" | "config_files"
                | "athlete_profile" | "index_freshness" | "out_of_contract"
                | "daily_sync_scheduled" | "ntfy_configured" | "gear_sync"
                | "gear_history" | "fit_reader" | "intervals_mcp_pin" | "llm_config"
                | "chat_service" | "opencode_cli" | "strava_connection" | "telegram"
                | "telegram_chat"
                | "weight_sync" | "openwearables" | "coros_connection",
          "status": "ok" | "warning" | "error" | "info",
          "message": "<texte français>",
          "fix": "<commande de correction>" | null
          # + champs spécifiques à certains checks, voir ci-dessous
        }, ...
      ]
    }

Champs spécifiques à `garmin_token` (consommés par #32) :
    "expires_at": "<ISO8601, microsecondes tronquées>" | null,
    "days_left": <int> | null,          # jours restants, ARRONDI VERS LE BAS
                                         # (négatif = expiré depuis ce nombre de jours)
    "source": "explicit" | "mtime_fallback" | "missing"

MÉTHODE DE DÉTECTION DE L'ÉCHÉANCE DES TOKENS — investigation faite sur
l'installation réelle (`~/.local/share/uv/tools/garmin-mcp`, lecture seule) :

  Le client `garminconnect` (0.3.2) vendored par `garmin-mcp` ne lit/écrit
  QU'UN SEUL fichier : `<tokens_dir>/garmin_tokens.json` (`Client.dump`/`load`,
  ~lignes 1057-1070 de `garminconnect/client.py`), contenant `di_token`,
  `di_refresh_token`, `di_client_id` — jamais `oauth2_token.json` (format
  `garth`, propre à d'autres installations de `garminconnect`, jamais produit
  ici). `install.sh` (voir ses commentaires autour des lignes 584 et 1073)
  traite lui aussi `garmin_tokens.json` comme le fichier réel.

  Concernant une échéance EXPLICITE dans ce fichier :
    - `di_token` EST un JWT (vérifié : 3 segments décodables), mais son claim
      `exp` correspond à une session courte (régénérée automatiquement à
      chaque connexion réussie, de l'ordre d'un jour) — un signal totalement
      inadapté à un avertissement « expire dans 14 jours » : il redeviendrait
      « bientôt expiré » plusieurs fois par semaine sans que l'athlète n'ait
      rien à faire.
    - `di_refresh_token` N'EST PAS un JWT (un seul segment, non décodable) :
      aucune échéance longue durée n'est donc disponible dans ce fichier.
  Repli documenté : mtime du fichier + une fenêtre de validité d'environ
  **6 mois** (`TOKEN_VALIDITY_FALLBACK_DAYS`), cohérente avec
  `docs/troubleshooting.md` (« Les tokens Garmin sont valides environ 6
  mois »). LIMITE CONNUE : `garminconnect` réécrit `garmin_tokens.json` à
  chaque rafraîchissement du DI token (`_refresh_di_token` → `dump`), ce qui
  repousse la mtime — et donc l'échéance estimée — sans que la session ait
  réellement été renouvelée pour 6 mois de plus. `source: "mtime_fallback"`
  signale explicitement cette limite ; ne pas la traiter comme une garantie.

  `oauth2_token.json` (format `garth`) n'est utilisé QUE s'il est le SEUL
  fichier de tokens présent (repli historique, pour ne pas ignorer une
  installation qui l'utiliserait réellement) : son champ explicite
  `refresh_token_expires_at` (epoch secondes) sert alors de signal — en
  notant que c'est l'échéance du *refresh token OAuth2*, pas d'une session
  active, ce qui reste le signal le plus proche disponible dans ce format.

  Si `garmin_tokens.json` ET `oauth2_token.json` sont tous deux présents (ex.
  reliquat d'une ancienne installation `garth`), `garmin_tokens.json` gagne
  toujours : c'est le seul que `garmin-mcp` lit réellement (voir ci-dessus).

RÉSOLUTION DU RÉPERTOIRE DE TOKENS (même ordre que `garmin_mcp/__init__.py`,
où `tokenstore = os.getenv("GARMINTOKENS") or "~/.garminconnect"`) :
  1. `--tokens-dir` (tests, override explicite) ;
  2. `GARMINTOKENS` défini dans l'entrée `env` du serveur MCP `garmin` de
     `.mcp.json` du workspace (c'est ce que `garmin-mcp` verra réellement) ;
  3. `GARMINTOKENS` dans l'environnement du process ;
  4. `GARMIN_TOKENS_DIR` (variable propre à ce script, tests/#32) ;
  5. `~/.garminconnect` (défaut de `garmin-mcp`).

VÉRIFICATION MCP — voir la docstring de `check_garmin_mcp_presence` et de
`probe_garmin_mcp` : par défaut, présence/exécutabilité UNIQUEMENT (aucun
process lancé, aucun réseau, aucune écriture). Un handshake MCP réel est
disponible derrière `--probe-mcp`, qui CONTACTE Garmin Connect.

Bibliothèque standard uniquement (voir CONTRIBUTING.md).
"""

from __future__ import annotations

import argparse
import html
import json
import os
import platform
import queue
import re
import shlex
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import arc_credentials  # noqa: E402
import arc_index  # noqa: E402
import arc_legacy as L  # noqa: E402
from coach_config import ConfigError, read_toml  # noqa: E402
from coach_setup import workspace_root  # noqa: E402

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

STATUS_ICON = {"ok": "✅", "warning": "⚠️", "error": "❌", "info": "ℹ️"}
STATUS_ORDER = {"error": 0, "warning": 1, "info": 2, "ok": 3}

# Cf. docstring du module : hypothèse documentée, pas une garantie Garmin.
TOKEN_VALIDITY_FALLBACK_DAYS = 182
TOKEN_WARNING_THRESHOLD_DAYS = 14

# Borne dure sur le handshake MCP réel (--probe-mcp uniquement, voir
# probe_garmin_mcp) : un `garmin-mcp stdio` qui ne répond pas dans ce délai
# est traité comme un avertissement, jamais comme un blocage de la commande.
# `ARC_MCP_PROBE_TIMEOUT_S` : levier de test uniquement, pour ne pas faire
# durer un cas « le serveur ne répond jamais » plus que nécessaire.
MCP_PROBE_TIMEOUT_S = float(os.environ.get("ARC_MCP_PROBE_TIMEOUT_S", "10"))

CRON_MARKER = "# ai-running-coach daily-sync"
LAUNCHD_PLIST_REL = "Library/LaunchAgents/com.ai-running-coach.daily-sync.plist"
# Plusieurs workspaces sous le même utilisateur (#127) : le label launchd historique OU un label suffixé
# `com.ai-running-coach.daily-sync.<nom>-<somme>`, le marqueur cron historique OU `… daily-sync [<id>]`.
# L'appartenance à CE workspace se lit à son ARC_WORKSPACE.
LAUNCHD_PLIST_GLOB = "com.ai-running-coach.daily-sync*.plist"
_ARC_WORKSPACE_RE = re.compile(r'ARC_WORKSPACE="([^"]*)"')
_PLIST_WORKSPACE_RE = re.compile(r"<key>ARC_WORKSPACE</key>\s*<string>([^<]*)</string>")


def _plist_workspace(text: str) -> str:
    """ARC_WORKSPACE d'un plist, désérialisé du XML (install.sh écrit `&amp;`, `&lt;`, `&gt;`)."""
    match = _PLIST_WORKSPACE_RE.search(text)
    return html.unescape(match.group(1)) if match else ""


def _same_workspace(declared: str, workspace: Optional[Path]) -> bool:
    """`declared` (ARC_WORKSPACE d'une ligne cron / d'un plist) désigne-t-il `workspace` ?

    Oui sans workspace à comparer ou sans valeur déclarée (très anciennes installations). Un dossier déclaré
    qui n'existe plus n'est PAS le sien (planification orpheline, voir `_is_orphan_declared`) : B ne serait
    pas planifié parce que la seule ligne vise un dossier supprimé. Un AUTRE dossier existant non plus :
    planifier A ne dit rien de B."""
    if workspace is None or not declared:
        return True
    try:
        theirs = Path(declared).expanduser()
        if not theirs.is_dir():
            return False
        return theirs.resolve() == Path(workspace).resolve()
    except OSError:
        return declared == str(workspace)


def _is_orphan_declared(declared: str) -> bool:
    """Le dossier déclaré par une planification a-t-il disparu ? (même repère que `workspace_claim` de
    install.sh : dossier absent, qu'il ait été supprimé, déplacé ou que son volume soit démonté)."""
    return bool(declared) and not Path(declared).expanduser().is_dir()


def _orphan_schedules(home: Path, crontab: str) -> list:
    """Planifications daily-sync (plists, lignes cron) dont l'ARC_WORKSPACE n'existe plus."""
    found = []
    agents = home / "Library" / "LaunchAgents"
    if agents.is_dir():
        for plist in sorted(agents.glob(LAUNCHD_PLIST_GLOB)):
            declared = _plist_workspace(plist.read_text(encoding="utf-8", errors="replace"))
            if declared and _is_orphan_declared(declared):
                found.append(declared)
    for line in crontab.splitlines():
        match = _ARC_WORKSPACE_RE.search(line) if CRON_MARKER in line else None
        if match and _is_orphan_declared(match.group(1)):
            found.append(match.group(1))
    return found


def _orphan_info(check_id: str, orphans: list) -> dict:
    return build_check(
        check_id, "info",
        f"Planification orpheline : daily-sync vise un dossier introuvable ({', '.join(sorted(set(orphans)))}) — "
        "aucune planification pour ce workspace.",
        fix="./install.sh --daily-sync",
    )


def _own_plists(home: Path, workspace: Optional[Path]) -> list:
    """Plists daily-sync (label historique ou suffixé) de CE workspace."""
    found = []
    for plist in sorted((home / "Library" / "LaunchAgents").glob(LAUNCHD_PLIST_GLOB)):
        if not plist.is_file():
            continue
        if _same_workspace(_plist_workspace(plist.read_text(encoding="utf-8", errors="replace")), workspace):
            found.append(plist)
    return found


def _own_cron_lines(crontab: str, workspace: Optional[Path]) -> list:
    """Lignes cron daily-sync (marqueur historique ou suffixé) de CE workspace — mêmes règles que `_own_plists`."""
    ours = []
    for line in crontab.splitlines():
        if CRON_MARKER not in line:
            continue
        match = _ARC_WORKSPACE_RE.search(line)
        if _same_workspace(match.group(1) if match else "", workspace):
            ours.append(line)
    return ours

# Pin du serveur garmin-mcp : DOIT rester identique à `GARMIN_MCP_REF` dans install.sh (et à l'ARG
# de deploy/chat/Dockerfile) — tests/lint/test_data_source_parity.py le vérifie.
GARMIN_MCP_PINNED_URL = "https://github.com/Taxuspt/garmin_mcp"
GARMIN_MCP_PINNED_COMMIT = "cfc5d799ab0f165e837f1188a1d093c65838aaf7"
GARMIN_MCP_INSTALL_FIX = f"uv tool install --python 3.12 git+{GARMIN_MCP_PINNED_URL}@{GARMIN_MCP_PINNED_COMMIT}"
GARMIN_MCP_UPDATE_FIX = f"uv tool install --python 3.12 --force git+{GARMIN_MCP_PINNED_URL}@{GARMIN_MCP_PINNED_COMMIT}"


def garmin_token_perms_fix(tokens_dir: Path, base64_open: bool = False) -> str:
    """Commande de resserrage pour LE dossier de jetons résolu (pas toujours ~/.garminconnect)."""
    home = Path.home()
    try:
        shown = "~/" + str(tokens_dir.relative_to(home)) if tokens_dir != home else str(tokens_dir)
    except ValueError:
        shown = str(tokens_dir)
    quoted = shown if shown.startswith("~/") and shlex.quote(shown[2:]) == shown[2:] else shlex.quote(shown)
    cmd = f"chmod 700 {quoted} && find {quoted} -type f -exec chmod 600 {{}} +"
    if base64_open:
        cmd += " && chmod 600 ~/.garminconnect_base64"
    return cmd

# Pin du serveur MCP intervals.icu (#165) : DOIT rester identique à `INTERVALS_MCP_REF`
# dans install.sh — tests/lint/test_data_source_parity.py le vérifie.
INTERVALS_MCP_PINNED_URL = "https://github.com/hhopke/intervals-icu-mcp"
INTERVALS_MCP_PINNED_COMMIT = "92a630bfc4ffe7906c9bf8d2280c1ea41a561d66"
# Ancien serveur (jusqu'à #165) : mêmes binaires, outils SANS préfixe `icu_`.
INTERVALS_MCP_LEGACY_URL = "https://github.com/eddmann/intervals-icu-mcp"
INTERVALS_MCP_UPDATE_FIX = "./install.sh --source intervals"

CHECK_IDS = (
    "garmin_token", "garmin_token_perms", "garmin_mcp", "garmin_mcp_pin", "config_files", "athlete_profile",
    "index_freshness", "out_of_contract", "daily_sync_scheduled", "ntfy_configured",
    "gear_sync", "gear_history", "fit_reader", "intervals_mcp_pin",
    "llm_config", "chat_service", "opencode_cli", "strava_connection", "telegram", "telegram_chat", "weight_sync",
    "openwearables", "coros_connection",
)

CHAT_SYSTEMD_UNIT_REL = ".config/systemd/user/ai-running-coach-chat.service"
CHAT_LAUNCHD_PLIST_REL = "Library/LaunchAgents/com.ai-running-coach.chat.plist"
# Borne dure du sondage de santé du service du chat (boucle locale).
CHAT_HEALTH_TIMEOUT_S = 2.0
OPENCODE_INSTALL_FIX = "curl -fsSL https://opencode.ai/v2/install | bash"


def build_check(check_id: str, status: str, message: str, fix: Optional[str], **extra: Any) -> dict:
    payload = {"id": check_id, "status": status, "message": message, "fix": fix}
    payload.update(extra)
    return payload


# ---------------------------------------------------------------------------
# garmin_token
# ---------------------------------------------------------------------------


def _read_json_object(path: Path) -> Optional[dict]:
    """Charge un fichier JSON en objet — jamais de contenu affiché/loggé ici."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _safe_epoch_to_datetime(raw: Any) -> Optional[datetime]:
    """epoch-secondes -> datetime UTC, en rejetant proprement les valeurs
    aberrantes : un bool (qui passerait `isinstance(x, int)` en Python), un
    epoch en millisecondes (hors plage -> année à 5 chiffres), ou toute autre
    valeur qui ferait planter `datetime.fromtimestamp`."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(raw, tz=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def _explicit_expiry(oauth2_path: Path) -> Optional[datetime]:
    """Champ `refresh_token_expires_at` d'un `oauth2_token.json` façon `garth`
    (voir docstring du module : utilisé seulement si `garmin_tokens.json`
    est absent). Jamais le contenu du token lui-même n'est lu ici."""
    data = _read_json_object(oauth2_path)
    if data is None:
        return None
    return _safe_epoch_to_datetime(data.get("refresh_token_expires_at"))


def _mtime_fallback(path: Path) -> Optional[datetime]:
    try:
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    except (OSError, ValueError, OverflowError):
        return None
    return mtime + timedelta(days=TOKEN_VALIDITY_FALLBACK_DAYS)


def check_garmin_token(now: datetime, tokens_dir: Path) -> dict:
    check_id = "garmin_token"
    # `garmin_tokens.json` gagne TOUJOURS quand il est présent : c'est le seul
    # fichier que le client `garminconnect` vendored par `garmin-mcp` lit ou
    # écrit réellement (voir docstring du module) — un `oauth2_token.json`
    # laissé par une ancienne installation ne doit jamais faire croire à des
    # tokens expirés/valides que `garmin-mcp` n'utilise même pas.
    legacy = tokens_dir / "garmin_tokens.json"
    oauth2 = tokens_dir / "oauth2_token.json"

    expires_at: Optional[datetime] = None
    source = "missing"

    if legacy.is_file():
        expires_at = _mtime_fallback(legacy)
        source = "mtime_fallback" if expires_at is not None else "missing"
    elif oauth2.is_file():
        expires_at = _explicit_expiry(oauth2)
        if expires_at is not None:
            source = "explicit"
        else:
            expires_at = _mtime_fallback(oauth2)
            source = "mtime_fallback" if expires_at is not None else "missing"

    if expires_at is None:
        return build_check(
            check_id, "error",
            f"Tokens Garmin absents ou illisibles ({tokens_dir}) — première authentification requise.",
            fix="uv run garmin-mcp-auth",
            expires_at=None, days_left=None, source="missing",
        )

    # `.days` sur un timedelta négatif arrondit déjà vers -∞ (Python floor) :
    # un token expiré depuis 30h30 rend -2, pas -1 — c'est le comportement
    # voulu par #32 (« au moins ce nombre de jours de retard »).
    days_left = (expires_at - now).days
    if days_left < 0:
        status = "error"
        message = f"Tokens Garmin expirés depuis {abs(days_left)} jour(s) ({tokens_dir})."
    elif days_left < TOKEN_WARNING_THRESHOLD_DAYS:
        status = "warning"
        message = f"Tokens Garmin : encore {days_left} jour(s) avant échéance estimée."
    else:
        status = "ok"
        message = f"Tokens Garmin valides ({days_left} jour(s) restants estimés)."
    fix = "uv run garmin-mcp-auth" if status != "ok" else None
    return build_check(
        check_id, status, message, fix,
        expires_at=expires_at.replace(microsecond=0).isoformat(), days_left=days_left, source=source,
    )


# ---------------------------------------------------------------------------
# garmin_mcp
# ---------------------------------------------------------------------------


def _extra_bin_dirs() -> list:
    """Répertoires usuels que `scripts/daily-sync.sh` ajoute au PATH (mêmes emplacements ; `daily-sync.sh`
    les met EN TÊTE, le doctor les cherche APRÈS le PATH courant) : un `ssh hôte commande` non interactif
    n'a pas `~/.local/bin`, alors que la synchronisation, elle, trouve `garmin-mcp`."""
    home = Path.home()
    app = home / "Library/Application Support/AI Running Coach"
    return [str(home / ".local/bin"), str(home / ".opencode/bin"), str(home / ".claude/bin"),
            str(app / "node-runtime/bin"), str(app / "npm-tools/bin"),
            str(home / ".cargo/bin"), "/opt/homebrew/bin", "/usr/local/bin"]


def _which_with_extra(command: str) -> Optional[str]:
    """`shutil.which` sur le PATH courant PUIS sur les répertoires de `_extra_bin_dirs()`.
    Les entrées vides du PATH sont écartées (une entrée vide = dossier courant pour `shutil.which`)."""
    dirs = [d for d in os.environ.get("PATH", os.defpath).split(os.pathsep) if d] + _extra_bin_dirs()
    return shutil.which(command, path=os.pathsep.join(dirs))


def _resolve_mcp_server(workspace: Path) -> dict:
    """Lit `.mcp.json` du workspace avec des garde-fous : un fichier écrit à
    la main (ou par un scénario de test) peut avoir `mcpServers` en liste,
    `args` en chaîne, ou des valeurs d'`env` non-chaînes — jamais de plantage
    ici, un défaut raisonnable à la place."""
    default = {"command": "garmin-mcp", "args": ["stdio"], "env": {}}
    mcp_json = workspace / ".mcp.json"
    if not mcp_json.is_file():
        return default
    try:
        data = json.loads(mcp_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    if not isinstance(data, dict):
        return default
    servers = data.get("mcpServers")
    if not isinstance(servers, dict):
        return default
    server = servers.get("garmin")
    if not isinstance(server, dict):
        return default

    command = server.get("command", default["command"])
    if not isinstance(command, str) or not command:
        command = default["command"]

    args = server.get("args", default["args"])
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        args = list(default["args"])

    raw_env = server.get("env", {})
    env: dict = {}
    if isinstance(raw_env, dict):
        for key, value in raw_env.items():
            if isinstance(key, str) and isinstance(value, str):
                env[key] = value

    return {"command": command, "args": args, "env": env}


def check_garmin_mcp_presence(workspace: Path) -> dict:
    """Vérification par défaut : présence + exécutabilité SEULEMENT.

    Aucun process n'est lancé, aucun octet ne part sur le réseau, aucun
    fichier n'est touché. Pourquoi c'est suffisant par défaut : lancer
    réellement `garmin-mcp` exécute son `main()`, qui appelle
    `init_api()` → `Garmin.login(tokenstore)` **avant** de servir quoi que ce
    soit en MCP — donc de vrais appels réseau vers Garmin Connect (avec
    retries), une possible réécriture de `garmin_tokens.json` lors d'un
    rafraîchissement du DI token (`Client._refresh_di_token` → `dump`), et
    même une authentification SSO complète si `GARMIN_EMAIL`/`GARMIN_PASSWORD`
    traînent dans l'environnement (transmis tel quel via `os.environ`). Rien
    de tout cela n'est nécessaire pour répondre à « le binaire MCP `garmin`
    est-il installé et exécutable ? » — et `install.sh` évite déjà
    `garmin-mcp --version` pour la même raison (cela démarre le serveur stdio
    et bloque). Le vrai handshake reste disponible en opt-in : `--probe-mcp`.
    """
    check_id = "garmin_mcp"
    server = _resolve_mcp_server(workspace)
    command_path = _which_with_extra(server["command"])
    if not command_path or not os.access(command_path, os.X_OK):
        return build_check(
            check_id, "error",
            f"Commande MCP « {server['command']} » introuvable ou non exécutable dans le PATH.",
            fix=GARMIN_MCP_INSTALL_FIX,
        )
    return build_check(
        check_id, "ok",
        f"MCP garmin : commande « {server['command']} » présente ({command_path}).",
        fix=None,
    )


def check_garmin_token_perms(tokens_dir: Path, config: dict, home: Optional[Path] = None) -> dict:
    """GHSA-wjhr-76vg-2hvc : des jetons Garmin (jeton de rafraîchissement compris) créés par une
    ancienne version de garmin-mcp, un autre outil ou une connexion garminconnect directe peuvent
    rester lisibles par les autres comptes de la machine (0644 / dossier 0755). `warning` si le
    dossier, un fichier ou `~/.garminconnect_base64` est accessible au groupe/autres. Ne lit JAMAIS
    le contenu des fichiers (seulement leurs droits) ; ne suit pas les liens symboliques."""
    check_id = "garmin_token_perms"
    source = (config.get("data") or {}).get("source", "garmin")
    if source != "garmin":
        return build_check(check_id, "info",
                           f"[data].source = \"{source}\" — jetons Garmin non applicables.", fix=None)
    base64_file = (home or Path.home()) / ".garminconnect_base64"
    open_items = []
    base64_open = False
    try:
        b64_mode = base64_file.lstat().st_mode
        if stat.S_ISREG(b64_mode) and b64_mode & 0o077:
            open_items.append(f"{base64_file.name} ({b64_mode & 0o777:03o})")
            base64_open = True
    except OSError:
        pass
    try:
        dir_mode = tokens_dir.lstat().st_mode
    except OSError:
        dir_mode = None
    if dir_mode is None:
        if open_items:
            return build_check(
                check_id, "warning",
                "Jeton Garmin lisible par d'autres comptes de la machine : " + ", ".join(open_items)
                + " (GHSA-wjhr-76vg-2hvc). Relancer ./install.sh le resserre aussi.",
                fix="chmod 600 ~/.garminconnect_base64")
        return build_check(check_id, "info", f"Aucun dossier de jetons Garmin ({tokens_dir}).", fix=None)
    if stat.S_ISLNK(dir_mode):
        return build_check(check_id, "info",
                           f"{tokens_dir} est un lien symbolique : droits non resserrés automatiquement.", fix=None)
    if not stat.S_ISDIR(dir_mode):
        return build_check(check_id, "info", f"{tokens_dir} n'est pas un dossier : droits non vérifiés.", fix=None)
    if dir_mode & 0o077:
        open_items.insert(0, f"dossier ({dir_mode & 0o777:03o})")
    try:
        entries = sorted(tokens_dir.iterdir())
    except OSError:
        entries = []
    for entry in entries:
        try:
            mode = entry.lstat().st_mode
        except OSError:
            continue
        if stat.S_ISREG(mode) and mode & 0o077:
            open_items.append(f"{entry.name} ({mode & 0o777:03o})")
    if open_items:
        return build_check(
            check_id, "warning",
            "Jetons Garmin lisibles par d'autres comptes de la machine : " + ", ".join(open_items)
            + ". Ils ont pu être créés par une ancienne version de garmin-mcp ou un autre outil "
            "(GHSA-wjhr-76vg-2hvc). Relancer ./install.sh les resserre aussi.",
            fix=garmin_token_perms_fix(tokens_dir, base64_open),
        )
    return build_check(check_id, "ok", "Jetons Garmin : accessibles à leur seul propriétaire.", fix=None)


def installed_garmin_origin(home: Path) -> Optional[tuple]:
    """Origine VCS `(url, commit)` du serveur `garmin-mcp` installé par `uv tool` (dist-info
    `garmin_mcp-*`) ; `None` si illisible. Même lecture que `installed_intervals_origin`."""
    python = _tool_python("garmin-mcp", home)
    if python is None:
        return None
    env_dir = python.parent.parent
    for path in sorted(env_dir.glob("lib/python*/site-packages/garmin_mcp-*.dist-info/direct_url.json")):
        try:
            info = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(info, dict):
            return None
        vcs = info.get("vcs_info") if isinstance(info.get("vcs_info"), dict) else {}
        url = str(info.get("url") or "").rstrip("/")
        url = url[:-len(".git")] if url.endswith(".git") else url
        return url, str(vcs.get("commit_id") or "")
    return None


def check_garmin_mcp_pin(config: dict, home: Path) -> dict:
    """Le serveur garmin-mcp installé est-il au commit épinglé par `install.sh` ? Une installation
    non épinglée garde des dépendances transitives périmées (`uv tool install` re-résout
    pyproject.toml) avec des avis de sécurité connus : `warning` + commande de mise à jour.
    Jamais un `error`. Lecture locale seule. Ne concerne que `[data].source = "garmin"`."""
    check_id = "garmin_mcp_pin"
    source = (config.get("data") or {}).get("source", "garmin")
    if source != "garmin":
        return build_check(check_id, "info",
                           f"[data].source = \"{source}\" — serveur garmin-mcp non applicable.", fix=None)
    origin = installed_garmin_origin(home)
    if origin is None:
        return build_check(
            check_id, "info",
            "Origine du serveur garmin-mcp illisible (non installé par `uv tool`, ou environnement "
            "introuvable) : pin non vérifié.", fix=GARMIN_MCP_UPDATE_FIX)
    url, commit = origin
    short = commit[:7] or "?"
    if url != GARMIN_MCP_PINNED_URL:
        return build_check(
            check_id, "info",
            f"Serveur garmin-mcp installé depuis une origine personnalisée ({url or '?'}) : laissé tel quel.",
            fix=None)
    if commit == GARMIN_MCP_PINNED_COMMIT:
        return build_check(check_id, "ok", f"Serveur garmin-mcp au commit épinglé ({short}).", fix=None)
    return build_check(
        check_id, "warning",
        f"Serveur garmin-mcp au commit {short}, différent du pin du projet ({GARMIN_MCP_PINNED_COMMIT[:7]}) : "
        "la réinstallation au pin apporte les correctifs de sécurité des dépendances transitives "
        "(les jetons Garmin sont conservés). Relancer ./install.sh ou /update-coach.",
        fix=GARMIN_MCP_UPDATE_FIX)


def _read_line_with_timeout(proc: subprocess.Popen, request: str, timeout_s: float) -> str:
    try:
        proc.stdin.write(request.encode("utf-8"))
        proc.stdin.flush()
    except (BrokenPipeError, OSError, ValueError):
        pass
    try:
        proc.stdin.close()
    except (OSError, ValueError):
        pass

    result: "queue.Queue[bytes]" = queue.Queue(maxsize=1)

    def _reader() -> None:
        try:
            result.put(proc.stdout.readline())
        except (OSError, ValueError):
            result.put(b"")

    reader = threading.Thread(target=_reader, daemon=True)
    reader.start()
    try:
        line = result.get(timeout=timeout_s)
    except queue.Empty:
        return ""
    return line.decode("utf-8", errors="replace").strip()


def _terminate_group(proc: subprocess.Popen) -> None:
    """Tue le GROUPE de process (voir `start_new_session=True` dans
    `probe_garmin_mcp`) : un simple `proc.kill()` laisserait vivre les
    éventuels petits-enfants qu'un serveur MCP réel peut lancer."""
    try:
        pgid = os.getpgid(proc.pid)
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except OSError:
            pass
    try:
        proc.wait(timeout=2)
    except Exception:
        pass


def _looks_like_mcp_reply(line: str) -> bool:
    if not line:
        return False
    try:
        obj = json.loads(line)
    except (json.JSONDecodeError, TypeError):
        return False
    return isinstance(obj, dict) and obj.get("jsonrpc") == "2.0" and ("result" in obj or "error" in obj)


def probe_garmin_mcp(workspace: Path) -> dict:
    """Handshake MCP `initialize` RÉEL — opt-in (`--probe-mcp`) UNIQUEMENT.

    ATTENTION : ceci CONTACTE Garmin Connect. Lancer le vrai `garmin-mcp`
    exécute son `main()`, qui tente `Garmin.login(tokenstore)` avant de
    répondre au protocole MCP (voir `check_garmin_mcp_presence` pour le
    détail) — réseau, retries, possible réécriture des tokens, voire
    authentification complète si des identifiants traînent dans
    l'environnement. Le process est lancé dans un groupe dédié
    (`start_new_session=True`) et tué par groupe (`_terminate_group`) pour ne
    pas laisser d'orphelins si le handshake dépasse `MCP_PROBE_TIMEOUT_S`.
    """
    check_id = "garmin_mcp"
    server = _resolve_mcp_server(workspace)
    command_path = _which_with_extra(server["command"])
    if not command_path or not os.access(command_path, os.X_OK):
        return build_check(
            check_id, "error",
            f"Commande MCP « {server['command']} » introuvable ou non exécutable dans le PATH.",
            fix=GARMIN_MCP_INSTALL_FIX,
        )

    argv = [command_path, *server.get("args", [])]
    env = dict(os.environ)
    env.update(server.get("env", {}))
    request = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "coach-doctor", "version": "1.0"},
        },
    }) + "\n"

    try:
        proc = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=env, start_new_session=True,
        )
    except OSError as exc:
        return build_check(
            check_id, "error", f"Impossible de lancer « {server['command']} » : {exc}",
            fix=GARMIN_MCP_INSTALL_FIX,
        )

    try:
        reply = _read_line_with_timeout(proc, request, MCP_PROBE_TIMEOUT_S)
    finally:
        _terminate_group(proc)

    if _looks_like_mcp_reply(reply):
        return build_check(
            check_id, "ok",
            "MCP garmin joignable (handshake « initialize » réussi — a contacté Garmin Connect).",
            fix=None,
        )
    return build_check(
        check_id, "warning",
        "MCP garmin : commande présente mais aucune réponse MCP valide reçue dans le délai imparti "
        f"({MCP_PROBE_TIMEOUT_S:.0f}s) — vérifiez « garmin-mcp stdio » manuellement.",
        fix="garmin-mcp stdio",
    )


# ---------------------------------------------------------------------------
# config_files
# ---------------------------------------------------------------------------


def _toml_strict_available() -> bool:
    """`tomllib` (validation stricte) n'existe qu'à partir de Python 3.11 —
    en-dessous, `coach_config.read_toml` retombe sur un analyseur tolérant
    qui ne rejette pas toute syntaxe invalide (voir `_read_toml_fallback`).
    `ARC_FORCE_TOML_FALLBACK` permet aux tests de verrouiller ce chemin sans
    dépendre de la version de Python de la machine qui les exécute."""
    if os.environ.get("ARC_FORCE_TOML_FALLBACK"):
        return False
    return sys.version_info >= (3, 11)


def check_config_files(workspace: Path) -> dict:
    check_id = "config_files"
    workspace_toml = workspace / "config" / "workspace.toml"
    user_toml = workspace / "config" / "workspace.user.toml"

    # Un `workspace.user.toml` sans `workspace.toml` à côté est aussi cassé
    # que l'absence totale de configuration (defaults versionnés absents).
    if not workspace_toml.is_file():
        return build_check(check_id, "error", "config/workspace.toml introuvable.", fix="./install.sh")

    checked, problems = [], []
    for path, rel in ((workspace_toml, "config/workspace.toml"), (user_toml, "config/workspace.user.toml")):
        if not path.is_file():
            continue
        checked.append(rel)
        try:
            read_toml(path)
        except ConfigError as exc:
            problems.append(f"{rel} : {exc}")

    if problems:
        return build_check(
            check_id, "error", "TOML invalide — " + " ; ".join(problems),
            fix="corrigez le fichier signalé puis relancez `coach doctor`",
        )
    if not _toml_strict_available():
        return build_check(
            check_id, "warning",
            f"Validation TOML stricte indisponible (Python {platform.python_version()} < 3.11, pas de "
            f"`tomllib` — repli tolérant) : {', '.join(checked)} lus sans erreur, mais une syntaxe "
            "invalide pourrait passer inaperçue.",
            fix="utilisez Python ≥ 3.11 pour une validation stricte",
        )
    return build_check(check_id, "ok", f"Configuration TOML valide ({', '.join(checked)}).", fix=None)


# ---------------------------------------------------------------------------
# athlete_profile
# ---------------------------------------------------------------------------


def check_athlete_profile(workspace: Path, config: dict) -> dict:
    check_id = "athlete_profile"
    rel = config.get("athlete", {}).get("profile", "planning/Runner_Profile.md")
    path = workspace / rel
    if not path.is_file():
        return build_check(
            check_id, "warning", f"Profil athlète introuvable ({rel}) — lancez /coach-setup.",
            fix="/coach-setup",
        )
    text = path.read_text(encoding="utf-8", errors="replace")
    try:
        # Même analyseur que l'index (`arc_index.py` → `arc_legacy.parse_profile`) :
        # gère les variantes de libellés supportées et ne traverse jamais une
        # valeur sur plusieurs puces (contrairement à une regex `.*` naïve, qui
        # ferait passer un modèle non rempli pour un profil complet dès que la
        # puce suivante contient du texte).
        data = L.parse_profile(text)
    except Exception:
        data = {}
    hr_max = data.get("hr_max_bpm") is not None
    hr_rest = data.get("hr_rest_bpm") is not None
    if hr_max and hr_rest:
        return build_check(check_id, "ok", "FC max et FC de repos renseignées dans le profil.", fix=None)
    missing = [name for name, present in (("FC max", hr_max), ("FC de repos", hr_rest)) if not present]
    return build_check(
        check_id, "info",
        f"{' et '.join(missing)} absente(s) du profil ({rel}) — le coach basculera sur le RPE pour la charge.",
        fix=f"complétez {rel}",
    )


# ---------------------------------------------------------------------------
# index_freshness / out_of_contract — lecture seule de .arc/coach.db
# ---------------------------------------------------------------------------


def _open_readonly(db_path: Path) -> sqlite3.Connection:
    """Connexion sqlite EXPLICITEMENT en lecture seule (`mode=ro` +
    `PRAGMA query_only`) — jamais de réindexation ici. `as_uri()` (plutôt
    qu'une interpolation `f"file:{db_path}"` manuelle) gère correctement les
    chemins contenant `#`, des espaces ou d'autres caractères spéciaux."""
    conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
    conn.execute("PRAGMA query_only = 1")
    return conn


def check_index_freshness(workspace: Path) -> dict:
    check_id = "index_freshness"
    db_path = workspace / arc_index.DEFAULT_DB
    if not db_path.is_file():
        return build_check(
            check_id, "info", "Index .arc/coach.db jamais construit.",
            fix="python3 scripts/arc_index.py",
        )

    disk_files = arc_index.discover(workspace)
    disk_rel = {p.relative_to(workspace).as_posix() for p in disk_files}
    newest = max((p.stat().st_mtime for p in disk_files), default=None)

    try:
        conn = _open_readonly(db_path)
        try:
            indexed = {row[0] for row in conn.execute("SELECT path FROM source_file").fetchall()}
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return build_check(
            check_id, "warning", f"Index .arc/coach.db illisible ({exc}).",
            fix="python3 scripts/arc_index.py --rebuild",
        )

    deleted = indexed - disk_rel
    if deleted:
        return build_check(
            check_id, "warning",
            f"{len(deleted)} fichier(s) supprimé(s) du workspace mais toujours présent(s) dans l'index.",
            fix="python3 scripts/arc_index.py --rebuild",
        )
    if newest is None:
        return build_check(check_id, "ok", "Aucun fichier de données à indexer.", fix=None)
    # Marge d'une seconde contre les égalités de mtime dues à la résolution du
    # système de fichiers (certains FS n'ont qu'une précision à la seconde).
    if db_path.stat().st_mtime + 1 < newest:
        return build_check(
            check_id, "warning", "Index .arc/coach.db plus ancien qu'au moins un fichier du workspace.",
            fix="python3 scripts/arc_index.py",
        )
    return build_check(check_id, "ok", "Index .arc/coach.db à jour.", fix=None)


def check_out_of_contract(workspace: Path) -> dict:
    check_id = "out_of_contract"
    db_path = workspace / arc_index.DEFAULT_DB
    if not db_path.is_file():
        return build_check(
            check_id, "info", "Index absent — comptage des fichiers hors contrat impossible.",
            fix="python3 scripts/arc_index.py",
        )
    try:
        conn = _open_readonly(db_path)
        try:
            row = conn.execute(
                "SELECT COUNT(*) FROM source_file WHERE kind IS NOT NULL "
                "AND kind NOT IN ('athlete', 'objective') AND parsed_ok != 'ok'"
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return build_check(
            check_id, "warning", f"Index .arc/coach.db illisible ({exc}).",
            fix="python3 scripts/arc_index.py --rebuild",
        )
    count = row[0] if row else 0
    if count == 0:
        return build_check(check_id, "ok", "Aucun fichier hors contrat.", fix=None)
    return build_check(
        check_id, "warning", f"{count} fichier(s) hors contrat ```arc.",
        fix="python3 scripts/arc_index.py backfill-plan",
    )


# ---------------------------------------------------------------------------
# daily_sync_scheduled
# ---------------------------------------------------------------------------


def _uname() -> str:
    # ARC_FAKE_UNAME : même levier que tests/lib/stubs/uname, pour tester le
    # chemin launchd depuis Linux et inversement (tests/README.md).
    override = os.environ.get("ARC_FAKE_UNAME")
    if override:
        return override
    try:
        out = subprocess.run(["uname", "-s"], capture_output=True, text=True, timeout=3)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return platform.system()


# `garmin_watch.py` : ancien nom, encore présent dans les tâches posées avant le renommage.
WATCH_SCRIPTS = ("watch.py", "garmin_watch.py")
WATCH_STATE_REL = "logs/.watch-state.json"


def check_watch_heartbeat(check_id: str, workspace: Path, config: dict, now: datetime, installed: str) -> dict:
    """Mode surveillance : le planificateur existe, mais le watcher tourne-t-il vraiment ?

    `warning` si son dernier passage date de plus de 3 intervalles (cron arrêté,
    python introuvable…) : sans lui, plus aucune synchronisation n'a lieu hors
    du run de repli."""
    sync = config.get("sync") or {}
    try:
        interval = max(int(sync.get("watch_interval_min", 15)), 1)
    except (TypeError, ValueError):
        interval = 15
    try:
        state = json.loads((workspace / WATCH_STATE_REL).read_text(encoding="utf-8"))
        last = datetime.fromisoformat(state["last_check"])
    except (OSError, ValueError, KeyError, TypeError):
        return build_check(
            check_id, "warning", f"Surveillance installée ({installed}) mais jamais exécutée.",
            fix="python3 scripts/watch.py --dry-run",
        )
    reference = now.astimezone().replace(tzinfo=None) if now.tzinfo else now
    age_min = (reference - last).total_seconds() / 60
    if age_min > 3 * interval:
        return build_check(
            check_id, "warning",
            f"Surveillance silencieuse depuis {age_min:.0f} min (intervalle {interval} min).",
            fix="python3 scripts/watch.py --dry-run ; voir logs/watch.log",
        )
    runs = state.get("runs") or {}
    today = reference.date().isoformat()
    count = runs.get("count", 0) if runs.get("date") == today else 0
    return build_check(
        check_id, "ok",
        f"Surveillance Garmin active ({installed}, dernier passage il y a {max(age_min, 0):.0f} min, "
        f"{count} run(s) LLM aujourd'hui).",
        fix=None,
    )


def check_daily_sync(home: Path, workspace: Path | None = None, config: dict | None = None,
                     now: datetime | None = None) -> dict:
    """Jamais plus sévère qu'« info » : un daily-sync non installé est un choix
    valide (synchronisation manuelle), pas une panne — voir issue #31. Seul un
    watcher installé mais muet remonte en `warning` (check_watch_heartbeat)."""
    check_id = "daily_sync_scheduled"
    now = now or datetime.now()
    if _uname() == "Darwin":
        own = _own_plists(home, workspace)
        if own:
            plist = own[0]
            if workspace is not None and any(s in plist.read_text(encoding="utf-8", errors="replace") for s in WATCH_SCRIPTS):
                return check_watch_heartbeat(check_id, workspace, config or {}, now, "LaunchAgent")
            return build_check(check_id, "ok", f"LaunchAgent daily-sync installé ({plist}).", fix=None)
        orphans = _orphan_schedules(home, "")
        if orphans:
            return _orphan_info(check_id, orphans)
        return build_check(
            check_id, "info", "Aucun LaunchAgent daily-sync — synchronisation Garmin manuelle uniquement.",
            fix="./install.sh --daily-sync",
        )
    try:
        out = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return build_check(
            check_id, "info", "crontab injoignable — synchronisation Garmin manuelle uniquement.",
            fix="./install.sh --daily-sync",
        )
    ours = _own_cron_lines(out.stdout, workspace) if out.returncode == 0 else []
    if ours:
        if workspace is not None and any(s in line for line in ours for s in WATCH_SCRIPTS):
            return check_watch_heartbeat(check_id, workspace, config or {}, now, "cron")
        return build_check(check_id, "ok", "Tâche cron daily-sync présente.", fix=None)
    orphans = _orphan_schedules(home, out.stdout) if out.returncode == 0 else []
    if orphans:
        return _orphan_info(check_id, orphans)
    return build_check(
        check_id, "info", "Aucune tâche cron daily-sync — synchronisation Garmin manuelle uniquement.",
        fix="./install.sh --daily-sync",
    )


# ---------------------------------------------------------------------------
# ntfy_configured
# ---------------------------------------------------------------------------


def check_ntfy(config: dict) -> dict:
    check_id = "ntfy_configured"
    notifications = config.get("notifications", {})
    provider = notifications.get("provider", "none")
    if provider == "none":
        return build_check(
            check_id, "info", 'Notifications désactivées ([notifications].provider = "none").', fix=None,
        )
    if provider != "ntfy":
        return build_check(
            check_id, "warning", f"Fournisseur de notification inconnu : « {provider} ».",
            fix="scripts/arc_notify.py setup",
        )
    topic = notifications.get("ntfy_topic", "")
    if not topic:
        return build_check(
            check_id, "warning", "ntfy activé mais aucun topic configuré.", fix="scripts/arc_notify.py setup",
        )
    token_file = notifications.get("ntfy_token_file", "")
    if token_file:
        token_path = Path(token_file).expanduser()
        if not token_path.is_file():
            return build_check(
                check_id, "warning", f"Fichier de token ntfy introuvable ({token_path}).",
                fix="scripts/arc_notify.py setup",
            )
    return build_check(check_id, "ok", "Notifications ntfy configurées.", fix=None)


# ---------------------------------------------------------------------------
# fit_reader
# ---------------------------------------------------------------------------

# Outil `uv` dont l'interpréteur lit les FIT pour `skills/fit-download` (`--json`),
# par source — le même que celui dans lequel `download_fit.py` se relance.
FIT_READER_TOOLS = {"garmin": "garmin-mcp", "intervals": "intervals-icu-mcp"}
# Source COROS (#168) : lecteur de FIT dédié (install.sh, `COROS_FIT_READER_DIR`).
COROS_FIT_READER_REL = ".local/share/ai-running-coach/fit-reader/bin/python3"


def _tool_python(tool: str, home: Path) -> Optional[Path]:
    """Interpréteur de l'outil `uv` `tool` : celui du binaire du PATH (lien uv →
    `<env>/bin/<tool>`), sinon l'emplacement uv par défaut — même résolution que
    `download_fit._auto_relaunch`."""
    exe = shutil.which(tool)
    candidates = []
    if exe:
        candidates.append(Path(os.path.realpath(exe)).parent / "python3")
    candidates.append(home / f".local/share/uv/tools/{tool}/bin/python3")
    return next((c for c in candidates if c.is_file() and os.access(c, os.X_OK)), None)


def check_fit_reader(config: dict, home: Path) -> dict:
    """`fitparse` est-il importable dans l'environnement MCP de la source ? Sans lui,
    `download_fit.py --json` (et l'étape FIT du daily-sync) ne produit aucun
    échantillon : zones, GAP, découplage, VAM, descente, durabilité et dépense
    énergétique modèle restent vides. Typiquement une installation intervals.icu
    antérieure à la lecture des FIT, mise à jour par un simple `git pull` sans
    relancer `install.sh` (docs/update.md). `warning`, jamais `error` : les KPI de
    base restent disponibles. Lance un interpréteur local (`import fitparse`),
    aucun appel réseau."""
    check_id = "fit_reader"
    source = (config.get("data") or {}).get("source", "garmin")
    if source == "strava":
        return build_check(
            check_id, "info",
            "[data].source = \"strava\" — aucun fichier FIT : les flux par seconde sont normalisés par "
            "`download_fit.py --source strava` (stdlib), aucun lecteur `fitparse` requis.",
            fix=None,
        )
    if source == "coros":
        # COROS (#168) : environnement dédié créé par `./install.sh --source coros`.
        tool = "fit-reader"
        fix = "./install.sh --source coros"
        candidate = home / COROS_FIT_READER_REL
        python = candidate if candidate.is_file() and os.access(candidate, os.X_OK) else None
    else:
        tool = FIT_READER_TOOLS.get(source, FIT_READER_TOOLS["garmin"])
        fix = f"./install.sh --source {source}" if source in FIT_READER_TOOLS else "./install.sh"
        python = _tool_python(tool, home)
    if python is None:
        return build_check(
            check_id, "warning",
            f"Environnement « {tool} » introuvable : les fichiers FIT ne peuvent pas être lus "
            "(KPI fins — zones, GAP, VAM… — indisponibles).",
            fix=fix,
        )
    try:
        proc = subprocess.run([str(python), "-c", "import fitparse"], capture_output=True, timeout=30)
        available = proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        available = False
    if not available:
        return build_check(
            check_id, "warning",
            f"fitparse absent de l'environnement « {tool} » : les FIT téléchargés ne sont pas lus "
            "(KPI fins — zones, GAP, VAM… — indisponibles).",
            fix=fix,
        )
    return build_check(check_id, "ok", f"Lecteur FIT (fitparse) présent dans l'environnement « {tool} ».",
                       fix=None)


# ---------------------------------------------------------------------------
# strava_connection (#164)
# ---------------------------------------------------------------------------

STRAVA_TOKEN_REL = ".config/strava-mcp/config.json"
STRAVA_WRAPPER_REL = ".config/ai-running-coach/strava-mcp/run.sh"
STRAVA_NODE_MIN_MAJOR = 18


def check_strava_connection(workspace: Path, config: dict, home: Path) -> dict:
    """`[data].source = "strava"` : Node.js >= 18 (le serveur est un paquet npm lancé par `npx`),
    wrapper du projet, serveur `strava` déclaré dans `.mcp.json`, fichier de jetons du serveur
    (`~/.config/strava-mcp/config.json`) et ses droits. STATIQUE : lit seulement l'existence des clés
    `accessToken`/`refreshToken`/`clientId`/`clientSecret` — JAMAIS leur valeur, qui n'est ni
    affichée, ni journalisée, ni conservée. Aucun appel réseau : l'échéance du jeton d'accès (6 h)
    n'est pas une alerte, le serveur et `download_fit.py` le rafraîchissent seuls ; seul un jeton de
    rafraîchissement absent ou révoqué impose de relancer `connect-strava`. Hors source strava :
    `info`, jamais une panne."""
    check_id = "strava_connection"
    source = (config.get("data") or {}).get("source", "garmin")
    if source != "strava":
        return build_check(check_id, "info",
                           f"[data].source = \"{source}\" — connexion Strava non applicable.", fix=None)
    fix_install = "./install.sh --source strava"
    node = shutil.which("node")
    if not node or not shutil.which("npx"):
        return build_check(check_id, "error",
                           f"Node.js (node + npx, version {STRAVA_NODE_MIN_MAJOR} ou plus) introuvable dans le PATH : "
                           "le serveur MCP Strava ne peut pas démarrer.",
                           fix="installer Node.js >= 18 (https://nodejs.org), puis " + fix_install)
    try:
        out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
        major = int(out.lstrip("v").split(".")[0])
    except (OSError, ValueError, subprocess.TimeoutExpired):
        major = None
    if major is not None and major < STRAVA_NODE_MIN_MAJOR:
        return build_check(check_id, "error",
                           f"Node.js {out} détecté : le serveur MCP Strava exige la version {STRAVA_NODE_MIN_MAJOR} ou plus.",
                           fix="mettre à jour Node.js (https://nodejs.org)")
    if not (home / STRAVA_WRAPPER_REL).is_file():
        return build_check(check_id, "error", f"Wrapper MCP absent (~/{STRAVA_WRAPPER_REL}).", fix=fix_install)
    try:
        servers = json.loads((workspace / ".mcp.json").read_text(encoding="utf-8")).get("mcpServers") or {}
    except (OSError, ValueError, AttributeError):
        servers = {}
    if not any(str(name).lower().startswith("strava") for name in servers):
        return build_check(check_id, "error", "Aucun serveur MCP « strava » déclaré dans .mcp.json.", fix=fix_install)
    token_file = home / STRAVA_TOKEN_REL
    data = _read_json_object(token_file)
    if data is None:
        return build_check(check_id, "error",
                           f"Compte Strava non connecté (~/{STRAVA_TOKEN_REL} absent ou illisible).",
                           fix="demander à l'agent d'exécuter l'outil connect-strava (docs/strava-setup.md)")
    if not data.get("refreshToken"):
        return build_check(check_id, "error", "Jeton de rafraîchissement Strava absent : la connexion ne peut pas se renouveler.",
                           fix="demander à l'agent d'exécuter connect-strava avec force=true")
    if not (data.get("clientId") and data.get("clientSecret")):
        return build_check(check_id, "warning",
                           "Identifiants de l'application Strava (clientId/clientSecret) absents du fichier de jetons : "
                           "le rafraîchissement automatique échouera.",
                           fix="demander à l'agent d'exécuter connect-strava avec force=true")
    try:
        mode = token_file.stat().st_mode & 0o077
    except OSError:
        mode = 0
    if mode:
        return build_check(check_id, "warning",
                           f"~/{STRAVA_TOKEN_REL} est lisible par d'autres utilisateurs (il contient le secret client et les jetons).",
                           fix=f"chmod 600 ~/{STRAVA_TOKEN_REL}")
    return build_check(check_id, "ok",
                       "Strava : Node.js, wrapper, serveur MCP et jetons présents (valeurs non affichées ; la validité "
                       "réelle du jeton n'est testée par aucun appel réseau ici).", fix=None)

# ---------------------------------------------------------------------------
# coros_connection (montre COROS, `[coros].mcp = "relay"`)
# ---------------------------------------------------------------------------

COROS_TOKEN_DIR_REL = ".config/ai-running-coach/coros"
COROS_LOGIN_FIX = "python3 scripts/arc_coros_auth.py login"


def _coros_token_dir(home: Path) -> Path:
    custom = os.environ.get("ARC_COROS_DIR", "").strip()
    return Path(custom).expanduser() if custom else home / COROS_TOKEN_DIR_REL


def check_coros_connection(workspace: Path, config: dict, home: Path, now: datetime, probe: bool = False) -> dict:
    """`[coros].mcp = "relay"` (`./install.sh --coros`) : relais `scripts/arc_coros_mcp.py` déclaré
    dans `.mcp.json`, pas masqué par une entrée `coros` ajoutée à la main dans Claude Code (portée
    locale, prioritaire), jetons du projet présents avec un jeton de rafraîchissement, droits 700/600.
    STATIQUE : lit l'existence des clés et l'échéance, JAMAIS la valeur d'un jeton ; un jeton d'accès
    expiré n'est pas une panne (le relais le renouvelle). `probe` (`--probe-mcp`) : appel réel du MCP
    COROS par `arc_coros_auth.py verify`. Sans relais : `info`."""
    check_id = "coros_connection"
    source = (config.get("data") or {}).get("source", "garmin")
    if str((config.get("coros") or {}).get("mcp", "off")).strip() != "relay":
        if source == "coros":
            # Source COROS (#168) : le relais est la source de données — sans lui, aucune lecture.
            return build_check(check_id, "error",
                               "[data].source = \"coros\" mais [coros].mcp ≠ \"relay\" : aucun serveur COROS déclaré.",
                               fix="./install.sh --source coros")
        return build_check(check_id, "info", "[coros].mcp ≠ \"relay\" — montre COROS non installée.", fix=None)
    fix_install = "./install.sh --source coros" if source == "coros" else "./install.sh --coros"
    relay = Path(__file__).resolve().parent / "arc_coros_mcp.py"
    try:
        servers = json.loads((workspace / ".mcp.json").read_text(encoding="utf-8")).get("mcpServers") or {}
    except (OSError, ValueError, AttributeError):
        servers = {}
    entry = servers.get("coros") if isinstance(servers.get("coros"), dict) else {}
    if not str(entry.get("command", "")).endswith("arc_coros_mcp.py"):
        return build_check(check_id, "error", "Serveur MCP « coros » (relais) absent de .mcp.json.", fix=fix_install)
    if not os.access(relay, os.X_OK):
        return build_check(check_id, "error", f"Relais non exécutable ({relay}).", fix=fix_install)
    claude_store = _read_json_object(home / ".claude.json") or {}
    # Claude Code range le projet sous le chemin tel qu'il l'a vu, pas forcément résolu
    # (macOS : /var → /private/var, ou un workspace atteint par un lien symbolique).
    # Plusieurs clés peuvent désigner le même dossier (lancé une fois par chaque chemin) : toutes comptent.
    target = os.path.realpath(workspace)
    locals_ = [v.get("mcpServers") for k, v in (claude_store.get("projects") or {}).items()
               if isinstance(v, dict) and os.path.realpath(k) == target]
    if any(isinstance(local, dict) and "coros" in local for local in locals_):
        return build_check(check_id, "warning",
                           "Une entrée « coros » ajoutée à la main dans Claude Code masque le relais du projet "
                           "(portée locale prioritaire) : deux connexions, et la vôtre n'est pas renouvelée par le projet.",
                           fix="claude mcp remove coros -s local")
    tdir = _coros_token_dir(home)
    tokens = _read_json_object(tdir / "tokens.json")
    if tokens is None or not (tdir / "client.json").is_file() or not tokens.get("access_token"):
        return build_check(check_id, "error", "Compte COROS non connecté (aucun jeton du projet).", fix=COROS_LOGIN_FIX)
    if not tokens.get("refresh_token"):
        return build_check(check_id, "error", "Jeton de rafraîchissement COROS absent : la connexion ne peut pas se renouveler.",
                           fix=COROS_LOGIN_FIX)
    loose = []
    for path in (tdir, tdir / "client.json", tdir / "tokens.json"):
        try:
            if path.stat().st_mode & 0o077:
                loose.append(path.name)
        except OSError:
            pass
    if loose:
        return build_check(check_id, "warning",
                           f"Jetons COROS lisibles par d'autres utilisateurs ({', '.join(loose)}).",
                           fix=f"chmod 700 ~/{COROS_TOKEN_DIR_REL} && chmod 600 ~/{COROS_TOKEN_DIR_REL}/*.json")
    expires = _safe_epoch_to_datetime(tokens.get("expires_at"))
    days = round((expires - now).total_seconds() / 86400, 1) if expires else None
    validity = (f"accès encore valable {days} jours" if days is not None and days > 0
                else "accès expiré, renouvelé au prochain appel")
    if probe:
        try:
            proc = subprocess.run([sys.executable, str(relay.parent / "arc_coros_auth.py"), "verify", "--json"],
                                  capture_output=True, text=True, timeout=60)
            result = json.loads(proc.stdout or "{}")
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            result = {"ok": False, "error": str(exc)}
        if not result.get("ok"):
            return build_check(check_id, "error", f"MCP COROS : {result.get('error', 'appel refusé')}.", fix=COROS_LOGIN_FIX)
        return build_check(check_id, "ok", f"COROS : relais déclaré, connecté, {result.get('tools')} outils (appel réel).",
                           fix=None)
    return build_check(check_id, "ok",
                       f"COROS : relais déclaré, jetons du projet présents ({validity} ; valeurs non affichées, "
                       "aucun appel réseau ici — --probe-mcp pour un appel réel).", fix=None)


# ---------------------------------------------------------------------------
# intervals_mcp_pin (#165)
# ---------------------------------------------------------------------------


def installed_intervals_origin(home: Path) -> Optional[tuple]:
    """Origine VCS `(url, commit)` du serveur `intervals-icu-mcp` installé par `uv tool`,
    lue dans le `direct_url.json` (PEP 610) du dist-info de son environnement ; `None` si
    l'environnement ou ce fichier est introuvable/illisible. Aucun réseau, aucun process."""
    python = _tool_python("intervals-icu-mcp", home)
    if python is None:
        return None
    env_dir = python.parent.parent
    for path in sorted(env_dir.glob("lib/python*/site-packages/intervals_icu_mcp-*.dist-info/direct_url.json")):
        try:
            info = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(info, dict):
            return None
        vcs = info.get("vcs_info") if isinstance(info.get("vcs_info"), dict) else {}
        # Même dépôt écrit autrement (`….git`, barre finale) : même origine (cf. install.sh).
        url = str(info.get("url") or "").rstrip("/")
        url = url[:-len(".git")] if url.endswith(".git") else url
        return url, str(vcs.get("commit_id") or "")
    return None


def check_intervals_mcp_pin(config: dict, home: Path) -> dict:
    """#165 : le serveur intervals.icu installé est-il au commit épinglé par `install.sh` ?

    Une installation antérieure (eddmann/intervals-icu-mcp@cb91d4a) expose les outils SANS
    préfixe `icu_` alors que le coach, ses skills et la politique du chat parlent désormais
    `icu_*` : `warning` + commande de mise à jour. Jamais un `error` (rien n'est cassé côté
    données). Ne concerne que `[data].source = "intervals"` — `info` ailleurs, un athlète
    Garmin n'a rien à faire. Lecture locale seule (voir `installed_intervals_origin`)."""
    check_id = "intervals_mcp_pin"
    source = (config.get("data") or {}).get("source", "garmin")
    if source != "intervals":
        return build_check(
            check_id, "info",
            "[data].source != \"intervals\" — serveur intervals.icu non applicable.", fix=None,
        )
    origin = installed_intervals_origin(home)
    if origin is None:
        return build_check(
            check_id, "info",
            "Origine du serveur intervals-icu-mcp illisible (non installé par `uv tool`, ou "
            "environnement introuvable) : pin non vérifié.",
            fix=INTERVALS_MCP_UPDATE_FIX,
        )
    url, commit = origin
    short = commit[:7] or "?"
    if url == INTERVALS_MCP_LEGACY_URL:
        return build_check(
            check_id, "warning",
            f"Serveur intervals-icu-mcp installé depuis l'ancien dépôt eddmann (@{short}) : ses outils "
            "n'ont pas le préfixe `icu_` attendu par le coach (et sans push de séance structuré). "
            "Relancer l'installation ; ouvrir ensuite une NOUVELLE session (docs/update.md).",
            fix=INTERVALS_MCP_UPDATE_FIX,
        )
    if url == INTERVALS_MCP_PINNED_URL:
        if commit == INTERVALS_MCP_PINNED_COMMIT:
            env_file = home / ".config" / "ai-running-coach" / "intervals-icu-mcp" / ".env"
            try:
                too_open = env_file.is_file() and (env_file.stat().st_mode & 0o077) != 0
            except OSError:
                too_open = False
            if too_open:
                # La clé API ne doit être lisible que par son propriétaire (jamais lue ici).
                return build_check(
                    check_id, "warning",
                    f"Serveur intervals-icu-mcp au commit épinglé ({short}), mais le fichier "
                    "d'identifiants est lisible par d'autres comptes de la machine.",
                    fix=f"chmod 600 {env_file}",
                )
            return build_check(
                check_id, "ok", f"Serveur intervals-icu-mcp au commit épinglé ({short}).", fix=None,
            )
        return build_check(
            check_id, "info",
            f"Serveur intervals-icu-mcp au commit {short}, différent du pin du projet "
            f"({INTERVALS_MCP_PINNED_COMMIT[:7]}) : relancer l'installation pour s'aligner.",
            fix=INTERVALS_MCP_UPDATE_FIX,
        )
    return build_check(
        check_id, "info",
        f"Serveur intervals-icu-mcp installé depuis une origine personnalisée ({url or '?'}) : "
        "laissé tel quel, compatibilité des outils `icu_*` non garantie.",
        fix=None,
    )


# ---------------------------------------------------------------------------
# llm_config / chat_service / opencode_cli — chat et sync sur une API
# ---------------------------------------------------------------------------


def llm_env_path() -> Path:
    override = os.environ.get("ARC_LLM_ENV")
    return Path(override).expanduser() if override else Path.home() / ".config/ai-running-coach/llm.env"


def _llm_env_defines(path: Path, variable: str) -> bool:
    """Vrai si `variable=<non vide>` figure dans llm.env — sans jamais lire la valeur
    ailleurs que pour tester qu'elle n'est pas vide, et sans la conserver."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    for line in lines:
        match = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$", line)
        if match and match.group(1) == variable and match.group(2).strip().strip("\"'"):
            return True
    return False


def _uses_opencode(config: dict) -> bool:
    sync, chat = config.get("sync") or {}, config.get("chat") or {}
    return sync.get("runner") == "opencode" or (
        bool(chat.get("enabled")) and chat.get("backend") == "opencode"
    )


def _mcp_gateway_only(workspace: Path) -> bool:
    """`.mcp.json` ne déclare que la passerelle leanproxy (aucun serveur direct garmin/intervals) ?"""
    try:
        data = json.loads((workspace / ".mcp.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    servers = data.get("mcpServers") if isinstance(data, dict) else None
    if not isinstance(servers, dict):
        return False
    # Serveur direct : « garmin » ou tout nom commençant par « intervals » (Intervals_icu…), sans tenir compte de la casse.
    direct = [n for n in servers if str(n).lower() in ("garmin", "coros")
              or str(n).lower().startswith(("intervals", "strava"))]
    return "leanproxy" in servers and not direct


# Points du diagnostic `arc_llm.py check` (#268) déjà couverts par les contrôles statiques de `llm_config`
# ou par `opencode_cli` : non repris, pour ne pas dire deux fois la même chose.
_LLM_DIAG_SKIP = {"key", "env_mode", "key_config", "opencode"}


def _llm_diagnostic(workspace: Optional[Path], probe: bool) -> Optional[list]:
    """Points `warn`/`error` du diagnostic de connexion IA (`arc_llm.py check`), ou None s'il échoue.

    Statique par défaut (aucun appel réseau) ; `probe` = `--probe-llm`. Le doctor reste robuste :
    toute exception du diagnostic est avalée (il ne doit jamais empêcher les autres vérifications)."""
    if workspace is None:
        return []
    try:
        import arc_llm_check
        report = arc_llm_check.run_checks(workspace, probe)
    except Exception:  # noqa: BLE001
        return None
    kept = [c for c in report.get("checks", []) if c.get("status") in ("warn", "error") and c.get("id") not in _LLM_DIAG_SKIP]
    return sorted(kept, key=lambda c: c["status"] != "error")   # les erreurs d'abord : leur action est proposée en premier


def check_llm_config(config: dict, workspace: Optional[Path] = None, probe_llm: bool = False) -> dict:
    """Jamais plus sévère qu'un `warning` : une configuration LLM incohérente prive
    du chat ou de la sync API, mais n'empêche pas le reste du coach de fonctionner.
    Ne lit ni n'affiche jamais une clé — seulement son NOM, et sa présence."""
    check_id = "llm_config"
    sync, chat = config.get("sync") or {}, config.get("chat") or {}
    chat_on = bool(chat.get("enabled"))
    runner = sync.get("runner", "claude")
    sync_key = str(sync.get("api_key_env") or "")
    chat_key = str(chat.get("api_key_env") or "") if chat_on else ""
    api_mode = bool(sync_key) or chat_on or runner == "opencode"
    if not api_mode:
        return build_check(
            check_id, "info",
            "Aucune API LLM configurée (sync sur abonnement, chat désactivé).",
            fix="./install.sh --llm openrouter|anthropic|openai",
        )

    problems: list = []
    if runner not in ("crush", "claude", "codex", "copilot", "opencode", "gemini", "cursor"):
        problems.append(f"[sync].runner inconnu (« {runner} »)")
    sync_model = str(sync.get("model") or "")
    if runner == "opencode" and sync_model and "/" not in sync_model:
        problems.append("[sync].model doit être au format fournisseur/modèle pour le runner opencode")
    if sync_key and runner in ("codex", "copilot", "gemini", "cursor"):
        problems.append(f"[sync].api_key_env est ignoré par le runner {runner}")
    if runner == "opencode" and workspace is not None and _mcp_gateway_only(workspace):
        problems.append("opencode + leanproxy non pris en charge pour la synchronisation — utilisez le mode direct")
    if chat_on:
        backend = chat.get("backend", "claude")
        model = str(chat.get("model") or "")
        if backend not in ("claude", "opencode", "crush", "mock"):
            problems.append(f"[chat].backend inconnu (« {backend} »)")
        if backend in ("opencode", "crush") and "/" not in model:
            problems.append(f"[chat].model doit être au format fournisseur/modèle pour le backend {backend}")
        if backend == "claude" and "/" in model:
            problems.append("[chat].model ressemble à un identifiant OpenCode alors que le backend est claude")

    keys = sorted({k for k in (sync_key, chat_key) if k})
    env_path = llm_env_path()
    if keys:
        if not env_path.is_file():
            problems.append(f"{env_path} absent (clés attendues : {', '.join(keys)})")
        else:
            try:
                mode = env_path.stat().st_mode & 0o777
            except OSError:
                mode = 0o600
            if mode & 0o077:
                problems.append(f"{env_path} est lisible par d'autres utilisateurs (mode {oct(mode)[2:]}, attendu 600)")
            for key in keys:
                if not _llm_env_defines(env_path, key) and not os.environ.get(key):
                    problems.append(f"variable {key} non définie dans {env_path}")
    if os.environ.get("ANTHROPIC_API_KEY") and "ANTHROPIC_API_KEY" in keys:
        problems.append(
            "ANTHROPIC_API_KEY est exporté dans l'environnement : Remote Control refuse la clé API "
            "(à garder dans llm.env uniquement)"
        )
    diag = _llm_diagnostic(workspace, probe_llm)
    unavailable = diag is None and workspace is not None
    diag = diag or []
    if problems:
        problems.extend(c["message"].rstrip(".") for c in diag)
        if unavailable:
            problems.append("diagnostic de connexion indisponible")
        return build_check(
            check_id, "warning", "Configuration LLM à revoir : " + " ; ".join(problems) + ".",
            fix="./install.sh --llm openrouter|anthropic|openai (crée llm.env en mode 600)",
        )
    if unavailable:
        return build_check(
            check_id, "info", "Configuration LLM cohérente, mais le diagnostic de connexion IA est indisponible "
            "(essayez python3 scripts/arc_llm.py check).", fix="python3 scripts/arc_llm.py check",
        )
    if diag:
        return build_check(
            check_id, "warning", "Connexion IA à revoir : " + " ; ".join(c["message"].rstrip(".") for c in diag) + ".",
            fix=" ; ".join(dict.fromkeys(c["action"] for c in diag if c.get("action"))) or None,
        )
    parts = [f"sync : {runner}" + (f" ({sync.get('model')})" if sync.get("model") else "")]
    if chat_on:
        parts.append(f"chat : {chat.get('backend', 'claude')} ({chat.get('model')})")
    return build_check(
        check_id, "ok",
        "Configuration LLM cohérente — " + ", ".join(parts)
        + (f" ; clé(s) {', '.join(keys)} présente(s) (valeurs non lues)." if keys else ".")
        + (" Test réseau (--probe-llm) : aucun problème détecté." if probe_llm and workspace is not None else ""),
        fix=None,
    )


def _chat_health_url(chat: dict) -> str:
    listen = str(chat.get("listen") or "127.0.0.1")
    host = "127.0.0.1" if listen in ("0.0.0.0", "::", "") else listen
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"http://{host}:{chat.get('port', 8766)}/api/chat/healthz"


def _chat_container_deployed(engine_root: Path) -> bool:
    """Vrai si `deploy/dashboard/.env` active `compose.chat.yaml` dans `COMPOSE_FILE` (chat en conteneur)."""
    try:
        text = (engine_root / "deploy/dashboard/.env").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    for line in text.splitlines():
        m = re.match(r"^\s*COMPOSE_FILE\s*=\s*(.*)$", line)
        if m and "compose.chat.yaml" in m.group(1).strip().strip("\"'").split(":"):
            return True
    return False


def check_chat_service(home: Path, config: dict, engine_root: Optional[Path] = None) -> dict:
    """`info`/`warning` uniquement — jamais `error` : un chat arrêté est une
    dégradation de confort, pas une panne du coach."""
    check_id = "chat_service"
    chat = config.get("chat") or {}
    if not chat.get("enabled"):
        return build_check(
            check_id, "info", "Chat avec le coach désactivé ([chat].enabled = false).",
            fix="./install.sh --chat",
        )
    darwin = _uname() == "Darwin"
    unit = home / (CHAT_LAUNCHD_PLIST_REL if darwin else CHAT_SYSTEMD_UNIT_REL)
    installed = unit.is_file()
    url = _chat_health_url(chat)
    reachable, detail = False, ""
    payload = None
    try:
        with urllib.request.urlopen(url, timeout=CHAT_HEALTH_TIMEOUT_S) as response:  # noqa: S310 - boucle locale
            payload = json.loads(response.read(65536).decode("utf-8", errors="replace") or "{}")
        reachable = True
    except urllib.error.HTTPError as exc:
        # `/healthz` répond 503 quand le backend n'est pas sain : le service TOURNE, c'est son
        # corps qui dit pourquoi (HTTPError hérite d'URLError : à traiter avant).
        try:
            payload = json.loads(exc.read(65536).decode("utf-8", errors="replace") or "{}")
        except (OSError, ValueError):
            payload = {"ok": False}
        if not isinstance(payload, dict) or payload.get("ok") is not True:
            payload = {**(payload if isinstance(payload, dict) else {}), "ok": False}   # erreur HTTP = jamais « sain »
        reachable = True
    except (urllib.error.URLError, OSError, ValueError, TimeoutError):
        reachable = False
    if reachable:
        if isinstance(payload, dict) and payload.get("ok") is False:
            check = payload.get("backend_check")
            detail = f" — backend : {check}" if isinstance(check, str) and len(check) <= 120 else ""
            return build_check(
                check_id, "warning", f"Service du chat joignable ({url}) mais non sain{detail}.",
                fix="scripts/coach-chat.sh logs",
            )
    if reachable:
        where = "service installé" if installed else "lancé à la main (aucun service installé)"
        return build_check(check_id, "ok", f"Service du chat joignable ({where}).", fix=None)
    if not installed and _chat_container_deployed(engine_root or Path(__file__).resolve().parent.parent):
        # Déploiement en conteneur (compose.chat.yaml) : ni service systemd/launchd, ni port local — rien à sonder d'ici.
        return build_check(
            check_id, "info", "Chat déployé derrière un proxy (conteneur) — vérification locale impossible.",
            fix=None,
        )
    if not installed and str(chat.get("auth") or "local") == "proxy":
        return build_check(
            check_id, "warning",
            f"Chat activé (auth = proxy) : aucun service local et {url} injoignable — normal si le chat tourne "
            "en conteneur (compose.chat.yaml) ; sinon : ./install.sh --chat",
            fix="./install.sh --chat",
        )
    if not installed:
        return build_check(
            check_id, "warning", f"Chat activé mais aucun service installé et {url} injoignable.",
            fix="./install.sh --chat",
        )
    return build_check(
        check_id, "warning", f"Service du chat installé mais {url} injoignable.",
        fix="scripts/coach-chat.sh restart && scripts/coach-chat.sh logs",
    )


# ---------------------------------------------------------------------------
# telegram — bot Telegram (#174)
# ---------------------------------------------------------------------------

TELEGRAM_SYSTEMD_UNIT_REL = ".config/systemd/user/ai-running-coach-telegram.service"
TELEGRAM_LAUNCHD_PLIST_REL = "Library/LaunchAgents/com.ai-running-coach.telegram.plist"
TELEGRAM_DEFAULT_TOKEN_FILE = "~/.config/ai-running-coach/telegram.env"
TELEGRAM_TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{20,}$")
# Le service écrit un battement à chaque interrogation (≤ poll_timeout_s + marge) : au-delà, il est mort.
TELEGRAM_HEARTBEAT_MAX_AGE_S = 300


def check_telegram(workspace: Path, home: Path, config: dict, now: datetime) -> dict:
    """`info`/`warning` uniquement : un bot arrêté est une dégradation de confort. Ne lit le jeton
    que pour en tester le FORMAT et n'affiche jamais sa valeur."""
    check_id = "telegram"
    tg = config.get("telegram") or {}
    if not tg.get("enabled"):
        return build_check(check_id, "info", "Bot Telegram désactivé ([telegram].enabled = false).",
                           fix="./install.sh --telegram")
    problems: list = []
    ids = tg.get("allowed_chat_ids")
    if not isinstance(ids, list) or not [i for i in ids if str(i).strip()]:
        problems.append("[telegram].allowed_chat_ids est vide (tout est refusé ; python3 scripts/arc_telegram.py whoami)")
    token_path = Path(os.path.expanduser(str(tg.get("token_file") or TELEGRAM_DEFAULT_TOKEN_FILE)))
    if not token_path.is_file():
        problems.append(f"fichier du jeton absent ({token_path})")
    else:
        try:
            mode = token_path.stat().st_mode & 0o777
            text = token_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            mode, text = 0o600, ""
        if mode & 0o077:
            problems.append(f"{token_path} est lisible par d'autres utilisateurs (mode {oct(mode)[2:]}, attendu 600)")
        values = [m.group(1).strip().strip("\"'") for m in
                  (re.match(r"^\s*(?:export\s+)?TELEGRAM_BOT_TOKEN=(.*)$", line) for line in text.splitlines()) if m]
        values = [v for v in values if v]
        if not values:
            problems.append("TELEGRAM_BOT_TOKEN non défini dans le fichier du jeton")
        elif not TELEGRAM_TOKEN_RE.match(values[-1]):
            problems.append("TELEGRAM_BOT_TOKEN : format inattendu (valeur non affichée)")
    if os.environ.get("TELEGRAM_BOT_TOKEN"):
        problems.append("TELEGRAM_BOT_TOKEN est exporté dans l'environnement : à garder dans le fichier du jeton seulement")
    if tg.get("chat_bridge"):
        chat = config.get("chat") or {}
        if not chat.get("enabled"):
            problems.append("chat_bridge = true mais [chat].enabled = false (la conversation libre répondra qu'elle est indisponible)")
        elif str(chat.get("auth") or "local") != "local":
            problems.append("chat_bridge exige [chat].auth = \"local\"")
    darwin = _uname() == "Darwin"
    unit = home / (TELEGRAM_LAUNCHD_PLIST_REL if darwin else TELEGRAM_SYSTEMD_UNIT_REL)
    beat = workspace / ".arc/telegram/heartbeat"
    alive = False
    try:
        alive = (now.timestamp() - beat.stat().st_mtime) <= TELEGRAM_HEARTBEAT_MAX_AGE_S
    except OSError:
        pass
    if not alive:
        if not unit.is_file():
            problems.append("aucun service installé et aucun signe de vie du bot")
        else:
            problems.append("service installé mais sans signe de vie récent (scripts/coach-telegram.sh logs)")
    if problems:
        fix = "scripts/coach-telegram.sh restart && scripts/coach-telegram.sh logs" if unit.is_file() else "./install.sh --telegram"
        return build_check(check_id, "warning", "Bot Telegram à revoir : " + " ; ".join(problems) + ".", fix=fix)
    bridge = "conversation libre activée" if tg.get("chat_bridge") else "retours en un geste seulement"
    return build_check(check_id, "ok", f"Bot Telegram actif ({bridge} ; jeton non affiché).", fix=None)


# ---------------------------------------------------------------------------
# telegram_chat — conversation sur abonnement (Claude Code Channels, expérimental, #337)
# ---------------------------------------------------------------------------

TELEGRAM_CHAT_SYSTEMD_UNIT_REL = ".config/systemd/user/ai-running-coach-telegram-chat.service"
TELEGRAM_CHAT_LAUNCHD_PLIST_REL = "Library/LaunchAgents/com.ai-running-coach.telegram-chat.plist"
# Socket (-L) ET nom de session du tmux dédié (scripts/coach-telegram-chat.sh).
TELEGRAM_CHAT_TMUX = "coach-telegram-chat"


def _env_file_token(path: Path) -> str:
    """Dernière valeur non vide de `TELEGRAM_BOT_TOKEN=` dans un fichier d'environnement ('' sinon).
    La valeur sert uniquement à des comparaisons : elle n'est jamais écrite dans un message."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    values = [m.group(1).strip().strip("\"'") for m in
              (re.match(r"^\s*(?:export\s+)?TELEGRAM_BOT_TOKEN=(.*)$", line) for line in text.splitlines()) if m]
    values = [v for v in values if v]
    return values[-1] if values else ""


def _tmux_session_alive() -> bool:
    tmux = _which_with_extra("tmux")
    if not tmux:
        return False
    try:
        done = subprocess.run([tmux, "-L", TELEGRAM_CHAT_TMUX, "has-session", "-t", TELEGRAM_CHAT_TMUX],
                              capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def check_telegram_chat(workspace: Path, home: Path, config: dict) -> dict:
    """`info`/`warning` uniquement (mode expérimental, confort). Ne compare les jetons que pour détecter
    qu'ils sont IDENTIQUES (deux processus en long polling sur le même bot → erreur 409) : aucune valeur
    de jeton n'apparaît dans un message. Aucun appel réseau."""
    check_id = "telegram_chat"
    install_fix = "scripts/coach-telegram-chat.sh install"
    darwin = _uname() == "Darwin"
    unit = home / (TELEGRAM_CHAT_LAUNCHD_PLIST_REL if darwin else TELEGRAM_CHAT_SYSTEMD_UNIT_REL)
    session = _tmux_session_alive()
    if not unit.is_file() and not session:
        return build_check(check_id, "info",
                           "Conversation Telegram sur abonnement (Channels, expérimental) non installée.",
                           fix=install_fix)
    problems: list = []
    for tool, hint in (("claude", "Claude Code"), ("bun", "Bun, requis par le plugin Telegram"), ("tmux", "tmux")):
        if not _which_with_extra(tool):
            problems.append(f"{tool} introuvable ({hint})")
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or str(home / ".claude")
    state = Path(os.environ.get("TELEGRAM_STATE_DIR") or (Path(config_dir) / "channels/telegram"))
    env_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    plugin_token = env_token or _env_file_token(state / ".env")
    if not plugin_token:
        problems.append("plugin Telegram non configuré (/plugin install telegram@claude-plugins-official puis /telegram:configure)")
    access = _read_json_object(state / "access.json")
    if access is None:
        problems.append("politique d'accès du bot absente ou illisible (scripts/coach-telegram-chat.sh run --pairing)")
    else:
        policy = access.get("dmPolicy", "pairing")
        if policy != "allowlist":
            problems.append(f"politique d'accès « {policy} » au lieu de « allowlist » (/telegram:access policy allowlist)")
        elif not [i for i in (access.get("allowFrom") if isinstance(access.get("allowFrom"), list) else []) if str(i).strip()]:
            problems.append("politique allowlist sans compte autorisé (/telegram:access pair <code>)")
        raw_groups = access.get("groups")
        if raw_groups is not None and not isinstance(raw_groups, dict):
            problems.append("access.json : « groups » invalide (objet attendu), le script refusera de démarrer")
        else:
            groups = raw_groups or {}
            open_groups = [g for g in groups.values()
                           if not (isinstance(g, dict) and isinstance(g.get("allowFrom"), list) and g["allowFrom"])]
            if open_groups:
                problems.append(f"{len(open_groups)} groupe(s) sans liste allowFrom (ou invalide(s)) : n'importe quel "
                                "membre parlerait au coach (/telegram:access)")
    tg = config.get("telegram") or {}
    bot_file = Path(os.path.expanduser(str(tg.get("token_file") or TELEGRAM_DEFAULT_TOKEN_FILE)))
    if plugin_token and plugin_token == _env_file_token(bot_file):
        problems.append("le jeton du plugin est identique à celui de [telegram].token_file : deux processus en long "
                        "polling sur le même bot provoquent l'erreur 409 (créez un second bot avec BotFather)")
    if not (workspace / ".claude/telegram-chat.settings.json").is_file():
        problems.append("réglages dédiés absents (.claude/telegram-chat.settings.json : scripts/coach-telegram-chat.sh install)")
    if unit.is_file() and not session:
        problems.append("service installé mais session tmux absente (scripts/coach-telegram-chat.sh restart)")
    elif not session:
        problems.append("session tmux absente (scripts/coach-telegram-chat.sh start)")
    if problems:
        return build_check(check_id, "warning",
                           "Conversation Telegram (Channels) à revoir : " + " ; ".join(problems) + ".",
                           fix="scripts/coach-telegram-chat.sh status && scripts/coach-telegram-chat.sh logs" if unit.is_file() else install_fix)
    return build_check(check_id, "ok",
                       "Conversation Telegram sur abonnement active (Channels, expérimental ; bot distinct, jetons non affichés).",
                       fix=None)


def _find_opencode() -> Optional[str]:
    return _which_with_extra("opencode")


def check_opencode_cli(config: dict) -> dict:
    check_id = "opencode_cli"
    if not _uses_opencode(config):
        return build_check(
            check_id, "info", "OpenCode non utilisé (ni runner de sync, ni backend du chat).", fix=None,
        )
    binary = _find_opencode()
    if not binary:
        return build_check(
            check_id, "warning", "OpenCode introuvable alors qu'un runner ou un backend l'utilise.",
            fix=OPENCODE_INSTALL_FIX,
        )
    try:
        out = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=5)
        version = (out.stdout or out.stderr).strip().splitlines()[0] if out.returncode == 0 and (out.stdout or out.stderr).strip() else ""
    except (OSError, subprocess.TimeoutExpired):
        version = ""
    if not version:
        return build_check(
            check_id, "warning", f"OpenCode présent ({binary}) mais « --version » ne répond pas.",
            fix=OPENCODE_INSTALL_FIX,
        )
    return build_check(check_id, "ok", f"OpenCode {version} ({binary}).", fix=None)


# ---------------------------------------------------------------------------
# Orchestration + CLI
# ---------------------------------------------------------------------------


def _load_config(workspace: Path) -> dict:
    try:
        return arc_index.load_config(workspace)
    except ConfigError:
        # Un TOML invalide est déjà signalé par `check_config_files` — les
        # autres vérifications continuent avec des défauts plutôt que de
        # planter toute la commande sur une seule section corrompue.
        return {}


GEAR_TOOLS_REQUIRED = ("get_gear", "get_activity_gear")
_LEANPROXY_WHITELIST_RE = re.compile(r'GARMIN_ENABLED_TOOLS"?\s*:\s*"([^"]*)"')


def _read_gear_whitelist(workspace: Path):
    """(outils | None, origine) de la liste blanche Garmin, LUE sans jamais contacter Garmin :
    `.mcp.json` du workspace (mode direct : entrée `garmin`, env `GARMIN_ENABLED_TOOLS`), sinon
    `~/.config/leanproxy_servers.yaml` (mode passerelle). `None` = liste non lisible (fichier
    absent, JSON invalide, config manuelle) — l'appelant ne doit alors RIEN affirmer."""
    mcp = workspace / ".mcp.json"
    if mcp.is_file():
        try:
            data = json.loads(mcp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = None
        servers = data.get("mcpServers") if isinstance(data, dict) else None
        if isinstance(servers, dict):
            garmin = servers.get("garmin")
            env = garmin.get("env") if isinstance(garmin, dict) else None
            listed = env.get("GARMIN_ENABLED_TOOLS") if isinstance(env, dict) else None
            if isinstance(listed, str) and listed.strip():
                return {t.strip() for t in listed.split(",") if t.strip()}, "mcp_json"
    yaml_path = Path.home() / ".config" / "leanproxy_servers.yaml"
    if yaml_path.is_file():
        try:
            m = _LEANPROXY_WHITELIST_RE.search(yaml_path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            m = None
        if m:
            return {t.strip() for t in m.group(1).split(",") if t.strip()}, "leanproxy"
    return None, None


def check_gear_sync(workspace: Path, config: dict) -> dict:
    """#133 — synchronisation du matériel Garmin, vérifiée STATIQUEMENT (aucun appel Garmin,
    aucune écriture — même contrat que le reste du script hors `--probe-mcp`) :

    1. la liste blanche `GARMIN_ENABLED_TOOLS` (`.mcp.json`, ou `~/.config/leanproxy_servers.yaml`
       en mode passerelle) contient `get_gear` et `get_activity_gear`. `install.sh` met `.mcp.json`
       à jour à chaque relance mais n'écrit `leanproxy_servers.yaml` que s'il est absent : en mode
       passerelle le correctif est manuel. Liste illisible → on ne dit rien de la liste blanche ;
    2. profil : segment `garmin:` illisible ou uuid dupliqué entre puces (⚠️), paires actives
       sans segment `garmin: <uuid>` (ℹ️). Une puce `(ignorée)` (matériel Garmin volontairement non
       suivi) ou `(retirée)` n'est jamais réclamée. Lister le matériel Garmin sans puce exige
       `get_gear` : c'est le rôle du coach, jamais du doctor ;
    3. retraite Garmin : d'après l'instantané `.arc/garmin_gear.json` (écrit par le coach ou la
       synchronisation à chaque `get_gear`, lu ici sans appel), paires liées retirées dans Garmin mais
       pas au profil (ℹ️ : déjà traitées comme retirées, à reporter sur la puce) ou l'inverse (ℹ️).
    """
    check_id = "gear_sync"
    source = (config.get("data") or {}).get("source", "garmin")
    if source == "strava":
        return build_check(
            check_id, "info",
            "[data].source = \"strava\" — le serveur Strava ne rend que le NOM de la paire (aucun identifiant "
            "attribuable par séance) ; attribution via le chat/défaut.",
            fix=None,
        )
    if source == "coros":
        return build_check(
            check_id, "info",
            "[data].source = \"coros\" — le MCP COROS n'expose aucun matériel ; attribution via le chat/défaut.",
            fix=None,
        )
    if source == "intervals":
        return build_check(
            check_id, "info",
            "[data].source = \"intervals\" — pas de matériel par séance côté intervals.icu "
            "(inventaire `icu_get_gear_list` en référence seulement) ; attribution via le chat/défaut.",
            fix=None,
        )
    tools, origin = _read_gear_whitelist(workspace)
    if tools is not None:
        missing = [t for t in GEAR_TOOLS_REQUIRED if t not in tools]
        if missing:
            if origin == "leanproxy":
                return build_check(
                    check_id, "warning",
                    f"Liste blanche leanproxy sans {', '.join(missing)} — `install.sh` n'écrit "
                    "~/.config/leanproxy_servers.yaml que s'il est absent : l'attribution du matériel Garmin "
                    "est indisponible.",
                    fix="éditez GARMIN_ENABLED_TOOLS dans ~/.config/leanproxy_servers.yaml : ajoutez "
                        "get_gear,get_activity_gear,add_gear_to_activity",
                )
            return build_check(
                check_id, "warning",
                f"Liste blanche `GARMIN_ENABLED_TOOLS` sans {', '.join(missing)} — l'attribution "
                "automatique du matériel Garmin est indisponible.",
                fix="./install.sh (relancez-le : la liste blanche de .mcp.json est mise à jour)",
            )
        whitelist_note = ""
    else:
        whitelist_note = " (liste blanche non lue : fichier absent ou illisible, mode passerelle ou config manuelle)"
    rel = config.get("athlete", {}).get("profile", "planning/Runner_Profile.md")
    path = workspace / rel
    pairs = []
    if path.is_file():
        try:
            pairs = L.parse_gear(path.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            pairs = []
    label = lambda g: g.get("name") or g["gear_id"]   # noqa: E731
    invalid = [g for g in pairs if g.get("garmin_uuid_invalid")]
    seen: dict = {}
    for g in pairs:
        if g.get("garmin_uuid"):
            seen.setdefault(g["garmin_uuid"], []).append(label(g))
    duplicates = {u: names for u, names in seen.items() if len(names) > 1}
    if invalid or duplicates:
        problems = []
        if invalid:
            problems.append("segment garmin: illisible (" + ", ".join(label(g) for g in invalid) + ")")
        if duplicates:
            problems.append("même uuid Garmin sur plusieurs puces (" + " / ".join(
                " + ".join(names) for names in duplicates.values()) + ")")
        return build_check(
            check_id, "warning", " ; ".join(problems) + whitelist_note + " — ces puces ne seront pas associées.",
            fix=f"corrigez les segments `garmin: <uuid>` de {rel} (uuid recopié de get_gear, un par paire)",
        )
    import arc_garmin_gear as GG
    snapshot = GG.load_cache(workspace)
    drift = GG.status_drift(pairs, snapshot)
    retired_in_garmin = [d for d in drift if d["kind"] == "retired_in_garmin"]
    if drift:
        parts = []
        if retired_in_garmin:
            parts.append(f"{len(retired_in_garmin)} paire(s) retirée(s) dans Garmin mais pas au profil ("
                         + ", ".join(d["name"] for d in retired_in_garmin) + ") — déjà traitée(s) comme retirée(s) "
                         "(aucune alerte, aucun rappel d'inspection)")
        back = [d for d in drift if d["kind"] == "active_in_garmin"]
        if back:
            parts.append(f"{len(back)} paire(s) retirée(s) au profil mais active(s) dans Garmin ("
                         + ", ".join(d["name"] for d in back) + ") — le profil prime, rien n'est changé")
        return build_check(
            check_id, "info", " ; ".join(parts) + whitelist_note + ".",
            fix=(f"demandez au coach de noter la retraite au profil (python3 scripts/arc_index.py garmin-gear-status "
                 f"--mark-retired <id>, après votre accord)" if retired_in_garmin else
                 "retirez la paire dans Garmin Connect, ou enlevez « (retirée) » de sa puce si elle est de nouveau portée"),
        )
    active = [g for g in pairs if not g.get("retired") and not g.get("ignored")]
    unlinked = [g for g in active if not g.get("garmin_uuid")]
    if unlinked:
        names = ", ".join(label(g) for g in unlinked)
        return build_check(
            check_id, "info",
            f"{len(unlinked)} paire(s) active(s) sans segment `garmin: <uuid>` ({names}){whitelist_note} — "
            "le coach propose l'association au prochain `get_gear` ; rien n'est jamais associé sans votre accord.",
            fix="demandez au coach « associe mes chaussures à Garmin » (aucun appel n'est fait par le doctor)",
        )
    if not active:
        msg = ("Outils matériel Garmin présents dans la liste blanche ; aucune paire active déclarée."
               if not whitelist_note else f"Aucune paire active déclarée{whitelist_note}.")
        return build_check(check_id, "ok", msg, fix=None)
    return build_check(
        check_id, "ok",
        f"{len(active)} paire(s) active(s), toutes associées à Garmin{whitelist_note}.", fix=None,
    )


WEIGHT_TOOLS_REQUIRED = ("get_daily_weigh_ins", "get_weigh_ins")


def check_weight_sync(workspace: Path, config: dict) -> dict:
    """#222 — poids lu dans Garmin Connect, vérifié STATIQUEMENT (aucun appel Garmin) : la liste
    blanche contient les deux outils de LECTURE des pesées. Jamais un avertissement : sans eux, le
    poids reste simplement déclaratif. Liste illisible → rien n'est affirmé."""
    check_id = "weight_sync"
    source = (config.get("data") or {}).get("source", "garmin")
    if source != "garmin":
        return build_check(
            check_id, "info",
            f"[data].source = \"{source}\" — le poids n'est pas lu à la source ; il reste celui que "
            "l'athlète déclare.",
            fix=None,
        )
    tools, origin = _read_gear_whitelist(workspace)
    if tools is None:
        return build_check(
            check_id, "ok",
            "Liste blanche non lue (fichier absent ou illisible, mode passerelle ou config manuelle) — "
            "rien à signaler.", fix=None,
        )
    missing = [t for t in WEIGHT_TOOLS_REQUIRED if t not in tools]
    if missing:
        fix = ("éditez GARMIN_ENABLED_TOOLS dans ~/.config/leanproxy_servers.yaml : ajoutez "
               "get_daily_weigh_ins,get_weigh_ins" if origin == "leanproxy"
               else "./install.sh (relancez-le : la liste blanche de .mcp.json est mise à jour)")
        return build_check(
            check_id, "info",
            f"Liste blanche `GARMIN_ENABLED_TOOLS` sans {', '.join(missing)} — le poids n'est pas lu "
            "dans Garmin Connect, il reste déclaratif.",
            fix=fix,
        )
    return build_check(check_id, "ok", "Pesées Garmin lisibles (lecture seule).", fix=None)


# ---------------------------------------------------------------------------
# openwearables (#220, épopée #216)
# ---------------------------------------------------------------------------

OW_INSTALL_FIX = ("voir docs/open-wearables.md#installation, puis "
                  "./install.sh --health-source openwearables --ow-url URL --ow-provider FABRICANT")
# Délai d'UNE requête passé au client (`check --timeout`), et marge de sécurité du sous-processus : le client
# enchaîne au plus 3 requêtes, un délai n'est jamais rejoué ; au-delà de la marge, l'instance est dite injoignable.
OW_REQUEST_TIMEOUT_S = 3.0
OW_PROBE_TIMEOUT_S = float(os.environ.get("ARC_OW_PROBE_TIMEOUT_S", str(OW_REQUEST_TIMEOUT_S * 4)))


def _ow_key_file(ow: dict) -> str:
    return (os.environ.get("ARC_OW_API_KEY_FILE") or str(ow.get("api_key_file") or "")).strip()


def _ow_static_problems(ow: dict, provider: str) -> list:
    """Problèmes de configuration locale (sans réseau) : liste de (message, fix)."""
    import urllib.parse
    import arc_health_source as HS

    problems = []
    if not provider:
        problems.append(("[health.openwearables].provider vide : le client refuse de lire sans fabricant "
                         f"(valeurs : {', '.join(HS.PROVIDERS)}).", OW_INSTALL_FIX))
    elif provider in HS.REFUSED_PROVIDERS:
        why = ("Garmin se lit en direct, jamais par Open Wearables" if provider == "garmin"
               else "Strava n'a aucune donnée de santé")
        problems.append((f"[health.openwearables].provider = « {provider} » refusé : {why}.", OW_INSTALL_FIX))
    elif provider not in HS.PROVIDERS:
        problems.append((f"[health.openwearables].provider = « {provider} » inconnu (faute de frappe ?) — "
                         f"valeurs : {', '.join(HS.PROVIDERS)}.", OW_INSTALL_FIX))
    base_url = (os.environ.get("ARC_OW_BASE_URL") or str(ow.get("base_url") or "")).strip()
    if not base_url:
        problems.append(("[health.openwearables].base_url vide.", OW_INSTALL_FIX))
    else:
        parsed = urllib.parse.urlsplit(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            problems.append(("[health.openwearables].base_url invalide (http(s)://hôte[:port], sans identifiants).",
                             OW_INSTALL_FIX))
    key_file = _ow_key_file(ow)
    if not key_file:
        problems.append(("[health.openwearables].api_key_file vide.", OW_INSTALL_FIX))
        return problems
    path = Path(key_file).expanduser()
    try:
        st = path.stat()
    except OSError:
        problems.append((f"Fichier de clé d'API absent ({key_file}).",
                         "créer la clé dans le portail Open Wearables puis ./install.sh --health-source "
                         "openwearables --ow-key-file FICHIER (docs/open-wearables.md#installation)"))
        return problems
    if st.st_mode & 0o077:
        problems.append((f"Fichier de clé d'API lisible par d'autres comptes (mode {st.st_mode & 0o777:o}).",
                         f"chmod 600 {key_file}"))
    # Taille seulement : le contenu de la clé n'est jamais lu ici (un fichier d'espaces seuls est
    # attrapé par le client à l'appel réel).
    if st.st_size == 0:
        problems.append((f"Fichier de clé d'API vide ({key_file}).", OW_INSTALL_FIX))
    return problems


def _ow_probe(workspace: Path) -> tuple:
    """Un seul `arc_openwearables.py check --json` (sous-processus : la clé n'entre jamais dans ce
    processus, ni dans argv). Rend (code de sortie | None si délai dépassé, JSON | {})."""
    script = Path(__file__).resolve().parent / "arc_openwearables.py"
    try:
        proc = subprocess.run([sys.executable, str(script), "--workspace", str(workspace), "check", "--json",
                               "--timeout", f"{OW_REQUEST_TIMEOUT_S:g}"],
                              capture_output=True, text=True, timeout=OW_PROBE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return None, {}
    except OSError:
        return 3, {}
    try:
        payload = json.loads(proc.stdout)
    except (ValueError, TypeError):
        payload = {}
    return proc.returncode, payload if isinstance(payload, dict) else {}


def check_openwearables(workspace: Path, config: dict, now: datetime, probe: bool = True) -> dict:
    """`[health].source = "openwearables"` : configuration (fabricant, adresse, fichier de clé d'API en
    mode 600 — la valeur n'est jamais lue ici ni affichée) ; puis, sauf `--no-probe-ow`, UN appel au client
    (`arc_openwearables.py check`, 3 s par requête, sous-processus plafonné à 12 s ; l'instance est celle de
    l'athlète) : instance joignable, clé acceptée, fabricant connecté et
    synchronisé récemment, forme de réponse compatible avec la version testée. Sans l'opt-in (clé absente
    ou `primary`) : `info`, jamais une panne ni un message alarmant — la fonction ne fait alors rien d'autre."""
    import arc_health_source as HS
    import arc_openwearables as OW

    check_id = "openwearables"
    raw = (config.get("health") or {}).get("source")
    if not (isinstance(raw, str) and raw.strip().lower() == "openwearables"):
        return build_check(check_id, "info", "Santé : source principale — Open Wearables non utilisé.", fix=None)
    ow = HS.openwearables_section(config)
    provider_raw = ow.get("provider")
    provider = provider_raw.strip().lower() if isinstance(provider_raw, str) else ""
    label = f"Open Wearables ({provider or 'fabricant ?'})"
    problems = _ow_static_problems(ow, provider)
    if problems:
        return build_check(check_id, "error", f"{label} : " + " ".join(m for m, _ in problems),
                           fix=" ; ".join(dict.fromkeys(f for _, f in problems)))
    tested = f"testée : {OW.TESTED_VERSION}"
    if not probe:
        return build_check(
            check_id, "ok",
            f"{label} : configuration complète, clé d'API présente en mode 600 (valeur non affichée). "
            f"Joignabilité non testée (--no-probe-ow ; version {tested}).", fix=None)
    code, payload = _ow_probe(workspace)
    error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
    kind = str(error.get("code") or "")
    if code is None:
        return build_check(check_id, "error",
                           f"{label} : l'instance ne répond pas dans le délai ({OW_PROBE_TIMEOUT_S:g} s).",
                           fix="démarrer l'instance (docker compose up -d) ou vérifier [health.openwearables].base_url "
                               "(docs/troubleshooting.md)")
    if code == 3:
        if kind == "auth":
            return build_check(check_id, "error", f"{label} : clé d'API refusée (401).",
                               fix="créer une nouvelle clé dans le portail Open Wearables puis ./install.sh "
                                   "--health-source openwearables --ow-key-file FICHIER (docs/troubleshooting.md)")
        return build_check(check_id, "error", f"{label} : instance injoignable ou réponse inexploitable.",
                           fix="démarrer l'instance (docker compose up -d) ou vérifier [health.openwearables].base_url "
                               "(docs/troubleshooting.md)")
    if code == 2:
        if kind == "ambiguous_user":
            return build_check(check_id, "warning",
                               f"{label} : plusieurs utilisateurs sur l'instance et aucun user_id configuré.",
                               fix="renseigner [health.openwearables].user_id (UUID de l'athlète) dans "
                                   "config/workspace.user.toml")
        if kind == "refused_provider":
            return build_check(check_id, "error", f"{label} : fournisseur refusé (Garmin se lit en direct, "
                               "Strava n'a aucune donnée de santé).", fix=OW_INSTALL_FIX)
        return build_check(check_id, "error", f"{label} : configuration refusée par le client ({kind or 'inconnue'}).",
                           fix=OW_INSTALL_FIX)
    if code != 0 or not payload:
        return build_check(check_id, "error", f"{label} : réponse du client inexploitable.", fix=OW_INSTALL_FIX)
    fresh = payload.get("freshness") if isinstance(payload.get("freshness"), dict) else {}
    warnings = []
    client_codes = {w.get("code") for w in (payload.get("warnings") or []) if isinstance(w, dict)}
    # Fournisseur SDK absent de la liste des connexions : fraîcheur INCONNUE, ni panne ni périmé.
    freshness_unknown = "freshness_unknown" in client_codes
    if payload.get("provider_connected") is not True and not (freshness_unknown and fresh.get("status") == "unknown"):
        warnings.append(f"fabricant non actif côté Open Wearables (statut : {fresh.get('status') or 'inconnu'})")
    age = None
    last = fresh.get("last_synced_at")
    if isinstance(last, str):
        try:
            age = max(0.0, (now - _parse_iso(last)).total_seconds() / 3600)
        except (ValueError, OverflowError):
            age = None
    if payload.get("stale") is True:
        warnings.append("dernière synchronisation plus ancienne que [health.openwearables].stale_after_h"
                        + (f" ({age:.0f} h)" if age is not None else ""))
    if payload.get("shape_ok") is not True:
        warnings.append(f"version d'Open Wearables non testée (réponses différentes de la version {OW.TESTED_VERSION})")
    if "insecure_transport" in client_codes:
        warnings.append("base_url en http:// vers un hôte non local : la clé d'API circule en clair "
                        "(utiliser https:// ou un VPN)")
    if "summary_hrv_multi_source" in client_codes:
        warnings.append("HRV du résumé de sommeil ignorée : plusieurs fabricants connectés à Open Wearables")
    if warnings:
        fix = ("vérifier la connexion du fabricant dans le portail Open Wearables ; version non testée : "
               "docs/open-wearables.md" if payload.get("shape_ok") is not True
               else "vérifier la connexion du fabricant dans le portail Open Wearables (docs/troubleshooting.md)")
        return build_check(check_id, "warning", f"{label} : " + " ; ".join(warnings) + ".", fix=fix)
    if freshness_unknown:
        return build_check(check_id, "info",
                           f"{label} : API compatible ({tested}) ; fraîcheur de la synchro inconnue "
                           "(fournisseur de l'application mobile OW, absent de la liste des connexions).", fix=None)
    when = f"dernière synchro il y a {age:.0f} h" if age is not None else "ancienneté de la synchro inconnue"
    return build_check(check_id, "ok", f"{label} : {when}, API compatible ({tested}).", fix=None)


GEAR_HISTORY_MIN_ACTIVITIES = 5
GEAR_HISTORY_MIN_RATIO = 0.5


def check_gear_history(workspace: Path, config: dict) -> dict:
    """#145 — historique sans matériel : information quand au moins `GEAR_HISTORY_MIN_ACTIVITIES`
    séances portent un `garmin_activity_id` ET que plus de la moitié (`GEAR_HISTORY_MIN_RATIO`) n'a pas de
    `gear_id` — un seul `gear_id` déclaré ne fait donc pas taire le signal. STATIQUE (lit les blocs `arc` de
    `activities/`, jamais l'index ni Garmin) ; jamais un avertissement."""
    check_id = "gear_history"
    source = (config.get("data") or {}).get("source", "garmin")
    if source in ("intervals", "strava", "coros"):
        return build_check(check_id, "info",
                           f"[data].source = \"{source}\" — pas de matériel Garmin à rattraper.", fix=None)
    with_id = without_gear = 0
    folder = workspace / "activities"
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        try:
            block = arc_index.C.extract_block(path.read_text(encoding="utf-8", errors="replace"))
        except (arc_index.C.ContractError, OSError):
            continue
        if not block or block.get("kind") != "activity":
            continue
        if block.get("garmin_activity_id") is not None:
            with_id += 1
            if not block.get("gear_id"):
                without_gear += 1
    if with_id >= GEAR_HISTORY_MIN_ACTIVITIES and without_gear / with_id > GEAR_HISTORY_MIN_RATIO:
        return build_check(
            check_id, "info",
            f"{without_gear} séance(s) sur {with_id} avec garmin_activity_id n'ont pas de gear_id — historique sans matériel : "
            "la carte Matériel reste vide. Lancer le rattrapage (simulation d'abord, aucun écrit sans --apply).",
            fix="python3 scripts/garmin_gear_backfill.py   # simulation ; ajouter --apply après relecture",
        )
    return build_check(check_id, "ok", "Historique cohérent (pas de rattrapage du matériel à proposer).", fix=None)


def check_garmin_check_not_applicable(check_id: str, source: str = "intervals") -> dict:
    """#68 : `[data].source = "intervals"` — ni tokens OAuth Garmin ni serveur
    MCP `garmin` à vérifier ici (aucun des deux n'est installé/enregistré
    avec cette source). Un statut `error`/`warning` serait un faux diagnostic
    (« tokens absents », « garmin-mcp introuvable ») pour un athlète qui n'a
    jamais eu de compte Garmin — `info`, jamais une panne."""
    return build_check(
        check_id, "info",
        f"[data].source = \"{source}\" — vérification Garmin non applicable.",
        fix=None,
    )


def run_single_check(check_id: str, workspace: Path, now: datetime, tokens_dir: Path, probe_mcp: bool,
                     probe_ow: bool = True, probe_llm: bool = False) -> dict:
    config = _load_config(workspace)
    source = (config.get("data") or {}).get("source", "garmin")
    if check_id in ("garmin_token", "garmin_mcp") and source in ("intervals", "strava", "coros"):
        return check_garmin_check_not_applicable(check_id, source)
    if check_id == "garmin_token":
        return check_garmin_token(now, tokens_dir)
    if check_id == "garmin_token_perms":
        return check_garmin_token_perms(tokens_dir, config)
    if check_id == "garmin_mcp_pin":
        return check_garmin_mcp_pin(config, Path.home())
    if check_id == "garmin_mcp":
        return probe_garmin_mcp(workspace) if probe_mcp else check_garmin_mcp_presence(workspace)
    if check_id == "config_files":
        return check_config_files(workspace)
    if check_id == "athlete_profile":
        return check_athlete_profile(workspace, config)
    if check_id == "index_freshness":
        return check_index_freshness(workspace)
    if check_id == "out_of_contract":
        return check_out_of_contract(workspace)
    if check_id == "daily_sync_scheduled":
        return check_daily_sync(Path.home(), workspace, config, now)
    if check_id == "ntfy_configured":
        return check_ntfy(config)
    if check_id == "gear_sync":
        return check_gear_sync(workspace, config)
    if check_id == "gear_history":
        return check_gear_history(workspace, config)
    if check_id == "weight_sync":
        return check_weight_sync(workspace, config)
    if check_id == "fit_reader":
        return check_fit_reader(config, Path.home())
    if check_id == "intervals_mcp_pin":
        return check_intervals_mcp_pin(config, Path.home())
    if check_id == "llm_config":
        return check_llm_config(config, workspace, probe_llm)
    if check_id == "chat_service":
        return check_chat_service(Path.home(), config)
    if check_id == "opencode_cli":
        return check_opencode_cli(config)
    if check_id == "strava_connection":
        return check_strava_connection(workspace, config, Path.home())
    if check_id == "telegram":
        return check_telegram(workspace, Path.home(), config, now)
    if check_id == "telegram_chat":
        return check_telegram_chat(workspace, Path.home(), config)
    if check_id == "openwearables":
        return check_openwearables(workspace, config, now, probe_ow)
    if check_id == "coros_connection":
        return check_coros_connection(workspace, config, Path.home(), now, probe_mcp)
    raise ValueError(f"vérification inconnue : {check_id!r}")


def run_all_checks(workspace: Path, now: datetime, tokens_dir: Path, probe_mcp: bool = False,
                   probe_ow: bool = True, probe_llm: bool = False) -> list:
    return [run_single_check(check_id, workspace, now, tokens_dir, probe_mcp, probe_ow, probe_llm)
            for check_id in CHECK_IDS]


def render_table(checks: list) -> str:
    lines = []
    for check in checks:
        icon = STATUS_ICON.get(check["status"], "?")
        lines.append(f"{icon} {check['id']:<22} {check['message']}")
        if check.get("fix") and check["status"] != "ok":
            lines.append(f"    → correctif : {check['fix']}")
    return "\n".join(lines)


def _normalize_iso(value: str) -> str:
    """`datetime.fromisoformat` n'accepte le suffixe `Z` qu'à partir de
    Python 3.11 — on le normalise nous-mêmes pour rester compatible plus bas."""
    value = value.strip()
    if value.endswith(("Z", "z")):
        value = value[:-1] + "+00:00"
    return value


def _parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(_normalize_iso(value))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def parse_now_arg(value: str) -> datetime:
    """Validateur `argparse` pour `--now` : une erreur propre (avec message
    d'usage) plutôt qu'une trace Python sur une valeur malformée."""
    try:
        return _parse_iso(value)
    except (ValueError, OverflowError) as exc:
        raise argparse.ArgumentTypeError(f"horloge --now invalide ({value!r}) : {exc}") from exc


def resolve_now(parsed_now: Optional[datetime]) -> datetime:
    if parsed_now is not None:
        return parsed_now
    env_value = os.environ.get("ARC_DOCTOR_NOW")
    if env_value:
        try:
            return _parse_iso(env_value)
        except (ValueError, OverflowError):
            print(
                f"coach_doctor: ARC_DOCTOR_NOW invalide ({env_value!r}) — horloge système utilisée.",
                file=sys.stderr,
            )
    return datetime.now(timezone.utc)


def resolve_tokens_dir(raw: Optional[str], workspace: Path) -> Path:
    """Voir la docstring du module pour l'ordre de résolution complet — même
    logique que `garmin_mcp/__init__.py` (`GARMINTOKENS` d'abord), avec
    `--tokens-dir` / `GARMIN_TOKENS_DIR` en plus pour les tests et #32.
    Implémentation partagée : `arc_credentials` (#127)."""
    return arc_credentials.garmin_tokens_dir(raw, workspace)


# ---------------------------------------------------------------------------
# Mode famille (#127) : registre, jetons, ntfy, sync par membre
# ---------------------------------------------------------------------------


def _family_registry(raw: Optional[str]):
    """(chemin, registre|None, erreur|None) ; `(None, None, None)` si aucun registre n'est à vérifier."""
    import arc_family
    if os.environ.get("ARC_LOCK_WORKSPACE") == "1":      # session confinée à UN workspace (chat d'un membre, sync)
        return None, None, None
    if not (raw or os.environ.get(arc_family.FAMILY_ENV)):    # jamais de découverte implicite du registre
        return None, None, None
    path = arc_family.resolve_registry_path(raw)
    try:
        return path, arc_family.load_registry(path), None
    except ConfigError as exc:
        return path, None, str(exc)


def _crontab_text() -> str:
    """Texte de la crontab de l'utilisateur ('' si absente ou injoignable)."""
    try:
        out = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout if out.returncode == 0 else ""


def _member_scheduled(home: Path, crontab: str, workspace: Path) -> bool:
    """Le workspace d'un membre a-t-il SA planification daily-sync ? Mêmes règles que `check_daily_sync`
    (marqueur cron historique ou suffixé, label launchd historique ou suffixé, `watch.py` comme
    `garmin_watch.py`) : appartenance lue sur l'`ARC_WORKSPACE` de la ligne / du plist, jamais sur une
    simple présence du chemin dans le texte."""
    # Une ligne / un plist SANS ARC_WORKSPACE (très ancienne installation) vaut « tous les workspaces » pour
    # `_same_workspace` (mono-athlète) : ici elle marquerait chaque membre planifié. On exige donc une
    # valeur déclarée.
    for line in _own_cron_lines(crontab, workspace):
        match = _ARC_WORKSPACE_RE.search(line)
        if match and match.group(1):
            return True
    agents = home / "Library" / "LaunchAgents"
    if not agents.is_dir():
        return False
    return any(_plist_workspace(p.read_text(encoding="utf-8", errors="replace"))
               for p in _own_plists(home, workspace))


def check_family(registry_path: Optional[Path], registry, error: Optional[str], home: Optional[Path] = None) -> list:
    """Les quatre vérifications du mode famille. Ne lit aucun secret : ni jeton Garmin, ni jeton ntfy."""
    if error is not None:
        return [build_check("family_registry", "error", f"Registre famille invalide : {error}",
                            fix="voir docs/family.md ; scripts/arc_family.py --family <registre>")]
    members = list(registry.members.values())
    checks = [build_check("family_registry", "ok",
                          f"Registre {registry_path} valide : {len(members)} membre(s) "
                          f"({', '.join(m.id for m in members)}).", fix=None, members=[m.id for m in members])]
    configs = {m.id: _load_config(m.workspace) for m in members}

    by_tokens: dict = {}
    for member in members:
        if (configs[member.id].get("data") or {}).get("source", "garmin") != "garmin":
            continue                                     # source intervals : pas de jetons Garmin
        tokens = resolve_tokens_dir(None, member.workspace)
        try:
            tokens = tokens.resolve()
        except OSError:
            pass
        by_tokens.setdefault(str(tokens), []).append(member.id)
    shared = {path: ids for path, ids in by_tokens.items() if len(ids) > 1}
    if shared:
        detail = "; ".join(f"{', '.join(ids)} → {path}" for path, ids in shared.items())
        checks.append(build_check(
            "family_tokens", "warning",
            f"Dossier de jetons Garmin partagé entre membres ({detail}) : une connexion écrase l'autre.",
            fix="un dossier de jetons propre à chaque membre : ./install.sh --workspace <dossier du membre> "
                "--garmin-tokens <dossier> (GARMINTOKENS dans son .mcp.json)",
            shared=[{"members": ids} for ids in shared.values()]))
    else:
        checks.append(build_check("family_tokens", "ok", "Aucun dossier de jetons Garmin partagé entre membres.",
                                  fix=None))

    by_topic: dict = {}
    for member in members:
        notif = configs[member.id].get("notifications") or {}
        if notif.get("provider") == "ntfy" and notif.get("ntfy_topic"):
            key = f"{str(notif.get('ntfy_url') or 'https://ntfy.sh').rstrip('/')}/{notif['ntfy_topic']}"
            by_topic.setdefault(key, []).append(member.id)
    same = [ids for ids in by_topic.values() if len(ids) > 1]
    if same:
        checks.append(build_check(
            "family_ntfy", "warning",
            "Même topic ntfy pour plusieurs membres (" + "; ".join(", ".join(ids) for ids in same)
            + ") : chacun recevrait les notifications des autres.",
            fix="[notifications].ntfy_topic distinct dans le workspace.user.toml de chaque membre",
            shared=[{"members": ids} for ids in same]))
    else:
        checks.append(build_check("family_ntfy", "ok", "Chaque membre a son propre topic ntfy (ou n'en utilise pas).",
                                  fix=None))

    home = home or Path.home()
    crontab = _crontab_text()
    unscheduled = [m.id for m in members if not _member_scheduled(home, crontab, m.workspace)]
    if unscheduled:
        checks.append(build_check(
            "family_sync", "info",
            "Synchronisation planifiée non détectée pour : " + ", ".join(unscheduled)
            + " (synchronisation manuelle, ou tâche d'un autre format).",
            fix="./install.sh --workspace <dossier du membre> --daily-sync", members=unscheduled))
    else:
        checks.append(build_check("family_sync", "ok", "Chaque membre a une synchronisation planifiée.", fix=None))
    return checks


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--workspace", help="racine du workspace (sinon ARC_WORKSPACE / défaut du moteur)")
    parser.add_argument("--json", action="store_true", help="sortie machine (voir schéma dans --help)")
    parser.add_argument("--now", type=parse_now_arg, help="horloge injectable, ISO8601 (tests, story #32)")
    parser.add_argument("--tokens-dir", help="override du répertoire de tokens Garmin (tests, GARMIN_TOKENS_DIR)")
    parser.add_argument(
        "--check", choices=CHECK_IDS,
        help="n'exécuter qu'une seule vérification (ex. --check garmin_token, pour la story #32)",
    )
    parser.add_argument(
        "--probe-mcp", action="store_true",
        help="handshake MCP réel au lieu d'une simple vérification de présence — CONTACTE Garmin Connect",
    )
    parser.add_argument(
        "--no-probe-ow", action="store_true",
        help="Open Wearables : configuration seule, sans appel à l'instance (hors ligne). Par défaut, avec "
             "[health].source = \"openwearables\" et une configuration complète, UN `arc_openwearables.py check` "
             "est fait (3 s par requête, sous-processus plafonné à 12 s) ; sans effet hors de cette source",
    )
    parser.add_argument(
        "--probe-llm", action="store_true",
        help="connexion IA : un appel réseau minimal vers le fournisseur configuré (clé valide, crédit, quota gratuit) "
             "— CONTACTE le fournisseur ; sans cette option, `llm_config` reste statique (voir `arc_llm.py check`)",
    )
    parser.add_argument("--probe-ow", action="store_true", help=argparse.SUPPRESS)  # ancien nom : sans effet
    parser.add_argument(
        "--family", metavar="REGISTRE",
        help="registre du mode famille (#127) : ajoute les vérifications family_* (ou ARC_FAMILY ; jamais avec "
             "--check, ni sous ARC_LOCK_WORKSPACE=1 qui interdit de décrire les autres membres)",
    )
    return parser


def main(argv: Optional[list] = None) -> int:
    args = build_parser().parse_args(argv)
    workspace = workspace_root(args.workspace)
    now = resolve_now(args.now)
    tokens_dir = resolve_tokens_dir(args.tokens_dir, workspace)
    _, tokens_source = arc_credentials.garmin_tokens_dir_with_source(args.tokens_dir, workspace)

    if args.check:
        checks = [run_single_check(args.check, workspace, now, tokens_dir, args.probe_mcp, not args.no_probe_ow,
                                     args.probe_llm)]
    else:
        checks = run_all_checks(workspace, now, tokens_dir, probe_mcp=args.probe_mcp, probe_ow=not args.no_probe_ow,
                                probe_llm=args.probe_llm)
    if not args.check:
        family_path, family_registry, family_error = _family_registry(args.family)
        if family_path is not None:
            checks = checks + check_family(family_path, family_registry, family_error)
    has_error = any(check["status"] == "error" for check in checks)

    if args.json:
        payload = {
            "generated_at": now.replace(microsecond=0).isoformat(),
            "workspace": str(workspace),
            "ok": not has_error,
            "tokens_dir": str(tokens_dir),
            "tokens_dir_source": tokens_source,
            "checks": checks,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"coach doctor — {workspace}")
        if tokens_source != arc_credentials.SOURCE_DEFAULT:
            print(f"Jetons Garmin : {tokens_dir} (source : {tokens_source})")
        print(render_table(checks))
        print()
        if has_error:
            print("Au moins une vérification est en échec (❌) — voir les correctifs ci-dessus.")
        else:
            print("Aucune vérification en échec.")
    return 1 if has_error else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ConfigError as exc:
        print(f"coach_doctor: {exc}", file=sys.stderr)
        sys.exit(1)
