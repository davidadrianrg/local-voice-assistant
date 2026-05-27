#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────────
# hotkey_controller.sh — Toggle del asistente de voz via podman exec
#
# Se ejecuta en el HOST cuando el usuario presiona el atajo de teclado
# configurado en GNOME (Ctrl+Shift+Z). No requiere dependencias Python.
# ──────────────────────────────────────────────────────────────
set -euo pipefail

CONTAINER_NAME="local-voice-assistant"
APP_NAME="Asistente de Voz"
ICON_ACTIVE="microphone-sensitivity-high"
ICON_INACTIVE="microphone-sensitivity-muted"
ICON_ERROR="dialog-warning"

notify() {
    local message="$1"
    local icon="${2:-dialog-information}"
    notify-send --app-name="$APP_NAME" --icon="$icon" "$APP_NAME" "$message" 2>/dev/null || true
}

# Verificar que el contenedor está corriendo
if ! podman container exists "$CONTAINER_NAME" 2>/dev/null; then
    notify "⚠️ El contenedor no está corriendo. Inicia el servicio primero." "$ICON_ERROR"
    exit 1
fi

# Enviar toggle al contenedor
response=$(podman exec "$CONTAINER_NAME" /app/.venv/bin/python -m voice_assistant toggle 2>/dev/null) || {
    notify "⚠️ Error al comunicarse con el contenedor." "$ICON_ERROR"
    exit 1
}

# Parsear respuesta JSON
state=$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('state',''))" 2>/dev/null || echo "")
message=$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('message',''))" 2>/dev/null || echo "")
ok=$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('ok',''))" 2>/dev/null || echo "")

if [[ "$ok" == "True" ]]; then
    if [[ "$state" == "listening" ]]; then
        notify "🎤 ${message:-Asistente activado}" "$ICON_ACTIVE"
    else
        notify "🔇 ${message:-Asistente desactivado}" "$ICON_INACTIVE"
    fi
else
    error=$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('error','Error desconocido'))" 2>/dev/null || echo "Error desconocido")
    notify "⚠️ $error" "$ICON_ERROR"
    exit 1
fi
