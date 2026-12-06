"""Palier D — `scripts/arc_dashboard.py` (lanceur du tableau de bord) en process.

Le vrai service est couvert au palier A (`tests/install/test_dashboard.py`, `TestDashboardLauncher`) ;
ici `arc_serve.py`, `arc_index.py` et le navigateur sont simulés : options, port, réindexation, relais
de la ligne `URL:`, ouverture du navigateur (jamais sans écran), code de sortie et Ctrl+C.
"""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

import arc_dashboard as D  # noqa: E402


class FakeServer:
    """Remplace `subprocess.Popen` d'`arc_serve.py` : lignes de sortie, puis code de retour."""

    def __init__(self, lines, returncode=0, interrupt=False, hang=False):
        self.lines, self.returncode, self.interrupt, self.hang = lines, returncode, interrupt, hang
        self.cmd = None
        self.killed = False
        self.wait_timeouts = []

    def __call__(self, cmd, **kwargs):
        self.cmd = cmd
        self.stdout = self._stdout()
        return self

    def _stdout(self):
        for line in self.lines:
            yield line
        if self.interrupt:
            raise KeyboardInterrupt

    def wait(self, timeout=None):
        self.wait_timeouts.append(timeout)
        if self.hang and timeout is not None:
            raise subprocess.TimeoutExpired("arc_serve.py", timeout)
        return self.returncode

    def kill(self):
        self.killed = True


class DashboardTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="arc-dashboard-")
        self.addCleanup(self._tmp.cleanup)
        self.ws = Path(self._tmp.name)
        (self.ws / "config").mkdir()
        env = {k: v for k, v in os.environ.items()
               if k not in ("ARC_LOCK_WORKSPACE", "DISPLAY", "WAYLAND_DISPLAY")}
        env["ARC_WORKSPACE"] = str(self.ws)
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        browser = mock.patch.object(D.webbrowser, "open")
        self.browser = browser.start()
        self.addCleanup(browser.stop)

    def run_main(self, *argv, server=None, rebuild_rc=0, platform="darwin"):
        server = server or FakeServer(["URL: http://127.0.0.1:8765/\n"])
        out, errs = io.StringIO(), io.StringIO()
        rebuild = mock.Mock(return_value=subprocess.CompletedProcess([], rebuild_rc))
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errs), \
                mock.patch.object(D.subprocess, "Popen", server), \
                mock.patch.object(D.subprocess, "run", rebuild), \
                mock.patch.object(D.sys, "platform", platform):
            try:
                code = D.main(list(argv))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), errs.getvalue(), server, rebuild


class TestOptions(DashboardTestCase):
    def test_defaults_and_each_option(self):
        self.assertEqual(D.parse_args([]), {"port": "", "open": True, "memory": False, "rebuild": False})
        self.assertEqual(D.parse_args(["--port", "9000", "--no-open", "--memory", "--rebuild"]),
                         {"port": "9000", "open": False, "memory": True, "rebuild": True})

    def test_errors_and_help(self):
        for argv, message in ((["--port"], "attend un numéro"), (["--bavard"], "Option inconnue")):
            with self.subTest(argv=argv):
                code, _, errs, server, _ = self.run_main(*argv)
                self.assertEqual(code, 1)
                self.assertIn(message, errs)
                self.assertIsNone(server.cmd, "aucun serveur ne doit démarrer")
        code, out, _, _, _ = self.run_main("--help")
        self.assertEqual(code, 0)
        self.assertIn("arc_dashboard.py --port 9000", out)


