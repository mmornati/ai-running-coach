"""Chat en conteneur (deploy/chat/Dockerfile + deploy/dashboard/compose.chat.yaml).

Vérifications statiques, sans Docker : versions alignées sur le reste du dépôt, et
garde-fous du compose (SSO obligatoire, mêmes chemins que l'hôte, clé hors .env).
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
DOCKERFILE = (REPO / "deploy/chat/Dockerfile").read_text(encoding="utf-8")
COMPOSE = (REPO / "deploy/dashboard/compose.chat.yaml").read_text(encoding="utf-8")


def _arg(name: str) -> str:
    match = re.search(rf"^ARG {name}=(\S+)$", DOCKERFILE, re.M)
    assert match, f"ARG {name} absent du Dockerfile"
    return match.group(1)


class ChatContainerTests(unittest.TestCase):
    def test_garmin_mcp_aligne_sur_install_sh(self):
        install = (REPO / "install.sh").read_text(encoding="utf-8")
        ref = re.search(r'^GARMIN_MCP_REF="([^"]+)"', install, re.M).group(1)
        self.assertEqual(_arg("GARMIN_MCP_REF"), ref)

    def test_opencode_aligne_sur_la_version_testee(self):
        backend = (REPO / "scripts/arc_chat_opencode.py").read_text(encoding="utf-8")
        tested = re.search(r'^OPENCODE_TESTED_VERSION = "([^"]+)"', backend, re.M).group(1)
        self.assertEqual(_arg("OPENCODE_VERSION"), tested)
        for arch in ("X64", "ARM64"):
            self.assertRegex(_arg(f"OPENCODE_SHA256_{arch}"), r"^[0-9a-f]{64}$")

    def test_crush_aligne_sur_la_version_testee(self):
        backend = (REPO / "scripts/arc_chat_crush.py").read_text(encoding="utf-8")
        tested = re.search(r'^CRUSH_TESTED_VERSION = "([^"]+)"', backend, re.M).group(1)
        self.assertEqual(_arg("CRUSH_VERSION"), tested)
        for arch in ("X86_64", "ARM64"):
            self.assertRegex(_arg(f"CRUSH_SHA256_{arch}"), r"^[0-9a-f]{64}$")
        self.assertEqual(DOCKERFILE.count("sha256sum -c -"), 2, "Crush et OpenCode vérifiés")

    def test_deux_variantes_un_seul_outil_chacune(self):
        """Chaque variante n'embarque que son outil ; sans --target, on obtient opencode."""
        stages = re.split(r"^FROM ", DOCKERFILE, flags=re.M)[1:]
        by_name = {re.match(r"\S+ AS (\S+)", s).group(1): s for s in stages}
        self.assertTrue(stages[-1].startswith("socle AS opencode"))
        for name, other in (("crush", "opencode"), ("opencode", "crush")):
            self.assertIn(f"COPY --from=binaire-{name} ", by_name[name])
            self.assertNotIn(f"binaire-{other}", by_name[name])
            self.assertIn('org.opencontainers.image.revision="$ARC_REVISION"', by_name[name])
        self.assertIn("COPY --from=garmin /opt /opt", by_name["socle"])
        self.assertIn('target: "${ARC_CHAT_BACKEND:-opencode}"', COMPOSE)

    def test_dossier_personnel_choisi_au_lancement(self):
        self.assertIn('HOME: "${ARC_HOME:?', COMPOSE)
        build = COMPOSE[COMPOSE.index("    build:"):COMPOSE.index("    image:")]
        self.assertNotIn("ARC_HOME", build)
        self.assertIn("ARG ARC_HOME=", DOCKERFILE)   # compose existants : HOME fixé à la construction

    def test_synchronisation_planifiee_sur_demande(self):
        self.assertIn('ARC_SYNC_SCHEDULER: "${ARC_SYNC_SCHEDULER:-0}"', COMPOSE)
        self.assertRegex(DOCKERFILE, r"apt-get install .*\bgit openssh-client\b")

    def test_memoire_plafonnee_sans_swap(self):
        limits = re.findall(r'^    (mem_limit|memswap_limit): (\S+)$', COMPOSE, re.M)
        self.assertEqual([k for k, _ in limits], ["mem_limit", "memswap_limit"])
        self.assertEqual(limits[0][1], limits[1][1])

    def test_sso_obligatoire_sur_le_routeur_principal(self):
        self.assertIn("routers.arc-chat.middlewares=${TRAEFIK_AUTH_MIDDLEWARE:?", COMPOSE)

    def test_route_a_jeton_restreinte(self):
        rule = next(line for line in COMPOSE.splitlines() if "routers.arc-chat-approve.rule=" in line)
        self.assertIn("Method(`POST`)", rule)
        self.assertIn("(allow|deny)$$", rule)          # « $ » échappé pour compose
        self.assertIn("routers.arc-chat-approve.middlewares=arc-chat-approve-ratelimit", COMPOSE)

    def test_memes_chemins_que_l_hote(self):
        self.assertIn('"${ARC_ENGINE_HOST}:${ARC_ENGINE_HOST}:ro"', COMPOSE)
        self.assertIn('"${ARC_WORKSPACE_HOST}:${ARC_WORKSPACE_HOST}"', COMPOSE)

    def test_cle_par_env_file(self):
        self.assertIn("env_file:", COMPOSE)
        code = "\n".join(line for line in COMPOSE.splitlines() if not line.lstrip().startswith("#"))
        self.assertNotRegex(code, r"(OPENROUTER|ANTHROPIC|OPENAI)_API_KEY\s*[:=]")
        self.assertNotRegex(COMPOSE, r"^\s+ports:", "aucun port publié : Traefik seul")


if __name__ == "__main__":
    unittest.main()
