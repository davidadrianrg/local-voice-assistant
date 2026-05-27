#!/usr/bin/env python3
"""Listener de atajo de teclado para el asistente de voz.

Se ejecuta en el **host** (NO dentro del contenedor) y escucha la
combinación Ctrl+Shift+Z para alternar el estado del asistente enviando
un comando ``toggle`` al contenedor via ``podman exec``.

Requiere: pynput, notify-send (libnotify).
"""
from __future__ import annotations

import logging
import signal
import subprocess
import sys
import threading
import time

logger = logging.getLogger(__name__)

# Nombre del contenedor
CONTAINER_NAME = "local-voice-assistant"

# Comando para enviar toggle al contenedor
TOGGLE_CMD = [
    "podman",
    "exec",
    CONTAINER_NAME,
    "python",
    "-m",
    "voice_assistant",
    "toggle",
]

# Debounce para evitar activaciones rápidas
DEBOUNCE_SEC = 0.3

# Íconos para notificaciones
ICON_ACTIVE = "microphone-sensitivity-high"
ICON_INACTIVE = "microphone-sensitivity-muted"


def setup_logging() -> None:
    """Configurar logging básico."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stderr,
    )


def send_toggle() -> dict:
    """Ejecutar ``podman exec`` para enviar toggle al contenedor.

    Returns:
        Diccionario con la respuesta del servicio.
    """
    try:
        result = subprocess.run(
            TOGGLE_CMD,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0 and result.stdout.strip():
            import json
            return json.loads(result.stdout.strip())
        else:
            return {"ok": False, "error": result.stderr.strip() or "Sin respuesta"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Tiempo de espera agotado al comunicarse con el contenedor"}
    except FileNotFoundError:
        return {"ok": False, "error": "'podman' no encontrado. ¿Está instalado?"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def show_notification(message: str, icon: str = "dialog-information") -> None:
    """Mostrar una notificación de escritorio con notify-send.

    Args:
        message: Texto de la notificación.
        icon: Nombre del icono (de freedesktop icon theme).
    """
    try:
        subprocess.run(
            [
                "notify-send",
                "--app-name=Asistente de Voz",
                "--icon=" + icon,
                "Asistente de Voz",
                message,
            ],
            capture_output=True,
            timeout=5,
        )
    except Exception:
        # Notificaciones son opcionales, no fallar si no hay display
        pass


def main() -> None:
    """Función principal: bloqueante, para uso con systemd."""
    setup_logging()

    logger.info("Hotkey listener iniciado. Ctrl+Shift+Z = toggle asistente.")

    shutdown_event = threading.Event()
    last_toggle_time = 0.0
    _lock = threading.Lock()

    def on_activate() -> None:
        """Callback cuando se presiona Ctrl+Shift+Z."""
        nonlocal last_toggle_time

        now = time.time()
        with _lock:
            if now - last_toggle_time < DEBOUNCE_SEC:
                logger.debug("Debounce: ignorando pulsación rápida.")
                return
            last_toggle_time = now

        logger.info("Ctrl+Shift+Z detectado. Enviando toggle...")

        response = send_toggle()

        if response.get("ok"):
            state = response.get("state", "unknown")
            msg = response.get("message", "")
            if state == "listening":
                logger.info("Asistente ACTIVADO.")
                show_notification(
                    f"🎤 {msg or 'Asistente activado'}",
                    icon=ICON_ACTIVE,
                )
            else:
                logger.info("Asistente DESACTIVADO.")
                show_notification(
                    f"🔇 {msg or 'Asistente desactivado'}",
                    icon=ICON_INACTIVE,
                )
        else:
            error = response.get("error", "Error desconocido")
            logger.warning("Error al toggle: %s", error)
            show_notification(f"⚠️ {error}", icon="dialog-warning")

    def signal_handler(signum: int, frame: object) -> None:
        """Manejador de señales para apagado limpio."""
        sig_name = signal.Signals(signum).name
        logger.info("Señal %s recibida, deteniendo listener...", sig_name)
        shutdown_event.set()

    # Registrar señales
    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)

    try:
        from pynput import keyboard

        # Combinación Ctrl+Shift+Z
        hotkey = keyboard.HotKey(
            keyboard.HotKey.parse("<ctrl>+<shift>+z"),
            on_activate,
        )

        def on_press(key) -> None:  # type: ignore[override]
            """Callback para cada pulsación de tecla."""
            if shutdown_event.is_set():
                raise keyboard.Listener.StopException  # type: ignore[attr-defined]
            try:
                hotkey.press(key)
            except Exception as exc:
                logger.error("Error en hotkey.press: %s", exc)

        def on_release(key: keyboard.KeyCode | keyboard.Key) -> None:
            """Callback para cada liberación de tecla."""
            try:
                hotkey.release(key)
            except Exception as exc:
                logger.error("Error en hotkey.release: %s", exc)

        logger.info("Escuchando Ctrl+Shift+Z...")

        with keyboard.Listener(on_press=on_press, on_release=on_release) as listener:
            shutdown_event.wait()
            listener.stop()

    except ImportError:
        logger.error(
            "La biblioteca 'pynput' no está instalada. "
            "Instálala con: pip install pynput  (o  uv pip install pynput)"
        )
        sys.exit(1)
    except Exception as exc:
        logger.error("Error al iniciar el hotkey listener: %s", exc)
        sys.exit(1)

    logger.info("Hotkey listener detenido.")


if __name__ == "__main__":
    main()
