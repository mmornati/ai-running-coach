# ai-running-coach — chat avec le coach en conteneur, en deux variantes :
#
#   docker build --target crush deploy/chat       # Crush + garmin-mcp (peu de mémoire)
#   docker build --target opencode deploy/chat    # OpenCode + garmin-mcp (défaut sans --target)
#
# La variante doit correspondre à [chat].backend du workspace (ARC_CHAT_BACKEND dans .env).
#
# L'image n'apporte que l'outillage. Le moteur (ce dépôt) et le workspace sont montés
# depuis l'hôte AUX MÊMES CHEMINS, parce que le workspace pointe vers le moteur par liens
# symboliques absolus (skills/, agents/). Les outils sont dans /opt, lisibles par tous :
# le dossier personnel (HOME, jetons Garmin sous ~/.garminconnect) et l'utilisateur se
# choisissent au lancement (`environment` et `user` du compose), pas à la construction.
# Voir deploy/dashboard/compose.chat.yaml et docs/dashboard/chat.md.

# Gardés alignés sur install.sh (GARMIN_MCP_REF), scripts/arc_chat_opencode.py
# (OPENCODE_TESTED_VERSION) et scripts/arc_chat_crush.py (CRUSH_TESTED_VERSION) —
# vérifié par tests/install/test_chat_container.py.

# --- Téléchargements : git, curl et uv ne vont pas dans l'image finale -----------------
FROM python:3.12-slim-trixie AS outils
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl git \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /usr/local/bin/uv
SHELL ["/bin/bash", "-euo", "pipefail", "-c"]

FROM outils AS garmin
ARG GARMIN_MCP_REF=git+https://github.com/Taxuspt/garmin_mcp@cfc5d799ab0f165e837f1188a1d093c65838aaf7
# Même Python que l'image finale : l'environnement de garmin-mcp y pointe par lien.
RUN UV_TOOL_DIR=/opt/tools UV_TOOL_BIN_DIR=/opt/bin UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    uv tool install --no-cache --python /usr/local/bin/python3.12 --with fitparse "$GARMIN_MCP_REF"

FROM outils AS binaire-crush
ARG CRUSH_VERSION=1.2.1
# Sommes de contrôle publiées avec la version (checksums.txt), à changer avec elle.
ARG CRUSH_SHA256_X86_64=08ce8cb885c354d0a6585b48e6cfc188229b192efe31547581cd55a3827908f3
ARG CRUSH_SHA256_ARM64=988af6b6c4919405dd599a90b8c7abe51bfc1466cb4cc2fa5589dc43d1055207
RUN case "$(uname -m)" in \
        x86_64) arch=x86_64; sum="$CRUSH_SHA256_X86_64" ;; \
        aarch64) arch=arm64; sum="$CRUSH_SHA256_ARM64" ;; \
        *) echo "architecture non prise en charge : $(uname -m)" >&2; exit 1 ;; \
    esac; \
    curl -fsSL -o /tmp/crush.tar.gz "https://github.com/charmbracelet/crush/releases/download/v${CRUSH_VERSION}/crush_${CRUSH_VERSION}_Linux_${arch}.tar.gz"; \
    echo "$sum  /tmp/crush.tar.gz" | sha256sum -c -; \
    mkdir -p /opt/bin; \
    tar -xzf /tmp/crush.tar.gz -C /opt/bin --no-same-owner --strip-components=1 "crush_${CRUSH_VERSION}_Linux_${arch}/crush"; \
    /opt/bin/crush --version

FROM outils AS binaire-opencode
ARG OPENCODE_VERSION=1.19.6
# Empreintes des archives (champ « digest » de la release GitHub), à changer avec la version.
ARG OPENCODE_SHA256_X64=47734e08968b30cc22a0bffb6d9feeed76ad4aa743213a12122040392d09a057
ARG OPENCODE_SHA256_ARM64=5b68c1f4c5e75b4134e664cc8f36d634d64208d4fcfe5bcf3b48bab699c2dbac
RUN case "$(uname -m)" in \
        x86_64) arch=x64; sum="$OPENCODE_SHA256_X64" ;; \
        aarch64) arch=arm64; sum="$OPENCODE_SHA256_ARM64" ;; \
        *) echo "architecture non prise en charge : $(uname -m)" >&2; exit 1 ;; \
    esac; \
    curl -fsSL -o /tmp/opencode.tar.gz "https://github.com/anomalyco/opencode/releases/download/v${OPENCODE_VERSION}/opencode-linux-${arch}.tar.gz"; \
    echo "$sum  /tmp/opencode.tar.gz" | sha256sum -c -; \
    mkdir -p /opt/bin; \
    tar -xzf /tmp/opencode.tar.gz -C /opt/bin --no-same-owner opencode; \
    /opt/bin/opencode --version

