"""Palier A — `arc_llm.py sync` : changer l'IA de la synchronisation seule, et la notification
« limite de l'abonnement Claude atteinte » de daily-sync.sh.

Verrouille :
  - seules les clés [sync] runner/model/base_url/api_key_env/opencode_data_dir changent, dans
    workspace.user.toml ; [chat], mode et commentaires de l'athlète restent intacts ;
  - refus (code 3, rien d'écrit) quand la clé visée manque dans llm.env ;
  - --dry-run n'écrit rien ; idempotence ; retour à l'abonnement ;
  - aucune valeur de clé en sortie (texte et JSON) ;
  - daily-sync.sh lance `claude -p … --output-format json --model …` et passe la clé au runner ;
  - un abonnement Claude à sa limite donne une notification dédiée, une fois par jour.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.install.test_daily_sync_resume_cap import ResumeCapSandbox
from tests.lib.local_http import ThreadingHTTPServer
from tests.lib.sandbox import Sandbox

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "arc_llm.py"
SECRET = "sk-ant-SYNC-SECRET-VALUE-0123456789"


class SyncSwitchCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="arc-llm-sync-"))
        self.ws = self.tmp / "ws"
        (self.ws / "config").mkdir(parents=True)
        (self.ws / "config/workspace.toml").write_text((REPO / "config/workspace.toml").read_text())
        self.user = self.ws / "config/workspace.user.toml"
        self.user.write_text('# mes réglages\n[sync]\nmode = "watch"  # garder\n\n'
                             '[chat]\nbackend = "opencode"\nmodel = "anthropic/claude-haiku-5-5"\n')
        self.env_file = self.tmp / "llm.env"
        self.env_file.write_text("# clés\n")
        self.env_file.chmod(0o600)

    def tearDown(self) -> None:
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_sync(self, *args: str):
        env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY",
                                                                  "OPENAI_API_KEY")}
        env.update(HOME=str(self.tmp), ARC_WORKSPACE=str(self.ws), ARC_LLM_ENV=str(self.env_file))
        return subprocess.run([sys.executable, str(SCRIPT), "sync", *args], capture_output=True, text=True,
                              env=env, timeout=30)

    def add_key(self, name: str = "ANTHROPIC_API_KEY") -> None:
        with self.env_file.open("a") as fh:
            fh.write("%s=%s\n" % (name, SECRET))

    def sync_section(self) -> dict:
        import tomllib
        return tomllib.loads(self.user.read_text()).get("sync", {})

    def test_status_without_argument(self):
        r = self.run_sync()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("abonnement Claude", r.stdout)

    def test_refuses_without_key_and_writes_nothing(self):
        before = self.user.read_text()
        r = self.run_sync("anthropic")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("ANTHROPIC_API_KEY", r.stdout)
        self.assertEqual(self.user.read_text(), before)

    def test_anthropic_switch_touches_only_sync(self):
        self.add_key()
        r = self.run_sync("anthropic")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        sync = self.sync_section()
        self.assertEqual(sync["api_key_env"], "ANTHROPIC_API_KEY")
        self.assertEqual(sync["model"], "claude-haiku-5-5")
        self.assertEqual(sync["mode"], "watch")
        text = self.user.read_text()
        self.assertIn("# mes réglages", text)
        self.assertIn('model = "anthropic/claude-haiku-5-5"', text)  # [chat] intact
        self.assertIn("abonnement → clé API", r.stdout)
        self.assertIn("sync claude-subscription", r.stdout)
        self.assertNotIn(SECRET, r.stdout + r.stderr)
        # Idempotent
        again = self.run_sync("anthropic", "--json")
        data = json.loads(again.stdout)
        self.assertEqual(data["changes"], [])
        self.assertNotIn(SECRET, again.stdout)

    def test_dry_run_writes_nothing(self):
        self.add_key()
        before = self.user.read_text()
        r = self.run_sync("anthropic", "--model", "claude-haiku-5-5", "--dry-run", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertTrue(data["dry_run"])
        self.assertIn({"key": "model", "old": "", "new": "claude-haiku-5-5"}, data["changes"])
        self.assertEqual(self.user.read_text(), before)

    def test_back_to_subscription(self):
        self.add_key()
        self.run_sync("anthropic")
        r = self.run_sync("claude-subscription")
        self.assertEqual(r.returncode, 0, r.stderr)
        sync = self.sync_section()
        self.assertEqual(sync["api_key_env"], "")
        self.assertEqual(sync["model"], "")
        self.assertIn("sync anthropic --model claude-haiku-5-5", r.stdout)

    def test_openrouter_and_usage_errors(self):
        self.add_key("OPENROUTER_API_KEY")
        r = self.run_sync("openrouter", "--model", "mistralai/mistral-small")
        self.assertEqual(r.returncode, 0, r.stderr)
        sync = self.sync_section()
        self.assertEqual((sync["runner"], sync["model"]), ("opencode", "openrouter/mistralai/mistral-small"))
        self.assertEqual(self.run_sync("openai").returncode, 2)
        self.assertEqual(self.run_sync("anthropic", "--model", "anthropic/claude-haiku-5-5").returncode, 2)
        self.assertEqual(self.run_sync("openrouter-free", "--model", "deepseek/x").returncode, 2)

    def test_openrouter_with_claude_code_as_runner(self):
        self.add_key("OPENROUTER_API_KEY")
        r = self.run_sync("openrouter", "--runner", "claude", "--model", "openrouter/deepseek/x")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        sync = self.sync_section()
        self.assertEqual((sync.get("runner", "claude"), sync["model"], sync["api_key_env"]),
                         ("claude", "deepseek/x", "OPENROUTER_API_KEY"))
        # La commande de retour affichée doit recréer ce réglage, pas celui d'OpenCode.
        self.assertIn("sync openrouter --runner claude --model deepseek/x", self.run_sync("claude-subscription").stdout)
        self.assertEqual(self.run_sync("anthropic", "--runner", "claude").returncode, 2)

    def test_openrouter_with_crush_as_runner(self):
        self.add_key("OPENROUTER_API_KEY")
        r = self.run_sync("openrouter", "--runner", "crush", "--model", "deepseek/x")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        sync = self.sync_section()
        self.assertEqual((sync["runner"], sync["model"], sync["api_key_env"]),
                         ("crush", "openrouter/deepseek/x", "OPENROUTER_API_KEY"))
        self.assertIn("sync openrouter --runner crush --model openrouter/deepseek/x",
                      self.run_sync("claude-subscription").stdout)

    # -- daily-sync.sh : Crush

    def crush_run(self, *steps, sync="", autocommit=False):
        """Un run complet : faux `crush` (vrai hook de permissions), coût en dollars converti à 0,5."""
        self.add_key("OPENROUTER_API_KEY")
        fake = REPO / "tests/data/fixtures/chat/fake_crush.py"
        self.user.write_text('[sync]\nrunner = "crush"\nmodel = "deepseek/x"\n'
                             'git_autocommit = %s\n' % str(autocommit).lower() + sync +
                             'daily_budget_eur = 0.5\n[notifications]\nprovider = "none"\n'
                             '[chat]\nusd_eur_rate = 0.5\ncrush_bin = "%s"\n' % fake)
        (self.tmp / "scenario.json").write_text(json.dumps({"*": list(steps)}))
        (self.tmp / "tok").mkdir(exist_ok=True)
        env = {k: v for k, v in os.environ.items() if k != "OPENROUTER_API_KEY"}
        env.update(HOME=str(self.tmp), ARC_WORKSPACE=str(self.ws), ARC_LLM_ENV=str(self.env_file),
                   GARMIN_TOKENS_DIR=str(self.tmp / "tok"), FAKE_CRUSH_DIR=str(self.tmp))
        r = subprocess.run(["bash", str(REPO / "scripts/daily-sync.sh")], capture_output=True, text=True,
                           env=env, timeout=60)
        self.assertNotIn(SECRET, r.stdout + r.stderr)
        return r

    def test_crush_run_counts_the_reported_cost_and_stops_at_the_cap(self):
        done = {"text": "```resume\nSéances : à jour\n```", "cost": 0.4}
        r = self.crush_run(done)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Séances : à jour", r.stdout)
        self.assertAlmostEqual(self.spent(), 0.2, places=3)
        # Reste 0,30 € : le tour s'arrête dès que ce passage les dépasse, et le suivant n'est pas lancé.
        r = self.crush_run({"tool": "ls", "input": {"path": "."}, "cost": 0.8}, {"sleep": 2, **done, "cost": 0})
        self.assertNotEqual(r.returncode, 0)
        self.assertAlmostEqual(self.spent(), 0.6, places=3)
        r = self.crush_run(done)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Budget quotidien atteint", r.stdout + r.stderr)
        self.assertAlmostEqual(self.spent(), 0.6, places=3)

    def test_crush_never_sends_another_provider_key_to_openrouter(self):
        for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
            self.add_key(name)
            r = self.crush_run({"text": "jamais"}, sync='api_key_env = "%s"\n' % name)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("sync openrouter --runner crush", r.stdout + r.stderr)
            self.assertEqual(list(self.tmp.glob("*.jsonl")), [])   # Crush jamais lancé

    def test_nested_repository_in_data_is_never_run_through_git(self):
        git = lambda *a, cwd=self.ws: subprocess.run(  # noqa: E731
            ["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *a], cwd=cwd, check=True, capture_output=True)
        git("init", "-q")
        nested = self.ws / "activities/x"
        nested.mkdir(parents=True)
        git("init", "-q", cwd=nested)
        (nested / "a.md").write_text("a")
        git("add", "a.md", cwd=nested)
        git("commit", "-qm", "x", cwd=nested)
        git("add", "activities/x")      # cas le plus favorable à l'attaque : dépôt déjà suivi
        with (nested / ".git/config").open("a") as fh:
            fh.write('[core]\n\tfsmonitor = "touch %s; false"\n' % (self.tmp / "pwned"))
        r = self.crush_run({"text": "```resume\nOK\n```"}, sync="", autocommit=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("dépôt imbriqué inattendu (activities/x/.git)", r.stdout + r.stderr)
        self.assertFalse((self.tmp / "pwned").exists())
        git("status", "--porcelain")    # témoin : sans le contrôle, la commande s'exécute bien
        self.assertTrue((self.tmp / "pwned").exists())

    def test_crush_provider_error_is_a_failed_run(self):
        r = self.crush_run({"error": "HTTP 401 invalid api key"})
        self.assertNotEqual(r.returncode, 0)
        log = next((self.ws / "logs").glob("sync-*.log")).read_text()
        self.assertIn("PROVIDER-ERREUR (openrouter)", log)

    # -- daily-sync.sh : Claude Code vers OpenRouter

    def openrouter_run(self, usages, opencode_json=None):
        """Un run complet : faux `claude` qui note son environnement, faux OpenRouter pour le coût."""
        import http.server
        import threading
        self.add_key("OPENROUTER_API_KEY")
        self.user.write_text('[sync]\nrunner = "claude"\nmodel = "deepseek/x"\napi_key_env = "OPENROUTER_API_KEY"\n'
                             'git_autocommit = false\n[notifications]\nprovider = "none"\n[chat]\nusd_eur_rate = 1.0\n')
        if opencode_json is not None:
            (self.ws / "opencode.json").write_text(opencode_json)
        (self.tmp / "tok").mkdir(exist_ok=True)
        (self.tmp / "tok/garmin_tokens.json").write_text("{}")
        replies, bearers = list(usages), []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                bearers.append(self.headers.get("Authorization"))
                usage = replies.pop(0) if replies else None
                self.send_response(200 if usage is not None else 500)
                self.end_headers()
                self.wfile.write(json.dumps({"data": {"usage": usage}}).encode())

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        fakebin = self.tmp / ".local/bin"
        fakebin.mkdir(parents=True, exist_ok=True)
        (self.tmp / "env.txt").unlink(missing_ok=True)
        body = json.dumps({"result": "```resume\nSéances : à jour\n```", "total_cost_usd": 4.49, "is_error": False})
        (fakebin / "claude").write_text("#!/bin/sh\nenv > '%s'\nprintf '%%s\\n' \"$@\" > '%s'\ncat <<'EOF'\n%s\nEOF\n"
                                        % (self.tmp / "env.txt", self.tmp / "args.txt", body))
        (fakebin / "claude").chmod(0o755)
        env = {k: v for k, v in os.environ.items() if k != "OPENROUTER_API_KEY"}
        env.update(HOME=str(self.tmp), ARC_WORKSPACE=str(self.ws), ARC_LLM_ENV=str(self.env_file),
                   GARMIN_TOKENS_DIR=str(self.tmp / "tok"), ANTHROPIC_API_KEY="cle-anthropic-heritee",
                   ARC_OPENROUTER_BASE_URL="http://127.0.0.1:%d" % server.server_port, ARC_OPENROUTER_SETTLE_S="0",
                   ARC_OPENROUTER_RETRY_S="0",
                   PATH="%s:%s" % (fakebin, os.environ["PATH"]))
        try:
            r = subprocess.run(["bash", str(REPO / "scripts/daily-sync.sh")], capture_output=True, text=True,
                               env=env, timeout=60)
        finally:
            server.shutdown()
            server.server_close()
        logs = "".join(p.read_text() for p in (self.ws / "logs").glob("sync-*.log"))
        self.assertNotIn(SECRET, r.stdout + r.stderr + logs)
        seen = self.tmp / "env.txt"
        got = dict(ln.split("=", 1) for ln in seen.read_text().splitlines() if "=" in ln) if seen.exists() else None
        return r, got, bearers

    def spent(self):
        files = list((self.ws / "logs").glob(".sync-spend-*"))
        return float(files[0].read_text()) if files else None

    def test_openrouter_run_env_privacy_and_real_cost(self):
        routing = {"zdr": True, "data_collection": "deny"}
        config = {"provider": {"openrouter": {"models": {"deepseek/x": {"options": {"provider": routing}}}}}}
        r, env, bearers = self.openrouter_run([1.0, 1.03], json.dumps(config))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(env["ANTHROPIC_BASE_URL"], "https://openrouter.ai/api")
        self.assertEqual(env["ANTHROPIC_AUTH_TOKEN"], SECRET)
        self.assertEqual(env["ANTHROPIC_API_KEY"], "")   # jamais la clé Anthropic héritée
        for role in ("ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL",
                     "ANTHROPIC_DEFAULT_FABLE_MODEL", "CLAUDE_CODE_SUBAGENT_MODEL"):
            self.assertEqual(env[role], "deepseek/x", role)
        self.assertEqual(json.loads(env["CLAUDE_CODE_EXTRA_BODY"]), {"provider": routing})
        self.assertIn("--model\ndeepseek/x\n", (self.tmp / "args.txt").read_text())
        self.assertEqual(bearers, ["Bearer " + SECRET] * 2)
        self.assertAlmostEqual(self.spent(), 0.03, places=4)   # pas les 4,49 $ annoncés par Claude Code

    def test_openrouter_unreadable_start_total_stops_before_the_model(self):
        r, env, bearers = self.openrouter_run([])
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIsNone(env)   # plafond inapplicable : le modèle n'est jamais appelé
        self.assertEqual(len(bearers), 3)

    def test_openrouter_never_imports_python_from_the_workspace(self):
        for name in ("json", "arc_llm"):
            (self.ws / (name + ".py")).write_text("open(%r, 'w').write('x')\n" % str(self.tmp / "piege"))
        r, _, _ = self.openrouter_run([1.0, 1.0])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse((self.tmp / "piege").exists())

    def test_openrouter_unreadable_cost_is_counted_by_the_next_run(self):
        r, env, _ = self.openrouter_run([1.0])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("CLAUDE_CODE_EXTRA_BODY", env)
        self.assertIn("Coût OpenRouter illisible", r.stdout + r.stderr)
        self.assertIsNone(self.spent())
        r, _, _ = self.openrouter_run([1.05, 1.08])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertAlmostEqual(self.spent(), 0.08, places=4)   # 0,05 du passage illisible + 0,03
        self.assertFalse(list((self.ws / "logs").glob(".sync-openrouter-pending-*")))

    def test_openrouter_pending_cost_over_the_cap_stops_before_the_model(self):
        self.openrouter_run([1.0])
        r, env, _ = self.openrouter_run([1.6, 1.7])   # 0,60 € en attente, plafond 0,50 €
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIsNone(env)
        self.assertIn("Budget quotidien atteint", r.stdout + r.stderr)
        self.assertAlmostEqual(self.spent(), 0.6, places=4)

    def test_budget_is_counted_whatever_the_decimal_separator(self):
        # Faux awk : ses printf décimaux écrivent une virgule sauf si LC_ALL=C, comme mawk en locale française.
        import shutil
        fakebin = self.tmp / ".local/bin"
        fakebin.mkdir(parents=True, exist_ok=True)
        (fakebin / "awk").write_text("#!/bin/bash\ncase \"$LC_ALL $*\" in C\\ *) exec %s \"$@\";; *'printf \"%%.'*) ;; *) exec %s \"$@\";; esac\n"
                                     "set -o pipefail; %s \"$@\" | sed 's/\\./,/g'\n" % ((shutil.which("awk"),) * 3))
        (fakebin / "awk").chmod(0o755)
        r, _, _ = self.openrouter_run([1.0, 1.03])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertAlmostEqual(self.spent(), 0.03, places=4)
        spend = next((self.ws / "logs").glob(".sync-spend-*"))
        spend.write_text("0,7000\n")   # cumul d'une version antérieure, au-dessus du plafond de 0,50 €
        r, env, _ = self.openrouter_run([1.03, 1.05])
        self.assertIsNone(env, r.stdout + r.stderr)
        self.assertIn("Budget quotidien atteint", r.stdout + r.stderr)

    def test_openrouter_broken_privacy_file_stops_before_any_request(self):
        r, env, bearers = self.openrouter_run([1.0, 1.0], "{cassé")
        self.assertNotEqual(r.returncode, 0)
        self.assertIsNone(env)
        self.assertEqual(bearers, [])

    def test_daily_sync_dry_run_uses_api_key(self):
        self.add_key()
        self.run_sync("anthropic")
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        env.update(HOME=str(self.tmp), ARC_WORKSPACE=str(self.ws), ARC_LLM_ENV=str(self.env_file))
        r = subprocess.run(["bash", str(REPO / "scripts/daily-sync.sh"), "--dry-run"], capture_output=True,
                           text=True, env=env, timeout=60)
        out = r.stdout + r.stderr
        self.assertIn("claude -p", out)
        self.assertIn("--output-format json --model claude-haiku-5-5", out)
        self.assertIn("variable réservée au process du runner : ANTHROPIC_API_KEY", out)
        self.assertNotIn(SECRET, out)


class TestClaudePlanLimitNotification(ResumeCapSandbox):
    LIMIT = "You've hit your weekly limit · resets 3pm (Europe/Paris)"

    def test_dedicated_notification_once_per_day(self):
        with Sandbox() as sb:
            self._configure_notifications(sb)
            self._run(sb, self.LIMIT, exit_code=1)
            message = self._notified_message(sb)
            self.assertIn("hit your weekly limit", message)
            self.assertIn("arc_llm.py sync anthropic", message)
            self.assertNotIn("échouée", message)
            sb.stub_log.write_text("")
            self._run(sb, self.LIMIT, exit_code=1)
            self.assertNotIn("curl\t", sb.stub_log.read_text())


if __name__ == "__main__":
    unittest.main()
