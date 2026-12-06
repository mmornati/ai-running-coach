"""Palier D — `scripts/arc_notify.py` en process : chaque branche de l'envoi et de la configuration.

Les tests d'intégration (`tests/install/test_scripts.py`, `TestNotify`) lancent le module et ses cales
dans un bac à sable ; ceux-ci l'importent, pour couvrir les cas difficiles à provoquer de l'extérieur
(jeton illisible, URL invalide, erreur HTTP, verrou de workspace, setup interactif). Aucun réseau :
tout envoi part vers `tests/lib/fake_ntfy.py`, ou vers un port fermé.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

import arc_notify as N  # noqa: E402
from tests.lib.fake_ntfy import FakeNtfy  # noqa: E402

CLOSED_PORT_URL = "http://127.0.0.1:9"


class _Tty(io.StringIO):
    """Entrée standard d'un vrai terminal (les réponses passent par `input`, patché)."""

    def isatty(self) -> bool:
        return True


class _NotTty(io.StringIO):
    def isatty(self) -> bool:
        return False


class NotifyTestCase(unittest.TestCase):
    """HOME, workspace et variables d'environnement jetables pour chaque test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="arc-notify-")
        self.root = Path(self._tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.ws = self.root / "ws"
        (self.ws / "config").mkdir(parents=True)
        env = {k: v for k, v in os.environ.items()
               if k not in ("ARC_WORKSPACE", "ARC_LOCK_WORKSPACE", "ARC_NTFY_URL")}
        env.update(HOME=str(self.home), ARC_WORKSPACE=str(self.ws))
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self._tmp.cleanup)

    def user_config(self, text: str) -> Path:
        path = self.ws / "config/workspace.user.toml"
        path.write_text(text, encoding="utf-8")
        return path

    def fake_ntfy(self) -> FakeNtfy:
        server = FakeNtfy()
        self.addCleanup(server.close)
        os.environ["ARC_NTFY_URL"] = server.url
        return server

    def run_main(self, *argv: str, stdin=None):
        """(code, stdout, stderr) de `main(argv)`."""
        out, errs = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errs), \
                mock.patch.object(N.sys, "stdin", stdin if stdin is not None else _Tty()):
            code = N.main(list(argv))
        return code, out.getvalue(), errs.getvalue()


class TestHeadersAndToken(NotifyTestCase):
    def test_ascii_header_is_sent_as_is_and_others_as_rfc2047(self):
        self.assertEqual(N._header("Sync Garmin"), "Sync Garmin")
        encoded = N._header("🏃 é")
        self.assertTrue(encoded.startswith("=?UTF-8?B?") and encoded.endswith("?="))
        self.assertTrue(encoded.isascii())

    def test_token_loses_every_whitespace(self):
        token = self.home / "t"
        token.write_text(" tk_a\nb \n")
        self.assertEqual(N.read_token(str(token)), "tk_ab")

    def test_missing_token_file(self):
        with self.assertRaisesRegex(N.NotifyError, "introuvable"):
            N.read_token(str(self.home / "absent"))

    def test_unreadable_token_file_names_the_error_not_the_value(self):
        token = self.home / "t"
        token.write_text("tk_secret")
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("tk_secret")):
            with self.assertRaises(N.NotifyError) as ctx:
                N.read_token(str(token))
        self.assertIn("PermissionError", str(ctx.exception))
        self.assertNotIn("tk_secret", str(ctx.exception))


class TestSettings(NotifyTestCase):
    def test_empty_values_fall_back_to_defaults(self):
        conf = N.settings({"provider": "", "ntfy_url": "", "ntfy_topic": "", "ntfy_token_file": ""})
        self.assertEqual(conf, {"provider": "none", "ntfy_url": N.DEFAULT_URL, "ntfy_topic": "",
                                "ntfy_token_file": ""})

    def test_token_path_is_expanded_and_url_trimmed(self):
        conf = N.settings({"ntfy_url": "https://n.example/", "ntfy_token_file": "~/x.token"})
        self.assertEqual(conf["ntfy_url"], "https://n.example")
        self.assertEqual(conf["ntfy_token_file"], str(self.home / "x.token"))

    def test_env_url_wins(self):
        os.environ["ARC_NTFY_URL"] = "http://127.0.0.1:1234/"
        self.assertEqual(N.settings({"ntfy_url": "https://ntfy.sh"})["ntfy_url"], "http://127.0.0.1:1234")

    def test_user_file_overrides_shared_file_key_by_key(self):
        (self.ws / "config/workspace.toml").write_text(
            '[notifications]\nprovider = "ntfy"\nntfy_topic = "partage"\nntfy_url = "https://a.example"\n')
        self.user_config('[notifications]\nntfy_topic = "perso"\n')
        conf = N.load_settings(self.ws)
        self.assertEqual((conf["provider"], conf["ntfy_topic"], conf["ntfy_url"]),
                         ("ntfy", "perso", "https://a.example"))

    def test_engine_config_is_used_when_the_workspace_has_none(self):
        shared, user = N.config_paths(self.ws)
        self.assertEqual(shared, N.ENGINE / "config/workspace.toml")
        self.assertEqual(user, self.ws / "config/workspace.user.toml")

    def test_invalid_toml_elsewhere_is_read_tolerantly(self):
        self.user_config('[sync]\ntoken_alert_days = [14, three]\n\n[notifications]\nprovider = "ntfy"\n'
                         'ntfy_topic = "t"\n')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            conf = N.load_settings(self.ws)
        self.assertEqual(conf["ntfy_topic"], "t")
        self.assertIn("lecture tolérante", out.getvalue())


class TestResolveWorkspace(NotifyTestCase):
    def test_env_then_pointer_then_engine(self):
        self.assertEqual(N.resolve_workspace(), self.ws)
        del os.environ["ARC_WORKSPACE"]
        self.assertEqual(N.resolve_workspace(), N.ENGINE)
        pointer = self.home / ".config/ai-running-coach/workspace"
        pointer.parent.mkdir(parents=True)
        pointer.write_text(f"{self.ws}\nignoré\n")
        self.assertEqual(N.resolve_workspace(), self.ws)
        pointer.write_text("")
        self.assertEqual(N.resolve_workspace(), N.ENGINE)
        os.environ["ARC_WORKSPACE"] = str(self.root / "absent")
        self.assertEqual(N.resolve_workspace(), N.ENGINE)

    def test_locked_workspace_never_falls_back(self):
        os.environ["ARC_LOCK_WORKSPACE"] = "1"
        self.assertEqual(N.resolve_workspace(), self.ws.resolve())
        os.environ["ARC_WORKSPACE"] = str(self.root / "absent")
        with self.assertRaisesRegex(N.NotifyError, "ARC_LOCK_WORKSPACE"):
            N.resolve_workspace()
        os.environ["ARC_WORKSPACE"] = ""
        with self.assertRaises(SystemExit):
            N.resolve_workspace()

    def test_send_refuses_a_locked_run_without_workspace(self):
        os.environ.update(ARC_LOCK_WORKSPACE="1", ARC_WORKSPACE=str(self.root / "absent"))
        code, _, errs = self.run_main("send", "x")
        self.assertEqual(code, 1)
        self.assertIn("ARC_LOCK_WORKSPACE", errs)


class TestPostAndSend(NotifyTestCase):
    def conf(self, **extra) -> dict:
        base = {"provider": "ntfy", "ntfy_url": CLOSED_PORT_URL, "ntfy_topic": "t", "ntfy_token_file": ""}
        base.update(extra)
        return base

    def test_post_sends_title_actions_and_bearer(self):
        server = self.fake_ntfy()
        token = self.home / "t"
        token.write_text("tk_1\n")
        N.post(self.conf(ntfy_url=server.url, ntfy_token_file=str(token)), "Coach : é", "corps",
               priority="4", tags="runner", actions="view, Ouvrir, https://x.example")
        [call] = server.wait()
        self.assertEqual(call["path"], "/t")
        self.assertEqual(call["headers"]["Title"], "Coach : é")
        self.assertEqual(call["headers"]["Actions"], "view, Ouvrir, https://x.example")
        self.assertEqual(call["headers"]["Authorization"], "Bearer tk_1")

    def test_post_without_topic_or_with_invalid_url(self):
        with self.assertRaisesRegex(N.NotifyError, "ntfy_topic manquant"):
            N.post(self.conf(ntfy_topic=""), "T", "m")
        with self.assertRaisesRegex(N.NotifyError, "ntfy_url invalide"):
            N.post(self.conf(ntfy_url="pas-une-url"), "T", "m")

    def test_send_with_an_invalid_url_does_not_raise(self):
        """Le service de chat compte sur `send` pour ne jamais lever, même sur une config fausse."""
        errors = []
        self.assertFalse(N.send(self.conf(ntfy_url="pas-une-url"), "T", "m", on_error=errors.append))
        self.assertIn("ntfy_url invalide", errors[0])

    def test_send_never_raises_and_reports_without_secrets(self):
        errors = []
        self.assertFalse(N.send(self.conf(provider="none"), "T", "m", on_error=errors.append))
        self.assertFalse(N.send(self.conf(ntfy_topic=""), "T", "m", on_error=errors.append))
        self.assertEqual(errors, [])
        self.assertFalse(N.send(self.conf(ntfy_token_file=str(self.home / "absent")), "T", "m",
                                on_error=errors.append))
        self.assertFalse(N.send(self.conf(), "T", "m", timeout=2, on_error=errors.append))
        self.assertEqual(len(errors), 2)
        self.assertIn("introuvable", errors[0])
        self.assertIn("envoi impossible", errors[1])
        # Sans rappel : aucune exception non plus.
        self.assertFalse(N.send(self.conf(ntfy_token_file=str(self.home / "absent")), "T", "m"))
        self.assertFalse(N.send(self.conf(), "T", "m", timeout=2))

    def test_send_true_when_ntfy_answers(self):
        server = self.fake_ntfy()
        self.assertTrue(N.send(self.conf(ntfy_url=server.url), "T", "m"))
        self.assertEqual(server.wait()[0]["body"], "m")


class TestSendCommand(NotifyTestCase):
    def test_sent_message_and_options(self):
        server = self.fake_ntfy()
        self.user_config('[notifications]\nprovider = "ntfy"\nntfy_topic = "t"\n')
        code, out, _ = self.run_main("send", "--title", "🏃 T", "--priority", "5", "--tags", "a,b", "-1 km")
        self.assertEqual(code, 0)
        self.assertIn("Notification envoyée", out)
        [call] = server.wait()
        self.assertEqual((call["headers"]["Title"], call["headers"]["Priority"], call["headers"]["Tags"],
                          call["body"]), ("🏃 T", "5", "a,b", "-1 km"))

    def test_message_read_from_a_pipe(self):
        server = self.fake_ntfy()
        self.user_config('[notifications]\nprovider = "ntfy"\nntfy_topic = "t"\n')
        code, _, _ = self.run_main("send", stdin=_NotTty("depuis un tube\n"))
        self.assertEqual(code, 0)
        self.assertEqual(server.wait()[0]["body"], "depuis un tube\n")

    def test_exit_codes(self):
        code, _, errs = self.run_main("send")
        self.assertEqual((code, "Aucun message" in errs), (1, True))
        code, out, _ = self.run_main("send", "x")                       # provider absent = none
        self.assertEqual((code, "désactivées" in out), (0, True))
        self.user_config('[notifications]\nprovider = "pigeon"\n')
        code, _, errs = self.run_main("send", "x")
        self.assertEqual((code, "inconnu" in errs), (1, True))
        self.user_config('[notifications]\nprovider = "ntfy"\n')
        code, _, errs = self.run_main("send", "x")
        self.assertEqual((code, "ntfy_topic manquant" in errs), (1, True))
        self.user_config(f'[notifications]\nprovider = "ntfy"\nntfy_topic = "t"\nntfy_url = "{CLOSED_PORT_URL}"\n')
        code, _, errs = self.run_main("send", "x")
        self.assertEqual((code, "Échec de l'envoi" in errs), (2, True))

    def test_unreadable_config_is_a_configuration_error(self):
        with mock.patch.object(N, "load_settings", side_effect=N.ConfigError("config cassée")):
            code, _, errs = self.run_main("send", "x")
        self.assertEqual((code, "config cassée" in errs), (1, True))

    def test_option_without_value_and_help(self):
        code, _, errs = self.run_main("send", "--title")
        self.assertEqual((code, "attend une valeur" in errs), (1, True))
        for argv in (("send", "--help"), ("--help",)):
            with self.subTest(argv=argv):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    try:
                        code = N.main(list(argv))
                    except SystemExit as exc:
                        code = exc.code
                self.assertEqual(code, 0)
                self.assertIn("arc_notify.py send", out.getvalue())

    def test_unknown_command_and_ctrl_c(self):
        self.assertEqual(self.run_main("purge")[0], 1)
        self.assertEqual(self.run_main()[0], 1)
        with mock.patch.object(N, "cmd_send", side_effect=KeyboardInterrupt):
            self.assertEqual(self.run_main("send", "x")[0], 130)


class TestSetup(NotifyTestCase):
    def setup_main(self, *argv: str, answers=(), tty=True):
        replies = iter(answers)

        def fake_input(prompt=""):
            try:
                return next(replies)
            except StopIteration:
                raise EOFError from None

        with mock.patch("builtins.input", side_effect=fake_input):
            return self.run_main("setup", *argv, stdin=_Tty() if tty else _NotTty())

    def read_section(self) -> dict:
        return N.notifications_section(self.ws)

    def test_disable_keeps_url_and_topic(self):
        self.user_config('[notifications]\nprovider = "ntfy"\nntfy_topic = "garde"\n')
        code, out, _ = self.setup_main("--disable")
        self.assertEqual(code, 0)
        self.assertEqual(self.read_section()["provider"], "none")
        self.assertEqual(self.read_section()["ntfy_topic"], "garde")
        self.assertIn("désactivées", out)

    def test_new_user_file_gets_the_header_and_no_backup(self):
        code, _, _ = self.setup_main("--url", "https://n.example/", "--topic", "t", "--no-test", tty=False)
        self.assertEqual(code, 0)
        user = self.ws / "config/workspace.user.toml"
        self.assertTrue(user.read_text().startswith("# Overrides personnels"))
        self.assertFalse(user.with_suffix(".toml.bak").exists())
        self.assertEqual(self.read_section()["ntfy_url"], "https://n.example")

    def test_unchanged_file_keeps_its_previous_backup(self):
        user = self.user_config('[notifications]\nprovider = "ntfy"\nntfy_url = "https://ntfy.sh"\n'
                                'ntfy_topic = "t"\nntfy_token_file = ""\n')
        bak = user.with_suffix(".toml.bak")
        bak.write_text("ancienne sauvegarde")
        self.assertEqual(self.setup_main("--topic", "t", "--no-test", tty=False)[0], 0)
        self.assertEqual(bak.read_text(), "ancienne sauvegarde")

    def test_non_interactive_needs_a_topic_and_keeps_the_current_one(self):
        code, _, errs = self.setup_main(tty=False)
        self.assertEqual((code, "--topic requis" in errs), (1, True))
        self.user_config('[notifications]\nntfy_topic = "actuel"\nntfy_url = "https://n.example"\n')
        self.assertEqual(self.setup_main(tty=False)[0], 0)
        section = self.read_section()
        self.assertEqual((section["ntfy_topic"], section["ntfy_url"], section["provider"]),
                         ("actuel", "https://n.example", "ntfy"))

    def test_token_file_is_checked_locked_down_and_written_portably(self):
        code, _, errs = self.setup_main("--topic", "t", "--token-file", "~/absent.token", tty=False)
        self.assertEqual((code, "introuvable" in errs), (1, True))
        token = self.home / "ntfy.token"
        token.write_text("tk")
        token.chmod(0o644)
        self.assertEqual(self.setup_main("--topic", "t", "--token-file", str(token), tty=False)[0], 0)
        self.assertEqual(stat.S_IMODE(token.stat().st_mode), 0o600)
        self.assertEqual(self.read_section()["ntfy_token_file"], "~/ntfy.token")

    def test_chmod_failure_is_not_fatal(self):
        token = self.home / "ntfy.token"
        token.write_text("tk")
        real_chmod = os.chmod

        def chmod(path, mode, *args, **kwargs):
            if str(path) == str(token):
                raise PermissionError
            return real_chmod(path, mode, *args, **kwargs)

        with mock.patch.object(N.os, "chmod", side_effect=chmod):
            self.assertEqual(self.setup_main("--topic", "t", "--token-file", str(token), tty=False)[0], 0)

    def test_interactive_public_server_with_suggested_topic_and_test_message(self):
        server = self.fake_ntfy()
        with mock.patch.object(N, "random_topic", return_value="running-coach-abcd1234"):
            code, out, _ = self.setup_main(answers=["", "", ""])        # serveur 1, sujet proposé, test : oui
        self.assertEqual(code, 0)
        section = self.read_section()
        self.assertEqual((section["ntfy_url"], section["ntfy_topic"]), (N.DEFAULT_URL, "running-coach-abcd1234"))
        self.assertIn("Notification envoyée", out)
        self.assertEqual(server.wait()[0]["path"], "/running-coach-abcd1234")

    def test_interactive_self_hosted_server_stores_the_token_privately(self):
        code, _, _ = self.setup_main(answers=["2", "https://ntfy.maison.example", "mon-sujet", "tk_xyz", "n"])
        self.assertEqual(code, 0)
        token = self.home / ".config/ai-running-coach/ntfy.token"
        self.assertEqual(token.read_text(), "tk_xyz\n")
        self.assertEqual(stat.S_IMODE(token.stat().st_mode), 0o600)
        section = self.read_section()
        self.assertEqual((section["ntfy_url"], section["ntfy_topic"], section["ntfy_token_file"]),
                         ("https://ntfy.maison.example", "mon-sujet", "~/.config/ai-running-coach/ntfy.token"))

    def test_interactive_self_hosted_server_without_token(self):
        self.assertEqual(self.setup_main(answers=["2", "", "s", "", "non"])[0], 0)
        self.assertEqual(self.read_section()["ntfy_token_file"], "")

    def test_unreadable_config_stops_setup(self):
        with mock.patch.object(N, "notifications_section", side_effect=N.ConfigError("illisible")):
            code, _, errs = self.setup_main("--topic", "t", tty=False)
        self.assertEqual((code, "illisible" in errs), (1, True))


class TestHelpers(unittest.TestCase):
    def test_random_topic_shape(self):
        topic = N.random_topic()
        self.assertRegex(topic, r"^running-coach-[a-z0-9]{8}$")
        self.assertNotEqual(topic, N.random_topic())

    def test_portable_path(self):
        home = str(Path.home())
        self.assertEqual(N.portable_path(home + "/a/b"), "~/a/b")
        self.assertEqual(N.portable_path(home), "~")
        self.assertEqual(N.portable_path("/ailleurs/x"), "/ailleurs/x")
        self.assertEqual(N.portable_path(home + "x/y"), home + "x/y")

    def test_ask_returns_empty_on_eof(self):
        with mock.patch("builtins.input", side_effect=EOFError):
            self.assertEqual(N.ask("? "), "")

    def test_messages_go_to_the_right_stream(self):
        out, errs = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errs):
            N.log("l")
            N.ok("o")
            N.warn("w")
            N.err("e")
        self.assertEqual([line[-1] for line in out.getvalue().splitlines()], ["l", "o", "w"])
        self.assertTrue(errs.getvalue().rstrip().endswith("e"))

    def test_setup_parser_defaults(self):
        args = N.build_setup_parser().parse_args([])
        self.assertEqual(args, argparse.Namespace(url="", topic="", token_file="", disable=False, no_test=False))


if __name__ == "__main__":
    unittest.main()
