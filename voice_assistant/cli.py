"""Interfaz de línea de comandos del asistente de voz.

Comandos disponibles:
    serve   – Iniciar el servicio demonio.
    toggle  – Activar/desactivar el asistente.
    status  – Consultar el estado del asistente.
"""
from __future__ import annotations

import json
import logging
import socket
import sys

from .config import AppConfig
from .service import AssistantService

logger = logging.getLogger(__name__)

SOCKET_PATH = "/tmp/local-voice-assistant.sock"


def setup_logging(verbose: bool = False) -> None:
    """Configurar logging a stderr.

    Args:
        verbose: Si es ``True``, nivel DEBUG; si no, INFO.
    """
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stderr,
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def send_command(command: str, socket_path: str = SOCKET_PATH) -> dict:
    """Enviar un comando al servicio demonio vía socket Unix.

    Args:
        command: Comando a enviar.
        socket_path: Ruta del socket Unix.

    Returns:
        Diccionario de respuesta JSON.
    """
    try:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(socket_path)
        client.send(json.dumps({"command": command}).encode("utf-8"))
        client.shutdown(socket.SHUT_WR)

        # Leer respuesta
        response_data = b""
        while True:
            chunk = client.recv(4096)
            if not chunk:
                break
            response_data += chunk

        client.close()

        if not response_data:
            return {"ok": False, "error": "Sin respuesta del servicio"}

        return json.loads(response_data.decode("utf-8"))

    except FileNotFoundError:
        return {"ok": False, "error": f"Servicio no encontrado (socket: {socket_path}). ¿Está corriendo el demonio?"}
    except ConnectionRefusedError:
        return {"ok": False, "error": "Conexión rechazada. ¿Está corriendo el servicio?"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def cmd_serve(config: AppConfig) -> None:
    """Iniciar el servicio demonio.

    Args:
        config: Configuración de la aplicación.
    """
    if config.errors:
        for err in config.errors:
            logger.error("Error de configuración: %s", err)
        logger.warning(
            "El servicio se iniciará con errores de configuración. "
            "Algunas funciones pueden no estar disponibles."
        )

    service = AssistantService(
        config=config,
        socket_path=config.socket_path,
    )
    service.start()


def cmd_toggle(socket_path: str = SOCKET_PATH) -> None:
    """Alternar el estado del asistente."""
    response = send_command("toggle", socket_path)
    print(json.dumps(response, ensure_ascii=False, indent=2))
    sys.exit(0 if response.get("ok") else 1)


def cmd_status(socket_path: str = SOCKET_PATH) -> None:
    """Mostrar el estado del asistente."""
    response = send_command("status", socket_path)
    print(json.dumps(response, ensure_ascii=False, indent=2))
    sys.exit(0 if response.get("ok") else 1)


def main(argv: list[str] | None = None) -> None:
    """Punto de entrada principal de la CLI.

    Args:
        argv: Argumentos de línea de comandos (por defecto ``sys.argv[1:]``).
    """
    import argparse

    parser = argparse.ArgumentParser(
        prog="voice-assistant",
        description="Asistente de voz local para Fedora Silverblue",
    )
    parser.add_argument(
        "command",
        choices=["serve", "toggle", "status"],
        help="Comando a ejecutar",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Activar logging detallado",
    )

    args = parser.parse_args(argv)

    setup_logging(verbose=args.verbose)

    if args.command == "serve":
        config = AppConfig.from_env()
        cmd_serve(config)
    elif args.command == "toggle":
        cmd_toggle()
    elif args.command == "status":
        cmd_status()
