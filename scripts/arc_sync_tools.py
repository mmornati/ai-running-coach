#!/usr/bin/env python3
"""Outils des serveurs sportifs : lecture vs écriture — source unique.

Utilisé par scripts/daily-sync.sh (filtres Claude/Copilot/Gemini/Cursor/OpenCode du
run headless) et par install.sh (règles de .cursor/cli.json). Une seule liste par source,
pour que la règle « aucune écriture distante sans confirmation » (#133, #165, #167) ne
dépende pas de l'exécuteur choisi.

Noms vérifiés dans les serveurs épinglés :
  garmin    — liste blanche GARMIN_TOOL_WHITELIST d'install.sh (+ opt-in #166/#167)
  intervals — fork hhopke au commit épinglé par INTERVALS_MCP_REF (#165) :
              annotations `readOnlyHint` de src/intervals_icu_mcp/server.py ;
              les anciens noms sans préfixe (eddmann) restent refusés aussi.
  strava    — r-huijts/strava-mcp 1.2.1 (#164), outils à tirets.
  coros     — MCP officiel COROS (relais scripts/arc_coros_mcp.py, install.sh --coros ou
              --source coros), liste relevée le 22 octobre 2026 (docs/coros.md) ; = WRITE_TOOLS du relais.

Ce module ne dépend que de la bibliothèque standard (voir CONTRIBUTING.md).

Usage (un outil par ligne) :
  arc_sync_tools.py write <source>
  arc_sync_tools.py read <source> [liste,blanche,garmin] [--deny-health]
  arc_sync_tools.py health-denied <source> [--deny-health]
  arc_sync_tools.py deny <source> [--deny-health]
  arc_sync_tools.py shell <source> [--deny-health]   # affectations bash pour daily-sync.sh

Porte aussi les commandes Python du moteur (SYNC_PYTHON_COMMANDS) et les écritures de fichiers
(SYNC_WRITE_PATHS) permises à la synchronisation.
"""

from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path
from typing import List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from coach_config import DATA_DIRS  # noqa: E402

# Préfixes d'un outil Garmin qui écrit (côté Garmin, ou un fichier local arbitraire).
GARMIN_WRITE_PREFIXES = (
    "schedule_", "upload_", "delete_", "unschedule_", "create_", "add_", "remove_", "set_",
    "log_", "update_", "upsert_", "bulk_", "download_", "request_reload",
)

# Outils d'écriture Garmin refusés explicitement (refus nommés : Claude, Copilot, Cursor).
GARMIN_WRITE_TOOLS = (
    "add_gear_to_activity", "remove_gear_from_activity", "schedule_workouts", "schedule_workout",
    "schedule_week", "upload_workout", "upload_workouts", "create_strength_workout",
    "create_walk_run_workout", "create_z2_walk_workout", "delete_workout", "delete_workouts",
    "unschedule_workout", "unschedule_workouts", "upload_course", "delete_course",
    "log_food", "log_custom_food", "create_custom_food", "update_custom_food", "upsert_and_log",
    "delete_food_log", "add_hydration_data", "add_weigh_in", "add_weigh_in_with_timestamps",
    "delete_weigh_ins", "add_body_composition", "set_blood_pressure", "set_activity_name",
    "request_reload", "download_activity_file",
)

# Santé Garmin (#220) : refusée au run headless quand la santé du bilan matinal vient d'Open
# Wearables (`[health].source = "openwearables"` avec `[data].source = "garmin"`) — une seule
# source santé par jour. Sans cette condition (deny_health), aucune liste ne change.
GARMIN_HEALTH_TOOLS = (
    "get_hrv_data", "get_rhr_day", "get_sleep_data", "get_training_readiness",
    # Body battery et stress : le contrat refuse body_battery_*/stress_avg dans un fichier santé
    # Open Wearables. Absents de la liste blanche livrée (défense en profondeur si une config les
    # expose à la main).
    "get_body_battery", "get_body_battery_events", "get_stress_data", "get_stress_summary",
    "get_all_day_stress",
)

