"""Configuración basada en variables de entorno."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

# URL del modelo Silero VAD v5
SILERO_VAD_URL = (
    "https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx"
)


@dataclass
class AppConfig:
    """Configuración principal de la aplicación.

    Se construye a partir de variables de entorno con valores por defecto
    razonables para ejecución en un contenedor Podman sobre Fedora Silverblue.
    """

    # --- LLM ---
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"

    # --- STT (Whisper) ---
    whisper_model: str = "small"

    # --- TTS (Kokoro) ---
    tts_voice: str = "af_heart"

    # --- Audio / VAD ---
    sample_rate: int = 16000
    vad_threshold: float = 0.5

    # --- Almacenamiento ---
    storage_path: Path = field(default_factory=lambda: Path.home() / "local-voice-assistant-data")

    # --- Socket del demonio ---
    socket_path: str = "/tmp/local-voice-assistant.sock"

    # --- Interno ---
    errors: list[str] = field(default_factory=list)

    # ------------------------------------------------------------------
    # Propiedades derivadas
    # ------------------------------------------------------------------

    @property
    def models_dir(self) -> Path:
        """Directorio donde se cachan los modelos descargados."""
        return self.storage_path / "models"

    # ------------------------------------------------------------------
    # Constructor desde entorno
    # ------------------------------------------------------------------

    @classmethod
    def from_env(cls) -> AppConfig:
        """Crear la configuración leyendo variables de entorno.

        Returns:
            Instancia de ``AppConfig``.  Si hay errores de validación se
            acumulan en ``errors``.
        """
        storage_raw = os.environ.get("STORAGE_PATH", "")
        storage_path = Path(storage_raw) if storage_raw else Path.home() / "local-voice-assistant-data"

        cfg = cls(
            llm_api_key=os.environ.get("LLM_API_KEY", ""),
            llm_base_url=os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1"),
            llm_model=os.environ.get("LLM_MODEL", "gpt-4o-mini"),
            whisper_model=os.environ.get("WHISPER_MODEL", "small"),
            tts_voice=os.environ.get("TTS_VOICE", "af_heart"),
            sample_rate=int(os.environ.get("SAMPLE_RATE", "16000")),
            vad_threshold=float(os.environ.get("VAD_THRESHOLD", "0.5")),
            storage_path=storage_path,
        )
        cfg._validate()
        return cfg

    # ------------------------------------------------------------------
    # Validación
    # ------------------------------------------------------------------

    def _validate(self) -> None:
        """Validar la configuración y registrar errores."""
        self.errors.clear()

        if not self.llm_api_key:
            self.errors.append(
                "LLM_API_KEY no está configurada. El asistente no podrá "
                "generar respuestas hasta que se proporcione una clave API."
            )

        if self.vad_threshold < 0.0 or self.vad_threshold > 1.0:
            self.errors.append(
                f"VAD_THRESHOLD debe estar entre 0.0 y 1.0 (valor actual: {self.vad_threshold})"
            )

        if self.sample_rate not in (8000, 16000, 32000, 48000):
            self.errors.append(
                f"SAMPLE_RATE debe ser 8000, 16000, 32000 o 48000 (valor actual: {self.sample_rate})"
            )

        if self.errors:
            for err in self.errors:
                logger.warning("Error de configuración: %s", err)
        else:
            logger.info("Configuración cargada correctamente.")

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------

    def ensure_dirs(self) -> None:
        """Crear directorios de almacenamiento si no existen."""
        self.storage_path.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        logger.debug("Directorios asegurados: %s", self.storage_path)
