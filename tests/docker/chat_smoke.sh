#!/usr/bin/env bash
# Vérifie une image du chat, hors réseau, avec les droits du compose : un tour de chat complet, ou une
# synchronisation planifiée complète (« sync »).
#   tests/docker/chat_smoke.sh IMAGE crush|opencode|sync
# HOME et l'utilisateur ne sont PAS ceux de la construction : l'image doit servir n'importe quel hôte.
set -euo pipefail
image="$1" backend="$2" tour="chat_tour.py"
[[ "$backend" != "sync" ]] || tour="sync_tour.py"
engine="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
tmp="$(mktemp -d "${TMPDIR:-/tmp}/arc-chat-smoke.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/workspace" "$tmp/tokens"
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges:true \
    --memory 2g --memory-swap 2g --user "$(id -u):$(id -g)" -e HOME=/home/athlete \
    -v "$engine:/moteur:ro" -v "$tmp/workspace:/home/athlete/coach" \
    -v "$tmp/tokens:/home/athlete/.garminconnect" -w /home/athlete/coach \
    "$image" python3 "/moteur/tests/docker/$tour" /moteur /home/athlete/coach "$backend"