# intervals.icu (#165) : outils sans `readOnlyHint` + téléchargements (`output_path`).
INTERVALS_WRITE_TOOLS = (
    "update_activity", "update_activity_streams", "bulk_create_manual_activities",
    "delete_activity", "update_wellness", "create_event", "update_event", "delete_event",
    "bulk_create_events", "bulk_update_event_access", "bulk_delete_events", "duplicate_events",
    "apply_training_plan", "create_workout", "update_workout", "delete_workout",
    "bulk_create_workouts", "create_workout_folder", "delete_workout_folder", "create_gear",
    "update_gear", "delete_gear", "create_gear_reminder", "update_gear_reminder",
    "update_sport_settings", "apply_sport_settings", "create_sport_settings",
    "delete_sport_settings", "add_activity_message", "create_custom_item",
    "update_custom_item", "delete_custom_item",
    # v5.6.0 : remplace les notes libres du profil athlète — jamais appelé par le projet.
    "update_athlete_notes",
    "download_activity_file", "download_fit_file", "download_gpx_file",
)

# intervals.icu : outils de lecture utiles à la synchronisation (liste blanche Gemini), noms du
# serveur épinglé (préfixe `icu_`).
INTERVALS_READ_TOOLS = (
    "icu_get_wellness_for_date", "icu_get_wellness_data", "icu_get_recent_activities",
    "icu_get_activities_by_date", "icu_get_activity_details", "icu_get_activity_intervals",
    "icu_get_calendar_events", "icu_get_upcoming_workouts", "icu_get_event", "icu_get_gear_list",
    "icu_get_athlete_profile", "icu_get_fitness_summary",
)

# Strava (#164) : outils qui AGISSENT (navigateur + port local, effacement des jetons, écriture).
STRAVA_WRITE_TOOLS = ("connect-strava", "disconnect-strava", "star-segment")
STRAVA_READ_TOOLS = (
    "get-recent-activities", "get-all-activities", "get-activity-details", "get-activity-laps",
    "get-activity-streams", "get-athlete-zones", "get-athlete-profile", "get-athlete-stats",
)

# COROS : les 7 outils d'écriture (camelCase : aucun préfixe d'écriture ne les couvre). Le relais
# refuse déjà toute écriture en headless (ARC_HEADLESS) ; ces refus nommés sont la seconde barrière,
# pour les exécuteurs qui chargent tous les serveurs du projet (OpenCode, Cursor).
COROS_WRITE_TOOLS = (
    "createScheduledWorkout", "updateScheduledWorkout", "scheduleWorkout",
    "createSingleWorkout", "updateWorkoutDetails", "createTrainingPlan", "updateTrainingPlan",
)
# COROS, source de données (#168) : lectures utiles à la synchronisation (liste blanche Gemini).
# `downloadActivityFitFiles` n'y est pas : le FIT passe par download_fit.py --source coros.
COROS_READ_TOOLS = (
    "querySportRecords", "getActivityDetail", "queryActivityLapData", "querySleepHrv",
    "querySleepOverview", "queryRestingHeartRate", "queryRecoveryStatus", "queryDailyHealthData",
    "queryMenstruationCycles", "queryTrainingSchedule", "queryScheduledWorkoutDetails",
    "queryFitnessAssessmentOverview", "queryTrainingLoadAssessment", "queryUserInfo", "queryDevices",
)
# Santé COROS refusée quand la santé du bilan vient d'Open Wearables (#220), comme pour Garmin.
COROS_HEALTH_TOOLS = (
    "querySleepHrv", "querySleepOverview", "queryRestingHeartRate", "queryRecoveryStatus",
    "queryDailyHealthData", "queryHealthCheckTimeSeries", "queryAvgHeartRate",
    "queryStressLevel", "queryStressTimeSeries",
)

# Outils santé de chaque source refusés quand la santé vient d'Open Wearables (deny_health).
HEALTH_TOOLS = {"garmin": GARMIN_HEALTH_TOOLS, "coros": COROS_HEALTH_TOOLS}


