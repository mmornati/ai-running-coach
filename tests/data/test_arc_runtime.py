"""Palier D — `scripts/arc_runtime.py`, équivalent Python de `scripts/lib/config.sh`.

Workspace (ARC_WORKSPACE, pointeur d'install.sh, moteur ; verrou #127), chemins de config,
lecture tolérante d'un TOML invalide et fusion `workspace.user.toml` > `workspace.toml`.
"""

from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

import arc_runtime as R  # noqa: E402


class RuntimeTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="arc-runtime-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.ws = self.root / "ws"
        (self.ws / "config").mkdir(parents=True)
        env = {k: v for k, v in os.environ.items() if k not in ("ARC_WORKSPACE", "ARC_LOCK_WORKSPACE")}
        env.update(HOME=str(self.home), ARC_WORKSPACE=str(self.ws))
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def pointer(self, text: str) -> None:
        path = self.home / ".config/ai-running-coach/workspace"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


class TestResolveWorkspace(RuntimeTestCase):
    def test_env_wins(self):
        self.pointer(str(self.root))
        self.assertEqual(R.resolve_workspace(), self.ws)

    def test_pointer_then_engine(self):
        del os.environ["ARC_WORKSPACE"]
        self.assertEqual(R.resolve_workspace(), R.ENGINE)
        self.pointer(f"{self.ws}\nligne ignorée\n")
        self.assertEqual(R.resolve_workspace(), self.ws)
        self.pointer("")
        self.assertEqual(R.resolve_workspace(), R.ENGINE)

    def test_missing_folder_falls_back_on_the_engine(self):
        os.environ["ARC_WORKSPACE"] = str(self.root / "absent")
        self.assertEqual(R.resolve_workspace(), R.ENGINE)

    def test_locked_workspace_never_falls_back(self):
        os.environ["ARC_LOCK_WORKSPACE"] = "1"
        self.assertEqual(R.resolve_workspace(), self.ws.resolve())
        for value in (str(self.root / "absent"), ""):
            with self.subTest(arc_workspace=value):
                os.environ["ARC_WORKSPACE"] = value
                self.pointer(str(self.ws))                     # le pointeur ne doit jamais servir
                with self.assertRaises(SystemExit) as ctx:
                    R.resolve_workspace()
                self.assertIn("ARC_LOCK_WORKSPACE", str(ctx.exception.code))


class TestConfig(RuntimeTestCase):
    def test_config_paths(self):
        self.assertEqual(R.config_paths(self.ws),
                         (R.ENGINE / "config/workspace.toml", self.ws / "config/workspace.user.toml"))
        (self.ws / "config/workspace.toml").write_text("")
        self.assertEqual(R.config_paths(self.ws)[0], self.ws / "config/workspace.toml")

    def test_section_merges_key_by_key_and_an_empty_value_wins(self):
        (self.ws / "config/workspace.toml").write_text('[dashboard]\nport = 8765\nhost = "127.0.0.1"\n')
        (self.ws / "config/workspace.user.toml").write_text('[dashboard]\nport = 9000\nhost = ""\n')
        self.assertEqual(R.section(self.ws, "dashboard"), {"port": 9000, "host": ""})
        self.assertEqual(R.section(self.ws, "absente"), {})

    def test_a_non_table_value_is_ignored(self):
        (self.ws / "config/workspace.toml").write_text('dashboard = "pas une table"\n')
        self.assertEqual(R.section(self.ws, "dashboard"), {})

    def test_invalid_toml_is_read_tolerantly_with_a_warning(self):
        (self.ws / "config/workspace.user.toml").write_text(
            '[sync]\ntoken_alert_days = [14, three]\n\n[dashboard]\nport = 9100\n')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(R.section(self.ws, "dashboard").get("port"), 9100)
        self.assertIn("lecture tolérante", out.getvalue())

    def test_missing_user_file_is_not_an_error(self):
        self.assertEqual(R.read_config(self.ws / "config/absent.toml"), {})


class TestMessages(unittest.TestCase):
    def test_streams(self):
        out, errs = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errs):
            R.log("l")
            R.ok("o")
            R.warn("w")
            R.err("e")
        self.assertEqual([line[-1] for line in out.getvalue().splitlines()], ["l", "o", "w"])
        self.assertEqual(errs.getvalue().strip()[-1], "e")


if __name__ == "__main__":
    unittest.main()
