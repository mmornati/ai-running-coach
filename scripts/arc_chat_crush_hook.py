#!/usr/bin/env python3
"""Hook `PreToolUse` du backend `crush` : demande au service du chat si un outil peut s'exécuter.

Crush lance ce script avant CHAQUE appel d'outil (sous-processus, JSON sur l'entrée standard). Il ne
décide rien : il transmet l'appel au service (`arc_chat_crush.py`) par la socket Unix donnée en
argument et attend la réponse, y compris pendant toute la durée d'une carte d'approbation.

Fermé par défaut : service injoignable, réponse illisible ou vide -> code 2, l'outil est bloqué.
Bibliothèque standard uniquement ; lancé par `python3 -I` (rien n'est importé du workspace).
"""

import json
import socket
import sys

UNAVAILABLE = "Refusé : le contrôle des permissions du coach est injoignable. N'insiste pas ; dis-le à l'athlète."


def ask(path: str, payload: bytes) -> dict:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.connect(path)
        sock.sendall(payload)
        sock.shutdown(socket.SHUT_WR)
        chunks = []
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
    return json.loads(b"".join(chunks))


def main() -> int:
    try:
        answer = ask(sys.argv[1], sys.stdin.buffer.read())
        if answer.get("decision") == "allow":
            out = {"decision": "allow"}
            if answer.get("updated_input"):
                out["updated_input"] = answer["updated_input"]
            print(json.dumps(out))
            return 0
        print(answer.get("reason") or UNAVAILABLE, file=sys.stderr)
    except Exception:  # noqa: BLE001 — toute panne vaut refus
        print(UNAVAILABLE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
