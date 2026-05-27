# ──────────────────────────────────────────────────────────────
# Containerfile para el asistente de voz local
# Target: Fedora Silverblue 43 + Podman
# ──────────────────────────────────────────────────────────────
FROM fedora:43

# Instalar dependencias del sistema
RUN dnf install -y \
    python3.13 \
    pipewire \
    pipewire-utils \
    pipewire-pulseaudio \
    pipewire-devel \
    pulseaudio-utils \
    ffmpeg \
    libnotify \
    opus \
    portaudio-devel \
    && dnf clean all

# Copiar uv desde la imagen oficial (para gestión de dependencias)
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /app

# Copiar definición del proyecto
COPY pyproject.toml README.md ./
COPY voice_assistant/ voice_assistant/

# Instalar dependencias Python con uv (usando wheels CPU de PyTorch)
RUN uv sync --no-dev --python python3.13

# Volumen para datos persistentes (modelos, etc.)
VOLUME /data

# Ruta de almacenamiento dentro del contenedor
ENV STORAGE_PATH=/data

# Entrypoint usando el Python del venv
ENTRYPOINT ["/app/.venv/bin/python", "-m", "voice_assistant"]

# Comando por defecto: iniciar el servicio demonio
CMD ["serve"]
