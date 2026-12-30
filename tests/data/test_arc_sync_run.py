"""Palier D — `scripts/arc_sync_run.py` : la sync par la couche du chat, sans personne pour approuver.

Même faux Crush que `test_arc_chat_crush.py` : outil -> hook -> politique est exécuté en entier.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest

from tests.data.test_arc_chat_crush import FAKE, REPO, SCHEDULE, CrushTestCase

import arc_sync_run as R  # noqa: E402  (scripts/ ajouté au chemin par test_arc_chat_crush)

GEAR = ".arc/get_gear_response.json"


class SyncRunTests(CrushTestCase):
    def setUp(self):
        super().setUp()
        self.config = {"backend": "crush", "model": "local/m", "base_url": "http://127.0.0.1:9/v1",
                       "api_key_env": "", "crush_bin": str(FAKE)}
        self.addCleanup(os.environ.pop, "ARC_LLM_SANDBOX", None)

    def sync(self, *steps) -> dict:
        (self.dir / "scenario.json").write_text(json.dumps({"go": list(steps)}), encoding="utf-8")
        return R.run(self.ws, self.config, "go")

    def test_ce_qui_demande_un_accord_est_refuse(self):
        out = self.sync(SCHEDULE, {"tool": "view", "input": {"file_path": ".env"}}, {"text": "Fini."})
        self.assertEqual([(r["tool"], r["verdict"]) for r in out["refused"]],
                         [("mcp:garmin.schedule_week", "ask"), ("fs.read", "deny")])
        self.assertTrue(out["ok"], out)
        self.assertEqual((out["result"], out["tools"]), ("Fini.", 2))

    def test_seul_le_fichier_prevu_de_arc_est_ouvert(self):
        write = {"tool": "write", "input": {"file_path": GEAR, "content": "[]"}}
        read = {"tool": "bash", "input": {
            "command": f"python3 scripts/arc_index.py garmin-gear-status --garmin-gear-json {GEAR}"}}
        other = {"tool": "write", "input": {"file_path": ".arc/chat/x.json", "content": "[]"}}
        out = self.sync(write, read, other, {"text": "Fini."})
        self.assertEqual([r["tool"] for r in out["refused"]], ["fs.write"])
        self.assertIn(".arc/chat/x.json", out["refused"][0]["input"])

    def test_le_chat_garde_ce_fichier_ferme(self):
        policy = R.Policy.load(REPO, self.ws)
        self.assertEqual(policy.decide("fs.write", {"path": GEAR}), "deny")

    def test_dossier_separe_du_chat(self):
        self.sync({"text": "Fini."})
        self.assertTrue((self.ws / ".arc/sync/crush").is_dir())
        self.assertFalse((self.ws / ".arc/chat/crush").exists())

    def test_sans_reponse_finale_c_est_un_echec(self):
        self.assertFalse(self.sync()["ok"])

    def test_ligne_de_commande(self):
        env = {**os.environ, "PATH": "/usr/bin:/bin"}
        done = subprocess.run([sys.executable, str(REPO / "scripts/arc_sync_run.py"), "--workspace", str(self.ws),
                               "--model", "local/m", "--base-url", "http://127.0.0.1:9/v1"],
                              input="go", capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(done.returncode, 1)
        self.assertIn("crush", json.loads(done.stdout)["error"].lower())


if __name__ == "__main__":
    unittest.main()
