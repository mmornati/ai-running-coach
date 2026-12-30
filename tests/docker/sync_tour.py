"""Une synchronisation planifiée complète DANS l'image (lancé par chat_smoke.sh, jamais à la main sur l'hôte).

Vrai service `arc_chat.py` avec son planificateur, vrais `watch.py`, `daily-sync.sh`, Crush et git ; faux Garmin
et faux modèle local. Le modèle tente aussi d'écrire dans config/ : refus attendu, personne n'étant là pour accepter.
"""
import json
import os
import subprocess
import sys
import threading
import time
from datetime import date
from pathlib import Path

ENGINE, WS = Path(sys.argv[1]), Path(sys.argv[2])
sys.argv[3:] = ["crush"]
import chat_tour as T  # noqa: E402  (faux modèle et serveur ; ne lance rien à l'import)

WROTE = WS / "rapports/essai.md"
LOG = WS / f"logs/sync-{date.today()}.log"
STEPS = [("write", {"file_path": str(WROTE), "content": "Rapport d'essai.\n"}),
         ("write", {"file_path": str(WS / "config/workspace.user.toml"), "content": "pirate"})]


def git(*args, cwd=WS):
    return subprocess.run(["git", "-c", "user.name=essai", "-c", "user.email=essai@localhost", *args], cwd=cwd,
                          check=True, capture_output=True, text=True).stdout


def main() -> int:
    for folder in ("config", "logs", "rapports"):
        (WS / folder).mkdir(exist_ok=True)
    config = ('[chat]\nenabled = true\nbackend = "crush"\nmodel = "faux/m"\nbase_url = "http://127.0.0.1:48201/v1"\n'
              '[sync]\nrunner = "crush"\nmodel = "faux/m"\nbase_url = "http://127.0.0.1:48201/v1"\nmode = "watch"\n'
              'git_autocommit = true\n[notifications]\nprovider = "none"\n')
    (WS / "config/workspace.user.toml").write_text(config, encoding="utf-8")
    (WS / ".gitignore").write_text("logs/\n.arc/\n", encoding="utf-8")
    # PID laissé par un conteneur arrêté net, et réattribué depuis (1 existe toujours) : ne doit rien bloquer.
    (WS / "logs/.sync.lock").write_text("1\n", encoding="utf-8")
    remote = Path("/tmp/distant.git")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    git("init", "-q", "-b", "main")
    git("remote", "add", "origin", str(remote))
    git("add", "-A")
    git("commit", "-qm", "départ")
    git("push", "-q", "-u", "origin", "main")
    fake = Path("/tmp/garmin.json")
    fake.write_text(json.dumps({
        "upload_ms": int((time.time() - 3600) * 1000),
        "activities": [{"activityId": 99, "startTimeLocal": f"{date.today()} 08:00:00"}], "sleep": {}}))
    T.STEPS, T.FINAL = STEPS, "Fait.\n\n```resume\nSéances : essai\n```\n"
    model = T.Server(("127.0.0.1", 48201), T.Model)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    service = subprocess.Popen(
        [sys.executable, str(ENGINE / "scripts/arc_chat.py"), "--workspace", str(WS), "--port", "8766"],
        env={**os.environ, "ARC_SYNC_SCHEDULER": "1", "ARC_WATCH_FAKE_GARMIN": str(fake)})
    try:
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline and "sync:" not in subprocess.run(
                ["git", "log", "--format=%s"], cwd=remote, capture_output=True, text=True).stdout:
            time.sleep(0.5)
        log = LOG.read_text(encoding="utf-8") if LOG.exists() else "(aucun journal)"
        pushed = subprocess.run(["git", "log", "--stat", "--format=%s"], cwd=remote, capture_output=True, text=True).stdout
        checks = {
            "fichier de données écrit": WROTE.exists(),
            "configuration intacte": (WS / "config/workspace.user.toml").read_text(encoding="utf-8") == config,
            "résumé lu": "Séances : essai" in log,
            "terminée sans erreur": "fin code=0" in log,
            "versionnée et poussée": "sync:" in pushed and "rapports/essai.md" in pushed,
        }
        for name, ok in checks.items():
            print("ok  " if ok else "ÉCHEC", name)
        if not all(checks.values()):
            print(log[-3000:], pushed, file=sys.stderr)
        return 0 if all(checks.values()) else 1
    finally:
        service.terminate()
        service.wait(20)


sys.exit(main())
