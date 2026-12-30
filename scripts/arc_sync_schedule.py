#!/usr/bin/env python3
"""Synchronisation planifiée par le service du chat, sans cron : le conteneur suffit.

Activée par `ARC_SYNC_SCHEDULER=1` (deploy/dashboard/compose.chat.yaml). Même réglage que le planificateur
d'install.sh : `[sync].mode = "watch"` lance `watch.py` toutes les `watch_interval_min` minutes (aucun LLM sans
nouveauté), `"schedule"` lance `daily-sync.sh` aux heures de `times`. La configuration est relue à chaque
passage. Ne pas garder en plus un cron ou launchd sur le même workspace.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from arc_index import load_config

ENGINE = Path(__file__).resolve().parent.parent
TICK_S = 20
STOP_GRACE_S = 8            # sous les 10 s que Docker laisse avant SIGKILL
DEFAULT_TIMES = ("07:15", "14:15")


def enabled(environ=os.environ) -> bool:
    return environ.get("ARC_SYNC_SCHEDULER") == "1"


def _minutes(value) -> Optional[int]:
    """« HH:MM » en minutes depuis minuit, None si invalide."""
    try:
        hour, minute = (int(x) for x in str(value).split(":"))
    except ValueError:
        return None
    return hour * 60 + minute if 0 <= hour < 24 and 0 <= minute < 60 else None


def due(sync: dict, last: Optional[datetime], now: datetime) -> str:
    """Ce qui est à lancer : "watch", "sync" ou "". `last` : passage précédent (None au démarrage)."""
    if sync.get("mode") == "watch":
        try:
            interval = min(59, max(1, int(sync.get("watch_interval_min") or 15)))
        except (TypeError, ValueError):
            interval = 15
        return "watch" if last is None or (now - last).total_seconds() >= interval * 60 else ""
    if last is None:
        return ""                          # une heure passée avant le démarrage n'est pas rattrapée
    times = sync.get("times")
    for value in times if isinstance(times, list) else DEFAULT_TIMES:
        at = _minutes(value)
        if at is not None and last < now.replace(hour=at // 60, minute=at % 60, second=0, microsecond=0) <= now:
            return "sync"
    return ""


class Scheduler:
    def __init__(self, workspace: Path, log: Callable[[str], None]):
        self.workspace, self.log = workspace, log
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, name="sync-scheduler", daemon=True)
        self._last: Optional[datetime] = None
        self._problem = ""

    def start(self) -> None:
        self.log("synchronisation planifiée par ce service (ARC_SYNC_SCHEDULER=1)")
        self.thread.start()

    def shutdown(self) -> None:
        self.stop.set()
        self.thread.join(STOP_GRACE_S + 1)

    def _loop(self) -> None:
        while not self.stop.is_set():
            try:
                self.tick(datetime.now())
            except Exception as exc:                      # noqa: BLE001 — le planificateur ne meurt jamais
                self._say(f"synchronisation planifiée : {type(exc).__name__} : {exc}")
            self.stop.wait(TICK_S)

    def _say(self, problem: str) -> None:
        """Un problème qui dure n'est journalisé qu'une fois."""
        if problem and problem != self._problem:
            self.log(problem)
        self._problem = problem

    def tick(self, now: datetime) -> str:
        sync = load_config(self.workspace).get("sync") or {}
        what = due(sync, self._last, now)
        if what or self._last is None or sync.get("mode") != "watch":
            self._last = now
        if what:
            code = self.run(what)
            self._say(f"{what} terminé en erreur (code {code}) : voir logs/ du workspace" if code and not self.stop.is_set() else "")
        return what

    def run(self, what: str) -> int:
        command = ([sys.executable, str(ENGINE / "scripts/watch.py")] if what == "watch"
                   else ["/bin/bash", str(ENGINE / "scripts/daily-sync.sh")])
        # Groupe à part : un arrêt du service atteint aussi le moteur LLM lancé par la synchronisation.
        proc = subprocess.Popen(command, env=dict(os.environ, ARC_WORKSPACE=str(self.workspace)),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        while proc.poll() is None:
            if self.stop.wait(0.5):
                self._kill(proc)
                break
        return proc.returncode or 0

    @staticmethod
    def _kill(proc: subprocess.Popen) -> None:
        deadline = time.monotonic() + STOP_GRACE_S
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(proc.pid, sig)
            except ProcessLookupError:
                pass
            try:
                proc.wait(max(0.1, deadline - time.monotonic()))
                return
            except subprocess.TimeoutExpired:
                continue
