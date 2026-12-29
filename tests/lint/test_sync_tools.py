"""Palier B — `scripts/arc_sync_tools.py`, source unique des outils refusés en headless.

`daily-sync.sh` relit la sortie `shell` avec `eval` et `install.sh` appelle `write` /
`health-denied` : les deux doivent voir exactement les listes du module.
"""

from __future__ import annotations

import contextlib
import fnmatch
import io
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
SCRIPT = REPO / "scripts/arc_sync_tools.py"
sys.path.insert(0, str(REPO / "scripts"))

import arc_sync_tools  # noqa: E402


def _shell_vars(*args: str) -> dict:
    """Variables obtenues par bash après `eval` de la sortie `shell`, comme dans daily-sync.sh."""
    names = ("SYNC_GARMIN_WRITE_PREFIXES", "SYNC_WRITE_TOOLS", "SYNC_READ_TOOLS", "SYNC_HEALTH_DENIED_TOOLS",
             "SYNC_DENY_TOOLS", "SYNC_GARMIN_WRITE_TOOLS", "SYNC_INTERVALS_WRITE_TOOLS", "SYNC_STRAVA_WRITE_TOOLS",
             "SYNC_COROS_WRITE_TOOLS")
    script = 'set -euo pipefail; eval "$(python3 "$0" shell "$@")"; ' + "; ".join(
        f'printf "%s\\t%s\\n" {n} "${n}"' for n in names)
    out = subprocess.run(["bash", "-c", script, str(SCRIPT), *args],
                         capture_output=True, text=True, check=True).stdout
    return {name: value.split() for name, _, value in (line.partition("\t") for line in out.splitlines())}


class SyncToolsShellTest(unittest.TestCase):
    def test_shell_output_matches_the_module_for_every_source(self):
        for source in ("garmin", "intervals", "strava", "coros"):
            for deny in (False, True):
                with self.subTest(source=source, deny_health=deny):
                    got = _shell_vars(source, *(["--deny-health"] if deny else []))
                    self.assertEqual(got["SYNC_WRITE_TOOLS"], arc_sync_tools.write_tools(source))
                    self.assertEqual(got["SYNC_DENY_TOOLS"], arc_sync_tools.deny_tools(source, deny))
                    self.assertEqual(got["SYNC_HEALTH_DENIED_TOOLS"],
                                     arc_sync_tools.health_denied_tools(source, deny))
                    self.assertEqual(got["SYNC_GARMIN_WRITE_PREFIXES"],
                                     list(arc_sync_tools.GARMIN_WRITE_PREFIXES))
                    self.assertEqual(got["SYNC_READ_TOOLS"],
                                     arc_sync_tools.read_tools(source, deny_health=deny))
                    for kind in ("garmin", "intervals", "strava", "coros"):
                        self.assertEqual(got[f"SYNC_{kind.upper()}_WRITE_TOOLS"],
                                         arc_sync_tools.write_tools(kind))

    def test_health_is_denied_only_for_garmin_or_coros_with_open_wearables(self):
        self.assertEqual(arc_sync_tools.health_denied_tools("garmin", False), [])
        self.assertEqual(arc_sync_tools.health_denied_tools("coros", False), [])
        self.assertEqual(arc_sync_tools.health_denied_tools("intervals", True), [])
        self.assertEqual(arc_sync_tools.health_denied_tools("strava", True), [])
        self.assertIn("get_hrv_data", arc_sync_tools.health_denied_tools("garmin", True))
        self.assertIn("querySleepHrv", arc_sync_tools.health_denied_tools("coros", True))

    def test_coros_read_tools_drop_denied_health(self):
        reads = arc_sync_tools.read_tools("coros")
        self.assertIn("querySleepHrv", reads)
        filtered = arc_sync_tools.read_tools("coros", deny_health=True)
        self.assertNotIn("querySleepHrv", filtered)
        self.assertIn("querySportRecords", filtered)
        self.assertFalse(set(filtered) & set(arc_sync_tools.COROS_HEALTH_TOOLS))

    def test_coros_writes_are_never_readable(self):
        self.assertFalse(set(arc_sync_tools.COROS_WRITE_TOOLS) & set(arc_sync_tools.COROS_READ_TOOLS))

    def test_intervals_writes_cover_pinned_and_legacy_names(self):
        writes = arc_sync_tools.write_tools("intervals")
        self.assertIn("icu_create_event", writes)
        self.assertIn("create_event", writes)
        self.assertIn("duplicate_event", writes)
        self.assertFalse(set(writes) & set(arc_sync_tools.read_tools("intervals")))

    def test_unknown_source_has_no_tools(self):
        got = _shell_vars("inconnue", "--deny-health")
        for name in ("SYNC_WRITE_TOOLS", "SYNC_READ_TOOLS", "SYNC_HEALTH_DENIED_TOOLS", "SYNC_DENY_TOOLS"):
            self.assertEqual(got[name], [], name)
        # Les écritures nommées de chaque serveur restent posées (OpenCode les refuse toutes).
        self.assertEqual(got["SYNC_GARMIN_WRITE_TOOLS"], arc_sync_tools.write_tools("garmin"))

    def test_garmin_read_tools_drop_writes_and_denied_health(self):
        whitelist = "get_activities,schedule_workouts,remove_gear_from_activity,get_hrv_data"
        self.assertEqual(arc_sync_tools.read_tools("garmin", whitelist), ["get_activities", "get_hrv_data"])
        self.assertEqual(arc_sync_tools.read_tools("garmin", whitelist, deny_health=True), ["get_activities"])

    def test_every_named_garmin_write_carries_a_write_prefix(self):
        """Les refus par préfixe (Gemini, OpenCode) couvrent au moins les refus nommés."""
        for tool in arc_sync_tools.GARMIN_WRITE_TOOLS:
            self.assertTrue(tool.startswith(arc_sync_tools.GARMIN_WRITE_PREFIXES), tool)