# Commandes Python du moteur permises pendant la synchronisation non surveillée : celles que citent
# skills/garmin-daily-sync, skills/garmin-sync-efficiency et le bilan matinal (agents/coach.md,
# agents/medical.md). (script, préfixes d'arguments permis) ; "" = le script sans argument, None =
# tous les arguments. En ajouter une ici = l'ouvrir à une consigne injectée dans une donnée
# synchronisée : jamais un script qui exécute une commande, écrit la configuration ou un service distant.
SYNC_PYTHON_COMMANDS = (
    ("scripts/arc_index.py", ("", "index", "--validate", "splits", "gear", "gear-attribution",
                              "garmin-gear-status", "equipment", "decisions", "hrv-baseline", "sleep-debt")),
    ("scripts/arc_guardrails.py", ("check", "day-advice", "injury-risk", "session-spike", "load-drift")),
    ("scripts/arc_weight_sync.py", ("plan",)),
    ("scripts/arc_openwearables.py", ("health-day",)),
    ("scripts/arc_cycle.py", ("mode",)),
    ("scripts/arc_coros_sleep.py", ("--date",)),
    ("skills/fit-download/scripts/download_fit.py", None),
)
# Fichiers que le modèle peut écrire pendant la synchronisation non surveillée (relatifs au workspace) :
# les dossiers de données, et la réponse brute de `get_gear` que lit `arc_index.py garmin-gear-status`.
SYNC_WRITE_PATHS = tuple(f"{d}/**" for d in DATA_DIRS) + (".arc/get_gear_response.json",)
ENGINE = Path(__file__).resolve().parent.parent


def edit_allow_rules() -> List[str]:
    """Règles `Edit(…)` de Claude Code : elles couvrent tous ses outils d'écriture (Write compris). Un nom
    d'outil nu (`Write`, `Edit`) permettrait aussi les chemins hors du workspace."""
    return [f"Edit({path})" for path in SYNC_WRITE_PATHS]


def python_allow_rules() -> List[str]:
    """Règles `Bash(…)` de Claude Code. « commande * » (espace avant le joker) vaut aussi sans argument
    et ne déborde pas sur un autre nom (`gear *` ne permet pas `gear-career`)."""
    rules = []
    for script, prefixes in SYNC_PYTHON_COMMANDS:
        for prefix in (None,) if prefixes is None else prefixes:
            if prefix == "":
                rules.append(f"Bash(python3 {script})")
            else:
                rules.append(f"Bash(python3 {script}{' ' + prefix if prefix else ''} *)")
    return rules


def python_deny_rules(engine: Path = ENGINE) -> List[str]:
    """Refus nommé de tout autre script du moteur. Nécessaire en plus de la liste permise : les réglages
    du workspace (`.claude/settings.json`, posés par install.sh pour les sessions interactives)
    s'AJOUTENT à `--allowedTools` et permettent d'autres scripts ; seul un refus prime sur eux."""
    allowed = {script for script, _ in SYNC_PYTHON_COMMANDS}
    scripts = sorted(p.relative_to(engine).as_posix()
                     for pattern in ("scripts/*.py", "skills/*/scripts/*.py") for p in engine.glob(pattern))
    return [f"Bash(python3 {s}*)" for s in scripts if s not in allowed]


def python_command_prefixes() -> List[str]:
    """Préfixes de commande pour Gemini, qui ne sait pas dire « sans argument » : un script permis
    sans argument l'est alors en entier (ses options dangereuses restent refusées sous ARC_LLM_SANDBOX)."""
    out = []
    for script, prefixes in SYNC_PYTHON_COMMANDS:
        if prefixes is None or "" in prefixes:
            out.append(f"python3 {script}")
        else:
            out += [f"python3 {script} {prefix}" for prefix in prefixes]
    return out


def write_tools(source: str) -> List[str]:
    """Outils d'écriture d'une source. intervals : noms `icu_` du serveur épinglé, puis anciens
    noms sans préfixe (installation pas encore mise à jour). Source inconnue : rien."""
    if source == "garmin":
        return list(GARMIN_WRITE_TOOLS)
    if source == "intervals":
        # Ancien serveur eddmann : mêmes noms sans préfixe (+ `duplicate_event` au singulier).
        return ["icu_" + t for t in INTERVALS_WRITE_TOOLS] + list(INTERVALS_WRITE_TOOLS) + ["duplicate_event"]
    if source == "strava":
        return list(STRAVA_WRITE_TOOLS)
    if source == "coros":
        return list(COROS_WRITE_TOOLS)
    return []