class TestLaunch(DashboardTestCase):
    def test_serves_the_workspace_relays_the_url_and_opens_the_browser(self):
        code, out, _, server, rebuild = self.run_main(
            server=FakeServer(["Index : 3 fichiers\n", "URL: http://127.0.0.1:8766/\n"], returncode=0))
        self.assertEqual(code, 0)
        self.assertEqual(server.cmd[1:], [str(D.ENGINE / "scripts/arc_serve.py"), "--workspace", str(self.ws),
                                          "--port", "8765"])
        self.assertIn("Index : 3 fichiers", out)
        self.assertIn("Ouvert sur http://127.0.0.1:8766/", out)
        self.browser.assert_called_once_with("http://127.0.0.1:8766/")
        rebuild.assert_not_called()

    def test_port_from_config_then_option(self):
        (self.ws / "config/workspace.user.toml").write_text("[dashboard]\nport = 9100\n")
        server = self.run_main()[3]
        self.assertEqual(server.cmd[-1], "9100")
        server = self.run_main("--port", "9200", "--memory")[3]
        self.assertEqual(server.cmd[-3:], ["--port", "9200", "--memory"])

    def test_invalid_port_is_refused_before_serving(self):
        (self.ws / "config/workspace.user.toml").write_text('[dashboard]\nport = "huit"\n')
        code, _, errs, server, _ = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("entier attendu", errs)
        self.assertIsNone(server.cmd)

    def test_no_open_and_server_exit_code(self):
        code, _, _, _, _ = self.run_main("--no-open", server=FakeServer(["URL: http://x/\n"], returncode=3))
        self.assertEqual(code, 3)
        self.browser.assert_not_called()

    def test_rebuild_runs_the_indexer_first(self):
        code, _, _, server, rebuild = self.run_main("--rebuild")
        self.assertEqual(code, 0)
        argv = rebuild.call_args.args[0]
        self.assertEqual(argv[1:], [str(D.ENGINE / "scripts/arc_index.py"), "--workspace", str(self.ws),
                                    "--rebuild"])
        self.assertIsNotNone(server.cmd)

    def test_failed_rebuild_stops_before_serving(self):
        code, _, errs, server, _ = self.run_main("--rebuild", rebuild_rc=2)
        self.assertEqual(code, 1)
        self.assertIn("Réindexation impossible", errs)
        self.assertIsNone(server.cmd)

    def test_ctrl_c_waits_for_the_server_then_exits_130(self):
        server = FakeServer(["URL: http://x/\n"], interrupt=True)
        code = self.run_main(server=server)[0]
        self.assertEqual(code, 130)
        self.assertEqual(server.wait_timeouts, [10])
        self.assertFalse(server.killed)

    def test_ctrl_c_kills_a_server_that_does_not_stop(self):
        server = FakeServer([], interrupt=True, hang=True)
        self.assertEqual(self.run_main(server=server)[0], 130)
        self.assertTrue(server.killed)

    def test_locked_run_without_workspace_is_refused(self):
        os.environ.update(ARC_LOCK_WORKSPACE="1", ARC_WORKSPACE=str(self.ws / "absent"))
        code, _, _, server, _ = self.run_main()
        self.assertIn("ARC_LOCK_WORKSPACE", str(code))
        self.assertIsNone(server.cmd)


class TestBrowser(DashboardTestCase):
    def test_no_browser_without_a_display_on_linux(self):
        """Session SSH : `webbrowser` lancerait w3m/lynx dans le terminal et bloquerait le relais."""
        self.run_main(platform="linux")
        self.browser.assert_not_called()
        os.environ["DISPLAY"] = ":0"
        self.run_main(platform="linux")
        self.browser.assert_called_once()

    def test_wayland_and_desktop_platforms(self):
        os.environ["WAYLAND_DISPLAY"] = "wayland-0"
        with mock.patch.object(D.sys, "platform", "linux"):
            self.assertTrue(D.has_display())
        del os.environ["WAYLAND_DISPLAY"]
        for platform in ("darwin", "win32"):
            with self.subTest(platform=platform), mock.patch.object(D.sys, "platform", platform):
                self.assertTrue(D.has_display())
        with mock.patch.object(D.sys, "platform", "freebsd14"):
            self.assertFalse(D.has_display())

    def test_a_browser_failure_never_stops_the_dashboard(self):
        self.browser.side_effect = RuntimeError("pas de navigateur")
        with mock.patch.object(D.sys, "platform", "darwin"):
            D.open_browser("http://x/")             # ne lève pas


if __name__ == "__main__":
    unittest.main()