# --- Socle commun aux deux variantes ----------------------------------------------------
FROM python:3.12-slim-trixie AS socle
LABEL org.opencontainers.image.source="https://github.com/mmornati/ai-running-coach" \
      org.opencontainers.image.licenses="MIT"
# tzdata : sans lui TZ est ignoré. git et ssh : la synchronisation planifiée versionne le workspace.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git openssh-client tzdata \
    && rm -rf /var/lib/apt/lists/*
COPY --from=garmin /opt /opt

# Valeurs par défaut seulement : le compose fixe HOME et l'utilisateur au lancement. Les
# arguments restent pour les compose existants, qui les passent à la construction.
ARG ARC_HOME=/home/coach
ARG ARC_UID=1000
ARG ARC_GID=1000
ENV HOME=$ARC_HOME \
    PATH=/opt/bin:/usr/local/bin:/usr/bin:/bin \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
# Compte nommé : ssh refuse de démarrer pour un UID absent de /etc/passwd.
RUN (getent group "$ARC_GID" >/dev/null || /usr/sbin/groupadd -g "$ARC_GID" coach) \
    && (getent passwd "$ARC_UID" >/dev/null || /usr/sbin/useradd -M -u "$ARC_UID" -g "$ARC_GID" -d "$HOME" -s /usr/sbin/nologin coach)
RUN mkdir -p "$HOME/.garminconnect" "$HOME/.local/share/opencode" \
    && chown -R "$ARC_UID:$ARC_GID" "$HOME" \
    && chmod 700 "$HOME/.garminconnect"
USER $ARC_UID:$ARC_GID
EXPOSE 8766

# /healthz n'est accepté que depuis la boucle locale ; 503 si l'outil ou la clé manquent.
HEALTHCHECK --interval=60s --timeout=20s --start-period=30s --retries=3 \
    CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8766/api/chat/healthz', timeout=15)"]

# --- Variantes (la dernière est celle d'une construction sans --target) -------------------
FROM socle AS crush
LABEL org.opencontainers.image.title="ai-running-coach-chat (crush)" \
      org.opencontainers.image.description="Chat avec le coach ai-running-coach, backend Crush" \
      org.opencontainers.image.licenses="MIT AND FSL-1.1-MIT"
COPY --from=binaire-crush /opt/bin/crush /opt/bin/crush
# Révision git du moteur (passée par scripts/update-docker.sh) : c'est elle qui dit si le
# conteneur tourne la version du dépôt.
ARG ARC_REVISION=""
LABEL org.opencontainers.image.revision="$ARC_REVISION"

FROM socle AS opencode
LABEL org.opencontainers.image.title="ai-running-coach-chat (opencode)" \
      org.opencontainers.image.description="Chat avec le coach ai-running-coach, backend OpenCode"
# XDG_* : au moindre appel, même --version, OpenCode crée ses dossiers. HOME n'est pas forcément
# inscriptible (dossier de l'hôte, dont seuls des sous-dossiers sont montés). Le backend remplace
# ces chemins par ceux du workspace pour les vraies conversations.
ENV OPENCODE_DISABLE_AUTOUPDATE=1 \
    XDG_CONFIG_HOME=/tmp/opencode/config \
    XDG_DATA_HOME=/tmp/opencode/data \
    XDG_STATE_HOME=/tmp/opencode/state \
    XDG_CACHE_HOME=/tmp/opencode/cache
COPY --from=binaire-opencode /opt/bin/opencode /opt/bin/opencode
ARG ARC_REVISION=""
LABEL org.opencontainers.image.revision="$ARC_REVISION"