def read_tools(source: str, garmin_whitelist: str = "", deny_health: bool = False) -> List[str]:
    """Outils de lecture d'une source. garmin : la liste blanche (virgules), moins tout ce qui
    porte un préfixe d'écriture (et la santé quand elle vient d'Open Wearables)."""
    if source == "garmin":
        kept = []
        for tool in garmin_whitelist.replace(",", " ").split():
            if tool.startswith(GARMIN_WRITE_PREFIXES):
                continue
            if deny_health and tool in GARMIN_HEALTH_TOOLS:
                continue
            kept.append(tool)
        return kept
    if source == "intervals":
        return list(INTERVALS_READ_TOOLS)
    if source == "strava":
        return list(STRAVA_READ_TOOLS)
    if source == "coros":
        return [t for t in COROS_READ_TOOLS if not (deny_health and t in COROS_HEALTH_TOOLS)]
    return []


def health_denied_tools(source: str, deny_health: bool) -> List[str]:
    """Outils santé refusés pour cette source : vide hors du cas Open Wearables + Garmin ou COROS
    (intervals.icu : rien n'est refusé, icu_get_wellness_for_date sert aussi au cycle)."""
    if deny_health:
        return list(HEALTH_TOOLS.get(source, ()))
    return []


def deny_tools(source: str, deny_health: bool) -> List[str]:
    """Écritures de la source + outils santé refusés (copilot, gemini) ; cursor sépare les deux."""
    return write_tools(source) + health_denied_tools(source, deny_health)


def shell_assignments(source: str, deny_health: bool) -> List[str]:
    """Affectations bash (une par ligne, valeurs séparées par des espaces) lues par daily-sync.sh
    en un seul appel : listes de la source configurée, plus les écritures nommées de chaque
    type de serveur (la configuration OpenCode les refuse toutes)."""
    values = {
        "SYNC_GARMIN_WRITE_PREFIXES": GARMIN_WRITE_PREFIXES,
        "SYNC_WRITE_TOOLS": write_tools(source),
        "SYNC_READ_TOOLS": read_tools(source, deny_health=deny_health),
        "SYNC_HEALTH_DENIED_TOOLS": health_denied_tools(source, deny_health),
        "SYNC_DENY_TOOLS": deny_tools(source, deny_health),
        "SYNC_GARMIN_WRITE_TOOLS": write_tools("garmin"),
        "SYNC_INTERVALS_WRITE_TOOLS": write_tools("intervals"),
        "SYNC_STRAVA_WRITE_TOOLS": write_tools("strava"),
        "SYNC_COROS_WRITE_TOOLS": write_tools("coros"),
    }
    lines = [f"{name}={shlex.quote(' '.join(tools))}" for name, tools in values.items()]
    # Ces valeurs contiennent des espaces : séparées par des virgules (format de --allowedTools).
    for name, rules in (("SYNC_PYTHON_ALLOW", python_allow_rules()), ("SYNC_PYTHON_DENY", python_deny_rules()),
                        ("SYNC_PYTHON_PREFIXES", python_command_prefixes()), ("SYNC_EDIT_ALLOW", edit_allow_rules())):
        lines.append(f"{name}={shlex.quote(','.join(rules))}")
    return lines


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description="Outils des serveurs sportifs : lecture vs écriture.")
    parser.add_argument("kind", choices=("write", "read", "health-denied", "deny", "shell"))
    parser.add_argument("source")
    parser.add_argument("whitelist", nargs="?", default="", help="liste blanche Garmin (read)")
    parser.add_argument("--deny-health", action="store_true",
                        help="santé lue chez Open Wearables : outils santé Garmin/COROS refusés")
    args = parser.parse_args(argv)
    if args.kind == "shell":
        print("\n".join(shell_assignments(args.source, args.deny_health)))
        return 0
    if args.kind == "write":
        tools = write_tools(args.source)
    elif args.kind == "read":
        tools = read_tools(args.source, args.whitelist, args.deny_health)
    elif args.kind == "health-denied":
        tools = health_denied_tools(args.source, args.deny_health)
    else:
        tools = deny_tools(args.source, args.deny_health)
    for tool in tools:
        print(tool)
    return 0


if __name__ == "__main__":
    sys.exit(main())
