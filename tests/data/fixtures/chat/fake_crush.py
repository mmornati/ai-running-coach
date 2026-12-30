#!/usr/bin/env python3
"""Faux binaire `crush` 1.2.1 pour les tests : même API sur socket Unix, évènements calqués sur un vrai flux.

Le hook `PreToolUse` de la configuration est réellement exécuté (sous-processus), comme le fait Crush.
`FAKE_CRUSH_DIR` : dossier où lire `scenario.json` ({message: [étapes]}, « * » pour tout message) et écrire `calls.jsonl`.
"""

import json
import os
import socketserver
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path

if sys.argv[1:] == ["--version"]:
    print("crush version v1.2.1")
    sys.exit(0)

DIR = Path(os.environ["FAKE_CRUSH_DIR"])
CONFIG = json.loads((Path(os.environ["CRUSH_GLOBAL_CONFIG"]) / "crush.json").read_text(encoding="utf-8"))
HOOK = CONFIG["hooks"]["PreToolUse"][0]
SESSIONS, MESSAGES, STREAMS, CANCELLED, LOCK = {}, {}, [], set(), threading.Lock()


def record(kind, **data):
    with LOCK, open(DIR / "calls.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"kind": kind, **data}) + "\n")


def publish(kind, payload):
    line = b"data: " + json.dumps({"type": kind, "payload": {"type": "updated", "payload": payload}}).encode() + b"\n\n"
    for wfile in list(STREAMS):
        try:
            wfile.write(line)
            wfile.flush()
        except OSError:
            STREAMS.remove(wfile)


def message(sid, mid, role, *parts, silent=False):
    MESSAGES.setdefault(sid, {})[mid] = {"id": mid, "role": role, "session_id": sid,
                                         "parts": [{"type": k, "data": d} for k, d in parts]}
    if not silent:
        publish("message", MESSAGES[sid][mid])


def run_hook(sid, call_id, step):
    """Contrat de Crush : 0 = JSON sur stdout, 2 = blocage motivé par stderr, le reste = `on_error`."""
    payload = {"hook_event_name": "PreToolUse", "session_id": sid, "tool_name": step["tool"],
               "tool_input": step.get("input", {}), "tool_use_id": call_id}
    proc = subprocess.Popen(["/bin/sh", "-c", "exec " + HOOK["command"]], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    proc.stdin.write(json.dumps(payload))
    proc.stdin.close()
    while proc.poll() is None:
        if sid in CANCELLED:
            proc.kill()
        time.sleep(0.01)
    out, err = proc.stdout.read(), proc.stderr.read()
    if proc.returncode == 0:
        return json.loads(out), ""
    return {"decision": "deny"}, err.strip()


def run(sid, run_id, prompt):
    session = SESSIONS[sid]
    session["is_busy"] = True
    steps = json.loads((DIR / "scenario.json").read_text(encoding="utf-8"))
    steps = steps.get(prompt, steps.get("*", []))
    done = {"session_id": sid, "run_id": run_id}
    message(sid, "u" + run_id, "user", ("text", {"text": prompt}))
    for n, step in enumerate(steps):
        mid = f"{run_id}-{n}"
        if sid in CANCELLED:
            break
        if "die" in step:
            os._exit(3)
        if "sleep" in step:
            time.sleep(step["sleep"])
        if "error" in step:
            message(sid, mid, "assistant", ("finish", {"reason": "error", "message": step["error"]}))
            done["error"] = step["error"]
        if "text" in step:
            text = step["text"]
            message(sid, mid, "assistant", ("reasoning", {"thinking": "secret"}), ("text", {"text": text[:3]}))
            message(sid, mid, "assistant", ("reasoning", {"thinking": "secret"}), ("text", {"text": text}),
                    ("finish", {"reason": "end_turn"}), silent=step.get("late", False))
            done["message_id"] = mid
        if "tool" in step:
            call_id = f"call-{mid}"
            call = {"id": call_id, "name": step["tool"], "input": ""}
            message(sid, mid, "assistant", ("tool_call", call))
            call = {**call, "input": json.dumps(step.get("input", {})), "finished": True}
            message(sid, mid, "assistant", ("tool_call", call))
            answer, reason = run_hook(sid, call_id, step)
            allowed = answer.get("decision") == "allow"
            if allowed:
                record("executed", tool=step["tool"], input={**step.get("input", {}), **answer.get("updated_input", {})})
            message(sid, "t" + mid, "tool", ("tool_result", {
                "tool_call_id": call_id, "name": step["tool"], "is_error": not allowed,
                "content": step.get("output", "ok") if allowed else "Tool call blocked by hook. Reason: " + reason}))
            record("result", tool=step["tool"], allowed=allowed, reason=reason)
            message(sid, mid, "assistant", ("tool_call", call), ("finish", {"reason": "tool_use"}))
        session["cost"] += step.get("cost", 0.001)
        session.update(prompt_tokens=100 + n, completion_tokens=10)
        publish("session", session)
    if sid in CANCELLED:
        done["cancelled"] = True
        CANCELLED.discard(sid)
    session["is_busy"] = False
    publish("run_complete", done)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def address_string(self):
        return "unix"

    def reply(self, code, body=None):
        raw = json.dumps(body).encode() if body is not None else b""
        self.send_response(code)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        tail = self.path.partition("/v1/workspaces/w1")[2]
        if self.path == "/v1/health":
            return self.reply(200)
        if tail.startswith("/events"):
            self.send_response(200)
            self.end_headers()
            self.wfile.flush()
            STREAMS.append(self.wfile)
            while True:
                time.sleep(1)
        if tail == "/agent":
            return self.reply(200, {"is_ready": True})
        if tail == "/mcp/states":
            return self.reply(200, {"garmin": {"state": "connected"}})
        if tail.endswith("/messages"):
            return self.reply(200, list(MESSAGES.get(tail.split("/")[2], {}).values()))
        session = SESSIONS.get(tail.rpartition("/")[2])
        return self.reply(200, session) if session else self.reply(404, {"message": "session not found"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        tail = self.path.partition("/v1/workspaces/w1")[2]
        record("post", path=self.path, body=body)
        if self.path == "/v1/workspaces":
            return self.reply(200, {"id": "w1"})
        if tail == "/sessions":
            sid = f"s{os.getpid()}-{len(SESSIONS)}"
            SESSIONS[sid] = {"id": sid, "cost": 0.0, "is_busy": False}
            return self.reply(200, SESSIONS[sid])
        if tail == "/agent":
            threading.Thread(target=run, args=(body["session_id"], body["run_id"], body["prompt"]), daemon=True).start()
            return self.reply(202)
        if tail.endswith("/cancel"):
            CANCELLED.add(tail.split("/")[3])
        return self.reply(200)


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    request_queue_size = 32


assert sys.argv[1:3] == ["server", "--host"], sys.argv
Server(sys.argv[3].removeprefix("unix://"), Handler).serve_forever()
