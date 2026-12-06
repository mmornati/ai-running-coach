# ai-running-coach — tableau de bord en conteneur (lecture seule).
#
# Le workspace est monté en lecture seule sur /workspace ; l'index vit en mémoire
# (--memory) et se reconstruit au démarrage. Aucune authentification propre :
# le conteneur se place derrière un reverse proxy qui en a une.
# Voir docs/dashboard/docker.md et deploy/dashboard/.
FROM python:3.12-alpine

LABEL org.opencontainers.image.title="ai-running-coach-dashboard" \
      org.opencontainers.image.description="Tableau de bord ai-running-coach (lecture seule)" \
      org.opencontainers.image.source="https://github.com/mmornati/ai-running-coach" \
      org.opencontainers.image.licenses="MIT"

# tzdata : sans lui, TZ est ignoré et « aujourd'hui » bascule à minuit UTC.
RUN apk add --no-cache tzdata

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    ARC_DASHBOARD_LISTEN=0.0.0.0

WORKDIR /app
COPY scripts/ scripts/
COPY web/ web/
COPY config/ config/
COPY VERSION VERSION
# Version affichée (scripts/arc_version.py lit VERSION : l'image n'a pas de .git). Le fichier du
# dépôt peut retarder d'une release ; scripts/update-docker.sh passe `git describe` du moteur.
# Vide : le fichier du dépôt reste tel quel (publish.yml le réécrit déjà depuis le tag).
ARG ARC_VERSION=""
RUN if [ -n "$ARC_VERSION" ]; then printf '%s\n' "${ARC_VERSION#v}" > VERSION; fi
# COPY garde les droits de l'hôte : un `git pull` lancé avec un umask 077 laisse
# des fichiers en 600, illisibles par l'utilisateur 1000 (« Permission denied »
# au démarrage). Le moteur est en lecture pour tous dans l'image.
RUN chmod -R a+rX /app

# Utilisateur non root ; remplacé par `user:` dans compose pour lire le
# workspace de l'hôte avec son propriétaire.
USER 1000:1000
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=4)"]

# Révision git du moteur (passée par scripts/update-docker.sh) : c'est elle qui dit si le
# conteneur tourne la version du dépôt. En dernier, pour ne pas invalider le cache des couches.
ARG ARC_REVISION=""
LABEL org.opencontainers.image.revision="$ARC_REVISION"

ENTRYPOINT ["python3", "/app/scripts/arc_serve.py", "--workspace", "/workspace", "--memory", "--port", "8765"]
