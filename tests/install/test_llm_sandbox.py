"""Palier A — refus sous `ARC_LLM_SANDBOX` (posé par daily-sync.sh sur la seule commande du runner).

Seconde barrière derrière la liste de commandes de `scripts/arc_sync_tools.py` : elle vit dans chaque
script, donc vaut pour tous les exécuteurs et toutes les écritures du chemin.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


class SandboxCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.ws = self.root / "ws"
        for name in ("activities", "planning", "config"):
            (self.ws / name).mkdir(parents=True)
        (self.root / "home").mkdir()

    def run_script(self, rel: str, *args, sandbox: bool = True, stdin: str = "", **env):
        full = {**os.environ, "HOME": str(self.root / "home"), "ARC_WORKSPACE": str(self.ws),
                "ARC_LOCK_WORKSPACE": "1", "ARC_HEADLESS": "1", **env}
        full.pop("ARC_LLM_SANDBOX", None)
        if sandbox:
            full["ARC_LLM_SANDBOX"] = "1"
        return subprocess.run([sys.executable, str(REPO / rel), *map(str, args)], cwd=self.ws, env=full,
                              input=stdin, capture_output=True, text=True, timeout=60)

    def assertRefused(self, proc):
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("ARC_LLM_SANDBOX", proc.stderr)

    def assertOutputRefused(self, proc, target: Path):
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("dossiers de données", proc.stderr)
        self.assertFalse(target.exists())


class TestDangerousActions(SandboxCase):
    def test_engine_update_never_runs_a_command(self):
        marker = self.ws / "ran"
        args = ("scripts/arc_engine_update.py", "--workspace", self.ws, "--sync", "--", "/usr/bin/touch", marker)
        self.assertRefused(self.run_script(*args))
        self.assertFalse(marker.exists())
        self.assertEqual(self.run_script(*args, sandbox=False).returncode, 0)
        self.assertTrue(marker.exists())

    def test_notify_send_and_setup(self):
        self.assertRefused(self.run_script("scripts/arc_notify.py", "send", "bonjour"))
        self.assertRefused(self.run_script("scripts/arc_notify.py", "setup", "--url", "https://x.test", "--topic", "t",
                                           "--no-test"))
        self.assertFalse((self.ws / "config/workspace.user.toml").exists())

    def test_notify_still_works_for_daily_sync_itself(self):
        (self.ws / "config/workspace.user.toml").write_text('[notifications]\nprovider = "none"\n')
        proc = self.run_script("scripts/arc_notify.py", "send", "bonjour", sandbox=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_llm_sync_only_reads(self):
        config = self.ws / "config/workspace.user.toml"
        change = ("scripts/arc_llm_sync.py", "claude-subscription", "--model", "claude-haiku-5-5")
        self.assertRefused(self.run_script(*change))
        self.assertRefused(self.run_script("scripts/arc_llm.py", "sync", *change[1:]))
        self.assertFalse(config.exists())
        self.assertEqual(self.run_script("scripts/arc_llm_sync.py").returncode, 0)
        self.assertEqual(self.run_script(*change, "--dry-run").returncode, 0)
        self.assertFalse(config.exists())

    def test_serve(self):
        self.assertRefused(self.run_script("scripts/arc_serve.py", "--port", "0"))

    def test_download_fit_interpreter(self):
        self.assertRefused(self.run_script("skills/fit-download/scripts/download_fit.py", "1", "--source", "garmin",
                                           "--python", "/bin/sh"))

    def test_mywhoosh_writes(self):
        script = "skills/mywhoosh-route/scripts/mywhoosh_route.py"
        self.assertRefused(self.run_script(script, "--token-file", self.root / "t", "fetch"))
        self.assertRefused(self.run_script(script, "schedule", "--route-id", "1", "--date", "2026-01-01",
                                           "--duration-min", "30", "--yes", "--allow-non-tty"))


class TestOutputPaths(SandboxCase):
    def test_every_output_option_is_confined(self):
        out = self.root / "dehors"
        gpx = self.ws / "planning/x.gpx"
        cases = [
            ("scripts/arc_log.py", "--output", out),
            ("scripts/arc_index.py", "--db", out),
            ("scripts/arc_guardrails.py", "injury-risk", "--db", out),
            ("skills/fit-download/scripts/download_fit.py", "s1", "--source", "strava", "--output-dir", out),
        ]
        cases += [("skills/gpx-analysis/scripts/analyze_gpx.py", "--gpx", gpx, opt, out) for opt in ("--output", "--json")]
        cases += [("skills/course-comparison/scripts/compare_course.py", "--lieu", "x", "--ref", "2026-01-01", opt, out)
                  for opt in ("--output", "--json")]
        cases += [("skills/session-parts-analyzer/scripts/analyze_session_parts.py", "--activity-json", gpx, "--part",
                   "stride", opt, out) for opt in ("--output", "--json")]
        for case in cases:
            with self.subTest(case=case[0], option=case[-2]):
                self.assertOutputRefused(self.run_script(*case, stdin="{}"), out)

    def test_config_folder_and_symlink_are_outside(self):
        target = self.ws / "config/workspace.user.toml"
        self.assertOutputRefused(self.run_script("scripts/arc_log.py", "--output", target, stdin="{}"), target)
        (self.ws / "planning/lien").symlink_to(self.root)
        self.assertOutputRefused(self.run_script("scripts/arc_log.py", "--output", "planning/lien/x", stdin="{}"),
                                 self.root / "x")

    def test_foreign_sqlite_base_is_not_emptied(self):
        """`--db` vide une base d'un autre schéma : celle du chat, ou d'un autre programme."""
        base = self.ws / ".arc/chat/chat.db"
        base.parent.mkdir(parents=True)
        with sqlite3.connect(base) as conn:
            conn.execute("CREATE TABLE messages (t TEXT)")
        conn.close()
        self.assertNotEqual(self.run_script("scripts/arc_index.py", "--db", base).returncode, 0)
        conn = sqlite3.connect(base)
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("SELECT name FROM sqlite_master").fetchall(), [("messages",)])

    def test_data_folders_and_default_index_stay_writable(self):
        self.assertEqual(self.run_script("scripts/arc_index.py").returncode, 0)
        self.assertTrue((self.ws / ".arc/coach.db").is_file())
        self.assertEqual(self.run_script("scripts/arc_index.py", "--db", ".arc/coach.db").returncode, 0)
        self.assertEqual(self.run_script("scripts/arc_index.py", "--db", "planning/x.db").returncode, 0)

    def test_data_folder_that_is_itself_a_link_stays_writable(self):
        real = self.root / "nuage"
        real.mkdir()
        (self.ws / "gear").symlink_to(real)
        self.assertEqual(self.run_script("scripts/arc_index.py", "--db", "gear/x.db").returncode, 0)

    def test_no_restriction_outside_the_sandbox(self):
        out = self.root / "dehors.db"
        self.assertEqual(self.run_script("scripts/arc_index.py", "--db", out, sandbox=False).returncode, 0)
        self.assertTrue(out.exists())


if __name__ == "__main__":
    unittest.main()
