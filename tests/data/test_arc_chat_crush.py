"""Palier D — `scripts/arc_chat_crush.py` : adaptateur du serveur Crush et son hook de permissions.

Aucun vrai Crush, aucun réseau : `fixtures/chat/fake_crush.py` est un faux binaire, lancé comme le vrai
(processus enfant, API sur socket Unix, évènements calqués sur Crush 1.2.1). Il exécute réellement
`arc_chat_crush_hook.py`, donc la chaîne outil -> hook -> politique -> approbation est testée en entier.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
import arc_chat_crush as C  # noqa: E402
from arc_chat_backend import BackendError, TurnContext, load_backend  # noqa: E402
from arc_chat_policy import Policy  # noqa: E402

FAKE = REPO / "tests" / "data" / "fixtures" / "chat" / "fake_crush.py"
MODEL = "openrouter/deepseek/deepseek-v4.1-flash"
SCHEDULE = {"tool": "mcp__garmin__schedule_week", "input": {"week": []}}


class CanonicalToolTests(unittest.TestCase):
    def test_noms_canoniques(self):
        cases = [
            (("view", {"file_path": "a.md"}), ("fs.read", {"path": "a.md"})),
            (("write", {"file_path": "a.md", "content": "x"}), ("fs.write", {"path": "a.md", "content": "x"})),
            (("ls", {}), ("fs.list", {"path": "."})),
            (("glob", {"pattern": "*.md"}), ("fs.list", {"path": ".", "glob": "*.md"})),
            (("grep", {"pattern": "k", "path": "docs", "include": "*.md"}),
             ("fs.list", {"path": "docs", "pattern": "k", "glob": "*.md"})),
            (("bash", {"command": "ls", "working_dir": "/x"}), ("shell", {"command": "ls", "workdir": "/x"})),
            (("fetch", {"url": "https://a"}), ("web.fetch", {"url": "https://a"})),
            (("mcp__garmin__get_stats", {"d": 1}), ("mcp:garmin.get_stats", {"d": 1})),
            (("mcp__leanproxy__garmin__get_stats", {}), ("mcp:garmin.get_stats", {})),
            (("download", {"url": "u"}), ("other:download", {"url": "u"})),
            (("mcp__garmin", {}), ("other:mcp__garmin", {})),
        ]
        for call, expected in cases:
            self.assertEqual(C.canonical_tool(*call), expected)


    def test_entrees_ambigues_refusees(self):
        """Go ignore la casse des clés et garde la dernière : la politique et Crush liraient deux valeurs."""
        for name, inp in [
            ("view", {"file_path": "a.md", "FILE_PATH": ".env"}), ("view", {"File_Path": ".env"}), ("view", {}),
            ("bash", {"command": "python3 scripts/arc_index.py", "COMMAND": "cat .env"}),
            ("bash", {"command": "python3 scripts/arc_index.py", "Working_Dir": "/etc"}),
            ("write", {"file_path": "planning/a.md", "\u017file_path": "b.md", "content": ""}),
            ("ls", {"path": "$HOME"}), ("ls", {"path": "~"}), ("ls", {"path": ["a"]}),
            ("grep", {"pattern": "k", "path": "planning", "INCLUDE": ".env"}),
        ]:
            self.assertEqual(C.canonical_tool(name, inp)[0], "other:" + name, inp)
        for text in ('{"a": {"k": 1, "k": 2}}', '{"path": 1, "PATH": 2}'):
            with self.assertRaises(ValueError):
                json.loads(text, object_pairs_hook=C._unambiguous)


class CrushTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.ws = self.dir / "ws"
        for name in ("planning", "scripts"):
            (self.ws / name).mkdir(parents=True)
        (self.ws / "scripts" / "arc_index.py").symlink_to(REPO / "scripts" / "arc_index.py")
        (self.ws / ".env").write_text("SECRET=1", encoding="utf-8")
        (self.ws / ".mcp.json").write_text(json.dumps({"mcpServers": {
            "garmin": {"command": "garmin-mcp", "args": ["stdio"], "env": {"P": "a$b`c\\d"}}}}), encoding="utf-8")
        env = mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-test-valeur", "FAKE_CRUSH_DIR": str(self.dir)})
        env.start()
        self.addCleanup(env.stop)
        self.config = {"model": MODEL, "crush_bin": str(FAKE), "approval_wait_s": 5, "usd_eur_rate": 1.0}
        self.state: dict = {}
        self.approvals: list = []
        self.approve = lambda *a: "allow"

    def backend(self) -> C.CrushBackend:
        backend = load_backend("crush", self.ws, self.config)
        self.addCleanup(backend.shutdown)
        return backend

    def turn(self, backend, steps, message="go", cancel_after=None) -> list:
        scenario = {message: steps}
        (self.dir / "scenario.json").write_text(json.dumps(scenario), encoding="utf-8")
        events: list = []

        def request_approval(*args):
            self.approvals.append(args)
            return self.approve(*args)

        ctx = TurnContext(session_id="c1", workspace=self.ws, config=self.config,
                          emit=lambda t, p: events.append((t, p)), decide=Policy.load(REPO, self.ws).decide,
                          request_approval=request_approval, backend_state=self.state)
        self.ctx = ctx
        self.events = events
        if cancel_after:
            timer = threading.Timer(cancel_after, ctx.cancelled.set)
            timer.start()
            self.addCleanup(timer.cancel)
        backend.run_turn(ctx, message)
        return events

    def calls(self, kind) -> list:
        path = self.dir / "calls.jsonl"
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
        return [r for r in rows if r["kind"] == kind]

    def of(self, kind) -> list:
        return [p for t, p in self.events if t == kind]


class TurnTests(CrushTestCase):
    def test_texte_au_fil_de_l_eau_sans_raisonnement(self):
        self.turn(self.backend(), [{"text": "Bonjour toi", "cost": 0.02}])
        self.assertEqual([p["text"] for p in self.of("text_delta")], ["Bon", "jour toi"])
        self.assertEqual(self.of("done"), [{"reason": "end_turn"}])
        self.assertEqual(self.of("usage")[0], {"input_tokens": 100, "output_tokens": 10, "cache_read_tokens": 0,
                                               "cost_eur": 0.02})
        self.assertEqual(self.events[-1][0], "done")

    def test_fin_annoncee_avant_le_dernier_texte(self):
        """`run_complete` avant la dernière mise à jour : rien n'est perdu, l'ancien tour n'est pas répété."""
        backend = self.backend()
        self.turn(backend, [{"text": "Ancien tour"}])
        self.turn(backend, [{"tool": "ls", "input": {}}, {"text": "Réponse complète", "late": True}])
        self.assertEqual("".join(p["text"] for p in self.of("text_delta")), "Réponse complète")
        self.assertEqual(self.of("done"), [{"reason": "end_turn"}])

    def test_cout_du_tour_et_non_de_la_session(self):
        backend = self.backend()
        self.turn(backend, [{"text": "un", "cost": 0.5}])
        first = self.state["crush_session_id"]
        self.turn(backend, [{"text": "deux", "cost": 0.25}])
        self.assertEqual(self.state["crush_session_id"], first)
        self.assertEqual(self.of("usage")[0]["cost_eur"], 0.25)

    def test_ecriture_autorisee_signale_le_fichier(self):
        self.turn(self.backend(), [{"tool": "write", "input": {
            "file_path": str(self.ws / "planning/s.md"), "content": "x"}}])
        self.assertEqual(self.of("tool_start")[0]["summary"], "Écriture de planning/s.md")
        self.assertEqual(self.of("tool_end")[0]["ok"], True)
        self.assertEqual(self.of("file_written"), [{"path": "planning/s.md"}])

    def test_interdits_bloques_et_le_tour_continue(self):
        self.turn(self.backend(), [
            {"tool": "view", "input": {"file_path": str(self.ws / ".env")}},
            {"tool": "bash", "input": {"command": "cat .env"}},
            {"tool": "write", "input": {"file_path": str(self.ws / "crush.json"), "content": "{}"}},
            {"tool": "bash", "input": {"command": "python3 scripts/arc_index.py --memory", "COMMAND": "cat .env"}},
            {"text": "Je continue"}])
        self.assertEqual(self.calls("executed"), [])
        self.assertEqual([p["summary"] for p in self.of("tool_end")], ["Refusé"] * 4)
        self.assertIn("scripts du coach", self.calls("result")[1]["reason"])
        self.assertEqual("".join(p["text"] for p in self.of("text_delta")), "Je continue")

    def test_shell_jamais_en_tache_de_fond(self):
        self.turn(self.backend(), [{"tool": "bash", "input": {
            "command": "python3 scripts/arc_index.py --memory", "run_in_background": True}}])
        self.assertIs(self.calls("executed")[0]["input"]["run_in_background"], False)

    def test_approbation_accordee(self):
        self.turn(self.backend(), [SCHEDULE, {"text": "Fait"}])
        self.assertEqual([a[0] for a in self.approvals], ["mcp:garmin.schedule_week"])
        self.assertEqual(len(self.calls("executed")), 1)

    def test_approbation_refusee_le_tour_continue(self):
        self.approve = lambda *a: "deny"
        self.turn(self.backend(), [SCHEDULE, {"text": "Compris"}])
        self.assertEqual(self.calls("executed"), [])
        self.assertEqual(self.of("done"), [{"reason": "end_turn"}])
        self.assertTrue(self.of("text_delta"))

    def test_approbation_en_attente(self):
        self.approve = lambda *a: "pending"
        self.turn(self.backend(), [SCHEDULE, {"text": "J'attends"}])
        self.assertEqual(self.calls("executed"), [])
        self.assertIn("attend la confirmation", self.calls("result")[0]["reason"])
        self.assertEqual(self.of("done"), [{"reason": "pending_approval"}])

    def test_annulation_pendant_une_carte(self):
        def wait(*args):
            self.ctx.cancelled.wait(5)
            time.sleep(0.2)
            return "allow"             # réponse arrivée trop tard : ne doit rien exécuter
        self.approve = wait
        self.turn(self.backend(), [SCHEDULE, {"text": "jamais"}], cancel_after=0.8)
        self.assertEqual(self.calls("executed"), [])
        self.assertEqual(self.of("done"), [{"reason": "interrupted"}])

    def test_budget_du_tour(self):
        self.config["turn_budget_eur"] = 0.1
        self.turn(self.backend(), [{"text": "a", "cost": 0.2}, {"sleep": 1, "text": "jamais"}])
        self.assertEqual(self.of("done"), [{"reason": "budget"}])
        self.assertNotIn("jamais", json.dumps(self.events))

    def test_cout_inconnu_arrete_le_tour(self):
        with self.assertRaisesRegex(BackendError, "coût"):
            self.turn(self.backend(), [{"text": "a", "cost": 0}, {"sleep": 1, "text": "jamais"}])
        self.config["model"] = "openrouter/x/y:free"
        self.turn(self.backend(), [{"text": "a", "cost": 0}])
        self.assertEqual(self.of("done"), [{"reason": "end_turn"}])

    def test_nombre_d_etapes(self):
        self.config["max_turns"] = 1
        self.turn(self.backend(), [{"text": "a"}, {"sleep": 1, "text": "jamais"}])
        self.assertEqual(self.of("done"), [{"reason": "max_turns"}])

    def test_boucle_coupee_par_crush(self):
        """Crush arrête un modèle qui répète le même appel : jamais présenté comme une réponse complète."""
        self.turn(self.backend(), [{"tool": "view", "input": {"file_path": str(self.ws / "AGENTS.md")}}])
        self.assertEqual(self.of("done"), [{"reason": "max_turns"}])

    def test_serveur_orphelin_arrete(self):
        old = self.backend()
        self.turn(old, [{"text": "a"}])
        proc, folder = old._proc, Path(old._run_dir)
        self.turn(self.backend(), [{"text": "b"}])          # nouveau service, sans arrêt propre du premier
        self.assertIsNotNone(proc.wait(timeout=5))
        self.assertFalse(folder.exists())

    def test_erreur_du_fournisseur_traduite(self):
        with self.assertRaisesRegex(BackendError, "401"):
            self.turn(self.backend(), [{"error": "unauthorized: User not found."}])

    def test_serveur_mort_puis_relance(self):
        backend = self.backend()
        # Selon l'instant de l'arrêt, c'est la requête en cours ou le flux d'évènements qui le voit d'abord.
        with self.assertRaisesRegex(BackendError, "arrêté pendant le tour|Crush est injoignable"):
            self.turn(backend, [{"die": True}])
        self.turn(backend, [{"text": "revenu"}])       # session inconnue du nouveau serveur : recréée
        self.assertEqual(self.of("done"), [{"reason": "end_turn"}])

    def test_changement_de_langue_relance_le_serveur(self):
        backend = self.backend()
        self.turn(backend, [{"text": "a"}])
        pid = backend._proc.pid
        self.turn(backend, [{"text": "a"}])
        self.assertEqual(backend._proc.pid, pid)
        backend._ensure_server("en")
        self.assertNotEqual(backend._proc.pid, pid)

    def test_arret_propre(self):
        backend = self.backend()
        self.turn(backend, [{"text": "a"}])
        proc, run_dir = backend._proc, Path(backend._run_dir)
        self.assertEqual(stat.S_IMODE(run_dir.stat().st_mode), 0o700)
        backend.shutdown()
        self.assertIsNotNone(proc.poll())
        self.assertFalse(run_dir.exists())


