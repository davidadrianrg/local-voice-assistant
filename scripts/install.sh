#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────────
# install.sh — Instalador del asistente de voz local
#
# - Crea directorios de datos
# - Instala el servicio systemd (Quadlet)
# - Registra el atajo de teclado Ctrl+Shift+Z en GNOME
# - Opcionalmente construye la imagen del contenedor (--build)
# ──────────────────────────────────────────────────────────────
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

CONTAINER_NAME="local-voice-assistant"
DATA_DIR="$HOME/local-voice-assistant-data"
QUADLET_DIR="$HOME/.config/containers/systemd"
HOTKEY_INSTALL_DIR="$HOME/.local/bin"
HOTKEY_SCRIPT="hotkey_controller.sh"
KEYBINDING="<Ctrl><Shift>z"

# Colores
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

info() { echo -e "${GREEN}[✓]${NC} $1"; }
warn() { echo -e "${YELLOW}[!]${NC} $1"; }

# ──────────────────────────────────────────────────────────────
# 1. Opción --build
# ──────────────────────────────────────────────────────────────
if [[ "${1:-}" == "--build" ]]; then
    info "Construyendo imagen del contenedor..."
    podman build -t "$CONTAINER_NAME" "$PROJECT_DIR"
fi

# ──────────────────────────────────────────────────────────────
# 2. Crear directorios de datos
# ──────────────────────────────────────────────────────────────
info "Creando directorios de datos en $DATA_DIR..."
mkdir -p "$DATA_DIR"/{models,audio}

# ──────────────────────────────────────────────────────────────
# 3. Crear archivo de entorno si no existe
# ──────────────────────────────────────────────────────────────
ENV_FILE="$HOME/.local/share/local-voice-assistant/env"
if [[ ! -f "$ENV_FILE" ]]; then
    mkdir -p "$(dirname "$ENV_FILE")"
    cat > "$ENV_FILE" <<'EOF'
# Configuración del asistente de voz local
# Edita este archivo con tus valores

LLM_API_KEY=sk-tu-clave-aqui
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
WHISPER_MODEL=small
TTS_VOICE=af_heart
EOF
    chmod 600 "$ENV_FILE"
    warn "Archivo de entorno creado en $ENV_FILE — edítalo con tu API key."
else
    info "Archivo de entorno ya existe: $ENV_FILE"
fi

# ──────────────────────────────────────────────────────────────
# 4. Instalar servicio systemd (Quadlet)
# ──────────────────────────────────────────────────────────────
info "Instalando servicio systemd (Quadlet)..."
mkdir -p "$QUADLET_DIR"
cp "$PROJECT_DIR/systemd/local-voice-assistant.container" "$QUADLET_DIR/"

systemctl --user daemon-reload
info "Servicio systemd instalado."

# ──────────────────────────────────────────────────────────────
# 5. Instalar script de hotkey en ~/.local/bin
# ──────────────────────────────────────────────────────────────
info "Instalando script de hotkey en $HOTKEY_INSTALL_DIR..."
mkdir -p "$HOTKEY_INSTALL_DIR"
cp "$SCRIPT_DIR/$HOTKEY_SCRIPT" "$HOTKEY_INSTALL_DIR/$HOTKEY_SCRIPT"
chmod +x "$HOTKEY_INSTALL_DIR/$HOTKEY_SCRIPT"

# ──────────────────────────────────────────────────────────────
# 6. Registrar atajo de teclado en GNOME
# ──────────────────────────────────────────────────────────────
info "Registrando atajo de teclado Ctrl+Shift+Z en GNOME..."

KEYBINDING_PATH="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/local-voice-assistant/"
KEYBINDING_SCHEMA="org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
KEYBINDING_BASE="org.gnome.settings-daemon.plugins.media-keys"

# Obtener lista actual de custom keybindings
current_bindings=$(gsettings get "$KEYBINDING_BASE" custom-keybindings 2>/dev/null || echo "@as []")

# Añadir nuestro binding si no está ya
if [[ "$current_bindings" != *"$KEYBINDING_PATH"* ]]; then
    if [[ "$current_bindings" == "@as []" ]]; then
        new_bindings="['$KEYBINDING_PATH']"
    else
        # Quitar el ] final, añadir coma y nuestro path
        new_bindings="${current_bindings%]*}, '$KEYBINDING_PATH']"
    fi
    gsettings set "$KEYBINDING_BASE" custom-keybindings "$new_bindings"
fi

# Configurar el atajo
gsettings set "$KEYBINDING_SCHEMA:$KEYBINDING_PATH" name "Toggle Asistente de Voz"
gsettings set "$KEYBINDING_SCHEMA:$KEYBINDING_PATH" command "$HOTKEY_INSTALL_DIR/$HOTKEY_SCRIPT"
gsettings set "$KEYBINDING_SCHEMA:$KEYBINDING_PATH" binding "$KEYBINDING"

info "Atajo Ctrl+Shift+Z registrado."

# ──────────────────────────────────────────────────────────────
# 7. Iniciar servicio
# ──────────────────────────────────────────────────────────────
info "Iniciando servicio..."

# Los servicios Quadlet se habilitan automáticamente via [Install] WantedBy.
# Solo necesitamos iniciarlos manualmente la primera vez.
systemctl --user daemon-reload
systemctl --user start local-voice-assistant.service 2>/dev/null || \
    warn "No se pudo iniciar el servicio. Inícialo con: systemctl --user start local-voice-assistant.service"

echo ""
info "¡Instalación completa!"
echo "  • Atajo: Ctrl+Shift+Z (toggle asistente)"
echo "  • Datos: $DATA_DIR"
echo "  • Config: $ENV_FILE"
echo "  • Logs: journalctl --user -u local-voice-assistant.service -f"
