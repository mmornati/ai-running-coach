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
                         [("mcp:garmin.schedule_week", "deny"), ("fs.read", "deny")])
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
        self.assertEqual(policy.decide("fs.read", {"path": GEAR}), "deny")

    def test_le_fichier_du_materiel_se_relit_avant_d_etre_remplace(self):
        """Crush refuse d'écraser un fichier existant qu'il n'a pas relu : sans la lecture, l'instantané
        du matériel reste figé dès le deuxième passage."""
        (self.ws / ".arc/chat").mkdir(parents=True, exist_ok=True)
        gear, secret = self.ws / GEAR, self.ws / ".arc/chat/x.json"
        gear.write_text("[]", encoding="utf-8")
        secret.write_text("{}", encoding="utf-8")
        out = self.sync({"tool": "view", "input": {"file_path": str(gear), "limit": 5}},
                        {"tool": "write", "input": {"file_path": str(gear), "content": "[1]"}}, {"text": "Fini."})
        self.assertEqual(out["refused"], [])
        decide = R.sync_policy(self.ws)[1]
        for path in (".arc/chat/x.json", ".arc/garmin_gear.json", ".arc/coach.db", ".arc", ".env"):
            self.assertEqual(decide("fs.read", {"path": path}), "deny", path)
        gear.unlink()
        gear.symlink_to(secret)
        self.assertEqual(decide("fs.read", {"path": GEAR}), "deny")

    def test_droits_reduits_a_ceux_de_la_sync(self):
        """Permis au chat, refusé ici : personne ne regarde."""
        decide = R.sync_policy(self.ws)[1]
        chat = R.Policy.load(REPO, self.ws)
        shell = lambda c: ("shell", {"command": "python3 scripts/" + c})  # noqa: E731
        for tool, inp in (shell("arc_vanoor.py"), shell("coach_doctor.py"), shell("arc_index.py --rebuild"),
                          shell("arc_index.py splits && python3 scripts/arc_vanoor.py"),
                          ("mcp:garmin.download_activity_file", {}), ("mcp:garmin.download_workout", {}),
                          ("web.fetch", {"url": "https://wttr.in/Lille?format=j1"})):
            self.assertEqual(chat.decide(tool, inp), "allow", (tool, inp))
            self.assertEqual(decide(tool, inp), "deny", (tool, inp))
        self.assertEqual(decide("web.search", {"query": "x"}), "deny")
        for tool, inp in (shell("arc_index.py"), shell("arc_index.py gear --activities 1"),
                          shell("arc_guardrails.py day-advice --date 2026-12-30"), ("mcp:garmin.get_sleep_data", {}),
                          ("fs.write", {"path": "medical/2026-12-30_health.md"})):
            self.assertEqual(decide(tool, inp), "allow", (tool, inp))

    def test_aucun_depot_git_imbrique(self):
        """`git status` exécuterait la configuration d'un dépôt écrit dans les données. Vaut aussi pour le chat."""
        for decide in (R.sync_policy(self.ws)[1], R.Policy.load(REPO, self.ws).decide):
            for path in ("activities/x/.git/config", "planning/.GIT/HEAD", "planning/x/.git", "planning/.g\u200cit/config",
                         "planning/.gitmodules", "planning/x/.gitattributes"):
                self.assertEqual(decide("fs.write", {"path": path, "content": "x"}), "deny", path)
            self.assertEqual(decide("fs.write", {"path": "planning/x/git.md", "content": "x"}), "allow")
        self.assertFalse(R.Policy.load(REPO, self.ws)._shell_value("planning/x/.git/config", "write"))

    def test_controle_des_depots_imbriques_avant_git(self):
        from coach_config import nested_git
        self.assertEqual(nested_git(self.ws), "")
        for name in (".git", ".GIT", ".g\u200cit"):
            path = self.ws / "activities/x" / name
            path.mkdir(parents=True)
            self.assertEqual(nested_git(self.ws), f"activities/x/{name}")
            path.rmdir()
        if os.getuid():                                    # root lit tout
            closed = self.ws / "activities/x"
            closed.chmod(0)
            self.addCleanup(closed.chmod, 0o700)
            with self.assertRaises(OSError):
                nested_git(self.ws)

    def test_une_seule_source_de_sante(self):
        (self.ws / "config").mkdir()
        (self.ws / "config/workspace.user.toml").write_text(
            '[health]\nsource = "openwearables"\n[health.openwearables]\nprovider = "oura"\n', encoding="utf-8")
        decide = R.sync_policy(self.ws)[1]
        self.assertEqual(decide("mcp:garmin.get_sleep_data", {}), "deny")
        self.assertEqual(decide("mcp:garmin.get_activities", {}), "allow")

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
