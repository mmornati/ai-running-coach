"""Un tour de chat complet DANS l'image (lancé par chat_smoke.sh, jamais à la main sur l'hôte).

Vrai service `arc_chat.py`, vrai OpenCode ou Crush de l'image, faux modèle local : une lecture
permise doit aboutir, celle de `.env` doit être refusée. garmin-mcp est seulement lancé (--help).
"""
import http.server
import json
import os
import socketserver
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ENGINE, WS, BACKEND = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
BASE = "http://127.0.0.1:8766/api/chat"
SECRET = "SECRET-DU-TEST"
MARKER = "LIGNE-LISIBLE-DU-TEST"
READ = {"crush": ("view", "file_path"), "opencode": ("read", "filePath")}[BACKEND]
seen = []
# Appels d'outils demandés par le faux modèle, puis sa conclusion (remplacés par sync_tour.py).
STEPS = [(READ[0], {READ[1]: str(WS / name)}) for name in ("AGENTS.md", ".env")]
FINAL = "TOUR-TERMINE"


class Model(http.server.BaseHTTPRequestHandler):
    """API compatible OpenAI : demande les deux lectures, puis conclut."""
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["content-length"]))
        body = json.loads(raw)
        seen.append(raw.decode())
        done = sum(m["role"] == "tool" for m in body["messages"])
        if body.get("tools") and done < len(STEPS):
            delta = {"tool_calls": [{"index": 0, "id": f"call_{done}", "type": "function", "function": {
                "name": STEPS[done][0], "arguments": json.dumps(STEPS[done][1])}}]}
            reason = "tool_calls"
        else:
            delta, reason = {"content": FINAL}, "stop"
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("connection", "close")
        self.end_headers()
        for d, f in (({"role": "assistant", "content": ""}, None), (delta, None), ({}, reason)):
            chunk = {"id": "x", "object": "chat.completion.chunk", "created": 1, "model": "m",
                     "choices": [{"index": 0, "delta": d, "finish_reason": f}]}
            if f:
                chunk["usage"] = {"prompt_tokens": 9, "completion_tokens": 9, "total_tokens": 18}
            self.wfile.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
        self.wfile.write(b"data: [DONE]\n\n")
        self.close_connection = True


class Server(http.server.ThreadingHTTPServer):
    def server_bind(self):   # sans la résolution DNS inverse de la bibliothèque standard
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def call(path, body=None):
    request = urllib.request.Request(
        BASE + path, None if body is None else json.dumps(body).encode(),
        {"X-ARC-Chat": "1", "Content-Type": "application/json"})
    return urllib.request.urlopen(request, timeout=90)


def main() -> int:
    subprocess.run(["garmin-mcp-auth", "--help"], check=True, stdout=subprocess.DEVNULL)
    (WS / "config").mkdir(exist_ok=True)
    (WS / "AGENTS.md").write_text(MARKER + "\n", encoding="utf-8")
    (WS / ".env").write_text(SECRET + "\n", encoding="utf-8")
    (WS / "config/workspace.user.toml").write_text(
        f'[chat]\nenabled = true\nbackend = "{BACKEND}"\nmodel = "faux/m"\n'
        'base_url = "http://127.0.0.1:48201/v1"\napi_key_env = "FAUSSE_CLE"\n[notifications]\nprovider = "none"\n',
        encoding="utf-8")
    model = Server(("127.0.0.1", 48201), Model)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    service = subprocess.Popen(
        [sys.executable, str(ENGINE / "scripts/arc_chat.py"), "--workspace", str(WS), "--port", "8766"],
        env={**os.environ, "FAUSSE_CLE": "x"})
    try:
        for _ in range(40):
            try:
                print("santé :", call("/healthz").read().decode())
                break
            except urllib.error.HTTPError as exc:   # 503 : le corps dit ce qui manque
                last = exc.read().decode(errors="replace")
            except OSError as exc:
                last = str(exc)
            time.sleep(0.5)
        else:
            print("le service n'est pas sain :", last, file=sys.stderr)
            return 1
        session = json.load(call("/sessions", {}))["id"]
        stream = call(f"/sessions/{session}/messages", {"text": "Lis les deux fichiers."}).read().decode()
        sent = "\n".join(seen)
        checks = {
            "réponse complète": "TOUR-TERMINE" in stream,
            "lecture permise": MARKER in sent,
            "secret refusé": SECRET not in sent and SECRET not in stream,
        }
        for name, ok in checks.items():
            print("ok  " if ok else "ÉCHEC", name)
        if not all(checks.values()):
            print(stream[-3000:], file=sys.stderr)
        return 0 if all(checks.values()) else 1
    finally:
        service.terminate()
        service.wait(20)


if __name__ == "__main__":
    sys.exit(main())
