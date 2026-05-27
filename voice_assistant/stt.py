"""Reconocimiento de voz (STT) con Faster-Whisper.

Utiliza CTranslate2 para inferencia optimizada en CPU con cuantización
int8.  El modelo se carga de forma perezosa en la primera transcripción.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)


class STTError(Exception):
    """Error durante la transcripción de voz."""


class SpeechToText:
    """Motor de reconocimiento de voz con Faster-Whisper.

    Args:
        model_name: Nombre del modelo de Whisper (``tiny``, ``base``,
            ``small``, ``medium``, ``large``).
        model_dir: Directorio donde se almacena el modelo descargado.
        device: Dispositivo de inferencia (``cpu`` o ``cuda``).
        compute_type: Tipo de cómputo para CTranslate2.
        language: Idioma para la transcripción (código ISO 639-1).
    """

    def __init__(
        self,
        model_name: str = "small",
        model_dir: Optional[Path] = None,
        device: str = "cpu",
        compute_type: str = "int8",
        language: str = "es",
    ) -> None:
        self.model_name = model_name
        self.model_dir = model_dir or Path.home() / ".local" / "share" / "local-voice-assistant" / "models"
        self.device = device
        self.compute_type = compute_type
        self.language = language
        self._model = None

    # ------------------------------------------------------------------
    # Carga del modelo (perezosa)
    # ------------------------------------------------------------------

    def _load_model(self) -> None:
        """Cargar el modelo Faster-Whisper si no está cargado."""
        if self._model is not None:
            return

        from faster_whisper import WhisperModel

        download_root = self.model_dir / f"whisper-{self.model_name}"
        download_root.mkdir(parents=True, exist_ok=True)

        logger.info(
            "Cargando modelo Whisper '%s' (device=%s, compute_type=%s) ...",
            self.model_name,
            self.device,
            self.compute_type,
        )

        self._model = WhisperModel(
            self.model_name,
            device=self.device,
            compute_type=self.compute_type,
            download_root=str(download_root),
        )
        logger.info("Modelo Whisper '%s' cargado correctamente.", self.model_name)

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------

    def transcribe(
        self,
        audio: np.ndarray,
        beam_size: int = 5,
        vad_filter: bool = True,
    ) -> str:
        """Transcribir audio a texto.

        Args:
            audio: Array numpy 1-D (float32, 16 kHz mono).
            beam_size: Tamaño del beam search.
            vad_filter: Aplicar filtro VAD interno de Whisper.

        Returns:
            Texto transcrito (vacío si no se detecta voz).

        Raises:
            STTError: Si la transcripción falla.
        """
        self._load_model()

        if len(audio) == 0:
            logger.warning("Audio vacío, no se puede transcribir.")
            return ""

        # Duración mínima requerida (~0.5 s)
        min_samples = int(0.5 * 16000)
        if len(audio) < min_samples:
            logger.warning(
                "Audio demasiado corto (%d muestras, mínimo %d).",
                len(audio),
                min_samples,
            )
            return ""

        try:
            logger.debug("Transcribiendo audio (%d muestras, %.2f s) ...", len(audio), len(audio) / 16000)

            segments_iter, info = self._model.transcribe(
                audio,
                language=self.language,
                beam_size=beam_size,
                vad_filter=vad_filter,
                without_timestamps=True,
            )

            # Consumir el generador y concatenar textos
            texts = [segment.text.strip() for segment in segments_iter if segment.text.strip()]
            result = " ".join(texts)

            logger.info(
                "Transcripción completada: idioma='%s', probabilidad=%.2f, texto='%s'",
                info.language,
                info.language_probability,
                result[:100],
            )
            return result

        except Exception as exc:
            raise STTError(f"Error en la transcripción: {exc}") from exc
