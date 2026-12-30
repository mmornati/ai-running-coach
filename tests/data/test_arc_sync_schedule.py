"""Palier D — `scripts/arc_sync_schedule.py` : la synchronisation planifiée par le service du chat."""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import arc_sync_schedule as S  # noqa: E402


def at(clock: str) -> datetime:
    return datetime.fromisoformat(f"2026-12-30T{clock}:00")


class DueTests(unittest.TestCase):
    def test_surveillance(self):
        sync = {"mode": "watch", "watch_interval_min": 15}
        self.assertEqual(S.due(sync, None, at("08:00")), "watch")
        self.assertEqual(S.due(sync, at("08:00"), at("08:14")), "")
        self.assertEqual(S.due(sync, at("08:00"), at("08:15")), "watch")
        self.assertEqual(S.due({**sync, "watch_interval_min": "x"}, at("08:00"), at("08:15")), "watch")

    def test_heures_fixes(self):
        sync = {"mode": "schedule", "times": ["07:15", "faux", "25:00"]}
        self.assertEqual(S.due(sync, None, at("07:15")), "")
        self.assertEqual(S.due(sync, at("07:14"), at("07:15")), "sync")
        self.assertEqual(S.due(sync, at("07:15"), at("07:16")), "")      # une seule fois
        self.assertEqual(S.due({"mode": "schedule", "times": []}, at("07:14"), at("07:15")), "")
        self.assertEqual(S.due({}, at("14:14"), at("14:15")), "sync")

    def test_inactif_par_defaut(self):
        self.assertFalse(S.enabled({}))
        self.assertFalse(S.enabled({"ARC_SYNC_SCHEDULER": "0"}))
        self.assertTrue(S.enabled({"ARC_SYNC_SCHEDULER": "1"}))


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)
        self.lines: list = []
        self.scheduler = S.Scheduler(self.ws, self.lines.append)

    def test_configuration_relue_et_panne_journalisee_une_fois(self):
        runs = []
        with mock.patch.object(S, "load_config", return_value={"sync": {"mode": "watch"}}), \
                mock.patch.object(self.scheduler, "run", side_effect=lambda what: runs.append(what) or 2):
            for clock in ("08:00", "08:05", "08:15", "08:30"):
                self.scheduler.tick(at(clock))
        self.assertEqual(runs, ["watch"] * 3)
        self.assertEqual(len(self.lines), 1, self.lines)

    def test_arret_du_service_arrete_aussi_les_petits_enfants(self):
        """Le moteur LLM est un petit-enfant du planificateur : il ne doit pas survivre au service."""
        engine = self.ws / "moteur"
        (engine / "scripts").mkdir(parents=True)
        (engine / "scripts/daily-sync.sh").write_text(
            'sleep 60 &\necho $! > "$ARC_WORKSPACE/pid.tmp"\nmv "$ARC_WORKSPACE/pid.tmp" "$ARC_WORKSPACE/pid"\nwait\n')
        with mock.patch.object(S, "ENGINE", engine):
            thread = threading.Thread(target=self.scheduler.run, args=("sync",))
            thread.start()
            deadline = time.monotonic() + 20
            while not (self.ws / "pid").exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            child = int((self.ws / "pid").read_text())
            self.scheduler.stop.set()
            thread.join(20)
        self.assertFalse(thread.is_alive())
        for _ in range(100):
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                return
            time.sleep(0.05)
        self.fail("le processus lancé par la synchronisation tourne encore")


if __name__ == "__main__":
    unittest.main()
