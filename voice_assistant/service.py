"""Servicio demonio del asistente de voz.

Gestiona el ciclo de vida del asistente y expone un socket Unix para
recibir comandos externos (toggle, status, history, clear_history).
"""
from __future__ import annotations

import json
import logging
import os
import signal
import socket
import threading
from enum import Enum
from pathlib import Path
from typing import Optional

from .config import AppConfig
from .pipeline import VoicePipeline

logger = logging.getLogger(__name__)


class ServiceState(str, Enum):
    """Estados posibles del servicio."""

    STOPPED = "stopped"
    LISTENING = "listening"


class AssistantService:
    """Servicio demonio del asistente de voz.

    Args:
        config: Configuración de la aplicación.
        socket_path: Ruta del socket Unix para comandos.
    """

    def __init__(
        self,
        config: AppConfig,
        socket_path: str = "/tmp/local-voice-assistant.sock",
    ) -> None:
        self.config = config
        self.socket_path = socket_path

        # Estado del servicio
        self._state = ServiceState.STOPPED
        self._pipeline = VoicePipeline(config)

        # Hilo del pipeline
        self._pipeline_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

        # Socket del servidor
        self._server_socket: Optional[socket.socket] = None
        self._running = threading.Event()

    # ------------------------------------------------------------------
    # Propiedades
    # ------------------------------------------------------------------

    @property
    def state(self) -> ServiceState:
        """Estado actual del servicio."""
        with self._lock:
            return self._state

    # ------------------------------------------------------------------
    # Ciclo de vida del servicio
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Iniciar el servicio demonio."""
        self.config.ensure_dirs()
        self._running.set()

        # Mensaje de listo en stdout (para podman logs)
        print("🎤 Asistente de voz listo. Esperando comandos en", self.socket_path)
        logger.info("Servicio iniciado. Socket: %s", self.socket_path)

        # Limpiar socket anterior si existe
        if os.path.exists(self.socket_path):
            os.unlink(self.socket_path)

        # Crear socket Unix
        self._server_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server_socket.bind(self.socket_path)
        self._server_socket.listen(5)
        self._server_socket.settimeout(1.0)

        # Registrar señales para apagado limpio
        signal.signal(signal.SIGTERM, self._signal_handler)
        signal.signal(signal.SIGINT, self._signal_handler)

        # Bucle principal de aceptación de conexiones
        try:
            while self._running.is_set():
                try:
                    conn, _ = self._server_socket.accept()
                    threading.Thread(
                        target=self._handle_connection,
                        args=(conn,),
                        daemon=True,
                    ).start()
                except socket.timeout:
                    continue
        except Exception as exc:
            if self._running.is_set():
                logger.error("Error en el bucle principal: %s", exc)
        finally:
            self._cleanup()

    def stop(self) -> None:
        """Detener el servicio."""
        logger.info("Deteniendo servicio...")
        self._running.clear()

        # Detener el pipeline si está corriendo
        if self._pipeline.is_running:
            self._pipeline.stop()

        # Esperar a que termine el hilo del pipeline
        if self._pipeline_thread is not None and self._pipeline_thread.is_alive():
            self._pipeline_thread.join(timeout=10)
            logger.info("Hilo del pipeline finalizado.")

    # ------------------------------------------------------------------
    # Manejador de señales
    # ------------------------------------------------------------------

    def _signal_handler(self, signum: int, frame: object) -> None:
        """Manejador de señales para apagado limpio."""
        sig_name = signal.Signals(signum).name
        logger.info("Señal %s recibida, deteniendo servicio...", sig_name)
        self.stop()

    # ------------------------------------------------------------------
    # Manejo de conexiones
    # ------------------------------------------------------------------

    def _handle_connection(self, conn: socket.socket) -> None:
        """Manejar una conexión entrante.

        Lee un comando JSON y envía la respuesta JSON.
        """
        try:
            data = conn.recv(4096)
            if not data:
                conn.close()
                return

            try:
                command = json.loads(data.decode("utf-8").strip())
            except json.JSONDecodeError:
                response = {"ok": False, "error": "Comando JSON inválido"}
                conn.send(json.dumps(response).encode("utf-8"))
                conn.close()
                return

            cmd = command.get("command", "")
            logger.debug("Comando recibido: %s", cmd)

            response = self._dispatch_command(cmd)

            conn.send(json.dumps(response).encode("utf-8"))
        except Exception as exc:
            logger.error("Error manejando conexión: %s", exc)
            try:
                conn.send(json.dumps({"ok": False, "error": str(exc)}).encode("utf-8"))
            except Exception:
                pass
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Despacho de comandos
    # ------------------------------------------------------------------

    def _dispatch_command(self, cmd: str) -> dict:
        """Despachar un comando y devolver la respuesta.

        Args:
            cmd: Nombre del comando (toggle, status, history, clear_history).

        Returns:
            Diccionario de respuesta JSON.
        """
        if cmd == "toggle":
            return self._cmd_toggle()
        elif cmd == "status":
            return self._cmd_status()
        elif cmd == "history":
            return self._cmd_history()
        elif cmd == "clear_history":
            return self._cmd_clear_history()
        else:
            return {"ok": False, "error": f"Comando desconocido: {cmd}"}

    def _cmd_toggle(self) -> dict:
        """Alternar entre LISTENING y STOPPED."""
        with self._lock:
            if self._state == ServiceState.STOPPED:
                # Iniciar pipeline
                if self._pipeline_thread is not None and self._pipeline_thread.is_alive():
                    return {"ok": False, "error": "Pipeline ya está corriendo"}

                self._state = ServiceState.LISTENING
                self._pipeline_thread = threading.Thread(
                    target=self._pipeline.run_conversation_loop,
                    daemon=True,
                    name="voice-pipeline",
                )
                self._pipeline_thread.start()
                logger.info("Pipeline iniciado (toggle ON).")
                return {"ok": True, "state": "listening", "message": "Asistente activado"}
            else:
                # Detener pipeline
                self._pipeline.stop()
                self._state = ServiceState.STOPPED

                if self._pipeline_thread is not None and self._pipeline_thread.is_alive():
                    self._pipeline_thread.join(timeout=10)

                logger.info("Pipeline detenido (toggle OFF).")
                return {"ok": True, "state": "stopped", "message": "Asistente desactivado"}

    def _cmd_status(self) -> dict:
        """Devolver el estado actual del servicio."""
        with self._lock:
            state = self._state.value
        return {"ok": True, "state": state}

    def _cmd_history(self) -> dict:
        """Devolver el historial de conversación."""
        history = self._pipeline.llm.get_history()
        return {"ok": True, "history": history, "count": len(history)}

    def _cmd_clear_history(self) -> dict:
        """Limpiar el historial de conversación."""
        self._pipeline.llm.clear_history()
        return {"ok": True, "message": "Historial limpiado"}

    # ------------------------------------------------------------------
    # Limpieza
    # ------------------------------------------------------------------

    def _cleanup(self) -> None:
        """Limpiar recursos al detener el servicio."""
        self.stop()

        if self._server_socket is not None:
            try:
                self._server_socket.close()
            except Exception:
                pass
            self._server_socket = None

        # Eliminar socket
        if os.path.exists(self.socket_path):
            try:
                os.unlink(self.socket_path)
            except Exception:
                pass

        logger.info("Servicio detenido y recursos liberados.")