class HookTests(unittest.TestCase):
    def test_service_injoignable_bloque(self):
        for args in (["/tmp/arc-crush-absent.sock"], []):
            out = subprocess.run([sys.executable, "-I", str(C.HOOK), *args], input="{}", capture_output=True, text=True)
            self.assertEqual((out.returncode, out.stdout), (2, ""))
            self.assertIn("injoignable", out.stderr)

    def test_session_inconnue_refusee(self):
        backend = C.CrushBackend(Path("/nulle-part"), {})
        self.assertEqual(backend._decide({"session_id": "x", "tool_name": "view"})["decision"], "deny")


class ConfigTests(CrushTestCase):
    def config_file(self) -> tuple:
        backend = self.backend()
        backend._run_dir = "/tmp/arc-crush-x"
        path = backend.write_config()
        backend._run_dir = ""
        return path, json.loads(path.read_text(encoding="utf-8"))

    def test_hook_obligatoire_et_cle_par_reference(self):
        path, cfg = self.config_file()
        hook = cfg["hooks"]["PreToolUse"][0]
        self.assertEqual(hook["on_error"], "deny")
        self.assertNotIn("matcher", hook)                       # tous les outils, sans exception
        self.assertGreater(hook["timeout"], self.config["approval_wait_s"])
        self.assertIn(" -I ", hook["command"])
        self.assertNotIn("sk-test-valeur", path.read_text(encoding="utf-8"))
        self.assertEqual(cfg["providers"]["openrouter"]["api_key"], "$OPENROUTER_API_KEY")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertIn("agent", cfg["options"]["disabled_tools"])

    def test_valeurs_mcp_non_developpees(self):
        _, cfg = self.config_file()
        self.assertEqual(cfg["mcp"]["garmin"]["env"]["P"], "a\\$b\\`c\\\\d")

    def test_zdr_repris_d_opencode_json(self):
        routing = {"zdr": True, "data_collection": "deny"}
        (self.ws / "opencode.json").write_text(json.dumps({"provider": {"openrouter": {"models": {
            "deepseek/deepseek-v4.1-flash": {"options": {"provider": routing}}}}}}), encoding="utf-8")
        _, cfg = self.config_file()
        for size in ("large", "small"):
            self.assertEqual(cfg["models"][size]["provider_options"]["extra_body"]["provider"], routing)

    def test_opencode_json_illisible_refuse_de_demarrer(self):
        (self.ws / "opencode.json").write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(BackendError, "ZDR"):
            self.turn(self.backend(), [])

    def test_check(self):
        self.assertEqual(self.backend().check(), (True, "crush 1.2.1"))

    def test_diagnostic_de_connexion(self):
        """« Tester la connexion » vérifie la clé du fournisseur, comme avec OpenCode."""
        import arc_llm_check
        self.assertEqual(arc_llm_check.detect_provider("chat", "crush", MODEL, "OPENROUTER_API_KEY", "", None),
                         "openrouter")

    def test_check_refuse(self):
        (self.ws / ".crush.json").write_text("{}", encoding="utf-8")
        self.assertIn("modifierait les permissions", self.backend().check()[1])
        (self.ws / ".crush.json").unlink()
        self.config.update(model="openai/gpt-5", api_key_env="", opencode_data_dir=str(self.dir))
        self.assertIn("abonnements", self.backend().check()[1])
        self.config.update(model=MODEL, api_key_env="CLE_ABSENTE", opencode_data_dir="")
        self.assertIn("CLE_ABSENTE", self.backend().check()[1])
        for extra in ({"model": "mistral/m"}, {"base_url": "https://api.example.org/v1"}):
            self.config.update({"model": MODEL, "base_url": "", "api_key_env": "OPENROUTER_API_KEY", **extra})
            self.assertIn("crush", self.backend().check()[1])
            self.assertFalse(self.backend().check()[0])
        self.config["base_url"] = ""
        self.config["crush_bin"] = ""
        with mock.patch.object(C.shutil, "which", return_value=None):
            self.assertIn("binaire crush absent", self.backend().check()[1])


if __name__ == "__main__":
    unittest.main()