def _cli(*args: str) -> list:
    """Sortie de `main()` en process (un outil par ligne), comme install.sh la lit."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = arc_sync_tools.main(list(args))
    assert rc == 0
    return buf.getvalue().split()


class SyncToolsCliTest(unittest.TestCase):
    """Sous-commandes appelées par install.sh (write, health-denied) et par les tests (read, deny)."""

    def test_each_kind_prints_the_module_list(self):
        for source in ("garmin", "intervals", "strava", "coros", "inconnue"):
            with self.subTest(source=source):
                self.assertEqual(_cli("write", source), arc_sync_tools.write_tools(source))
                self.assertEqual(_cli("deny", source, "--deny-health"),
                                 arc_sync_tools.deny_tools(source, True))
                self.assertEqual(_cli("health-denied", source, "--deny-health"),
                                 arc_sync_tools.health_denied_tools(source, True))
                self.assertEqual(_cli("health-denied", source), [])

    def test_read_takes_the_garmin_whitelist_as_positional_argument(self):
        self.assertEqual(_cli("read", "garmin", "get_activities,add_weigh_in,get_sleep_data", "--deny-health"),
                         ["get_activities"])
        self.assertEqual(_cli("read", "strava"), list(arc_sync_tools.STRAVA_READ_TOOLS))

    def test_shell_in_process_matches_the_module(self):
        lines = _cli("shell", "garmin", "--deny-health")
        self.assertIn("SYNC_HEALTH_DENIED_TOOLS='" + " ".join(arc_sync_tools.GARMIN_HEALTH_TOOLS[:1]),
                      " ".join(lines))
        self.assertEqual(arc_sync_tools.read_tools("inconnue", "get_activities", True), [])

    def test_shell_lines_are_bash_assignments(self):
        lines = subprocess.run([sys.executable, str(SCRIPT), "shell", "coros", "--deny-health"],
                               capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertTrue(all("=" in line and line.split("=", 1)[0].startswith("SYNC_") for line in lines))

    def test_unknown_kind_is_refused(self):
        proc = subprocess.run([sys.executable, str(SCRIPT), "erase", "garmin"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)


class SyncPythonCommandsTest(unittest.TestCase):
    """Commandes Python du moteur permises au modèle pendant la synchronisation non surveillée."""

    SKILLS = ("skills/garmin-daily-sync/SKILL.md", "skills/garmin-sync-efficiency/SKILL.md")
    # Citées dans ces skills pour dire « jamais ici » ou « dans un terminal ».
    NOT_FOR_THE_RUN = ("scripts/arc_coros_auth.py", "scripts/…")

    @staticmethod
    def _allowed(command: str) -> bool:
        for rule in arc_sync_tools.python_allow_rules():
            pattern = rule[len("Bash("):-1]
            if fnmatch.fnmatchcase(command, pattern) or (pattern.endswith(" *") and command == pattern[:-2]):
                return True
        return False

    def test_every_command_cited_by_the_sync_skills_is_allowed(self):
        cited = set()
        for rel in self.SKILLS:
            text = re.sub(r"\s*\n[ \t]*(?:>[ \t]*)?", " ", (REPO / rel).read_text(encoding="utf-8"))
            cited |= set(re.findall(r"`(python3 (?:scripts|skills)/[^`]+)`", text))
        cited = {c for c in cited if not c.split()[1].startswith(self.NOT_FOR_THE_RUN)}
        self.assertGreater(len(cited), 12)
        self.assertEqual([c for c in sorted(cited) if not self._allowed(c)], [])

    def test_verdict_and_cycle_commands_are_allowed(self):
        for command in ("python3 scripts/arc_index.py", "python3 scripts/arc_index.py hrv-baseline",
                        "python3 scripts/arc_index.py sleep-debt", "python3 scripts/arc_guardrails.py injury-risk",
                        "python3 scripts/arc_cycle.py mode"):
            self.assertTrue(self._allowed(command), command)

    def test_dangerous_commands_are_not_allowed(self):
        for command in ("python3 -c 'x'", "python3 activities/x.py", "python3 scripts/../activities/x.py",
                        "python3 scripts/arc_engine_update.py --workspace . --sync -- sh",
                        "python3 scripts/arc_notify.py send x", "python3 scripts/arc_llm_sync.py openai",
                        "python3 scripts/arc_serve.py", "python3 scripts/arc_index.pyx",
                        "python3 scripts/arc_index.py --db x", "python3 scripts/arc_index.py gear-career",
                        "python3 scripts/arc_index.py plan-skeleton --write"):
            self.assertFalse(self._allowed(command), command)

    def test_every_engine_script_is_either_allowed_or_denied(self):
        allowed = {script for script, _ in arc_sync_tools.SYNC_PYTHON_COMMANDS}
        denied = {r[len("Bash(python3 "):-2] for r in arc_sync_tools.python_deny_rules()}
        scripts = {p.relative_to(REPO).as_posix() for pattern in ("scripts/*.py", "skills/*/scripts/*.py")
                   for p in REPO.glob(pattern)}
        self.assertLessEqual(allowed, scripts, "script permis introuvable")
        self.assertEqual(allowed | denied, scripts)
        self.assertFalse(allowed & denied)

    def test_rules_hold_in_a_comma_separated_list(self):
        for rule in (arc_sync_tools.python_allow_rules() + arc_sync_tools.python_deny_rules()
                     + arc_sync_tools.python_command_prefixes()):
            self.assertNotIn(",", rule)


if __name__ == "__main__":
    unittest.main()
