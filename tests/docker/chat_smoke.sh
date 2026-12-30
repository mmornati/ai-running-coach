#!/usr/bin/env bash
# Vérifie une image du chat : un tour complet, hors réseau, avec les droits du compose.
#   tests/docker/chat_smoke.sh IMAGE crush|opencode
# HOME et l'utilisateur ne sont PAS ceux de la construction : l'image doit servir n'importe quel hôte.
set -euo pipefail
image="$1" backend="$2"
engine="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
tmp="$(mktemp -d "${TMPDIR:-/tmp}/arc-chat-smoke.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/workspace" "$tmp/tokens"
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges:true \
    --memory 2g --memory-swap 2g --user "$(id -u):$(id -g)" -e HOME=/home/athlete \
    -v "$engine:/moteur:ro" -v "$tmp/workspace:/home/athlete/coach" \
    -v "$tmp/tokens:/home/athlete/.garminconnect" -w /home/athlete/coach \
    "$image" python3 /moteur/tests/docker/chat_tour.py /moteur /home/athlete/coach "$backend"
