"""Síntesis de voz (TTS) con Kokoro-82M.

Genera audio a partir de texto usando el motor Kokoro-82M a través de
la biblioteca ``kokoro-onnx``.  La reproducción se realiza con ``paplay``
(vía PipeWire/PulseAudio).
"""
from __future__ import annotations

import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class TTSError(Exception):
    """Error durante la síntesis o reproducción de voz."""


class TextToSpeech:
    """Motor de síntesis de voz con Kokoro-82M.

    Args:
        voice: Nombre de la voz a usar (por defecto ``af_heart``).
        models_dir: Directorio de modelos (se usa para cachear Kokoro).
        sample_rate: Frecuencia de muestreo de salida.
    """

    def __init__(
        self,
        voice: str = "af_heart",
        models_dir: Optional[Path] = None,
        sample_rate: int = 24000,
    ) -> None:
        self.voice = voice
        self.models_dir = models_dir or Path.home() / ".local" / "share" / "local-voice-assistant" / "models"
        self.sample_rate = sample_rate
        self._pipeline = None

    # ------------------------------------------------------------------
    # Carga del modelo (perezosa)
    # ------------------------------------------------------------------

    def _load_pipeline(self) -> object:
        """Cargar el pipeline de Kokoro TTS si no está cargado."""
        if self._pipeline is not None:
            return self._pipeline

        from kokoro_onnx import Kokoro

        self.models_dir.mkdir(parents=True, exist_ok=True)

        logger.info("Cargando modelo Kokoro-82M (voz='%s') ...", self.voice)

        self._pipeline = Kokoro.from_zip_path(
            voice_name=self.voice,
            f0_method="pyin",
        )
        logger.info("Modelo Kokoro-82M cargado correctamente.")
        return self._pipeline

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------

    def synthesize(
        self,
        text: str,
        output_path: Optional[Path] = None,
    ) -> Path:
        """Sintetizar texto a un archivo de audio WAV.

        Args:
            text: Texto a sintetizar.
            output_path: Ruta de salida.  Si es ``None`` se genera un
                archivo temporal.

        Returns:
            Ruta al archivo WAV generado.

        Raises:
            TTSError: Si la síntesis falla.
        """
        if not text.strip():
            raise TTSError("No se puede sintetizar texto vacío.")

        pipeline = self._load_pipeline()

        if output_path is None:
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
            output_path = Path(tmp.name)
            tmp.close()

        try:
            logger.debug("Sintetizando texto: '%s' ...", text[:80])

            # kokoro-onnx API: pipeline.create(text, voice, speed, lang)
            # Devuelve un generador de samples y el sample_rate
            generator, sr = pipeline.create(text, voice=self.voice, speed=1.0, lang="es")

            # Recopilar samples
            import numpy as np

            samples_list = list(generator)
            if not samples_list:
                raise TTSError("El modelo no produjo muestras de audio.")

            samples = np.concatenate(samples_list, axis=0)

            # Guardar como WAV
            import soundfile as sf

            sf.write(str(output_path), samples, sr)
            logger.info("Audio TTS guardado en %s (%.2f s)", output_path, len(samples) / sr)
            return output_path

        except TTSError:
            raise
        except Exception as exc:
            raise TTSError(f"Error al sintetizar voz: {exc}") from exc

    def play_audio(self, audio_path: Path) -> None:
        """Reproducir un archivo de audio a través de PipeWire/PulseAudio.

        Args:
            audio_path: Ruta al archivo de audio (WAV).

        Raises:
            TTSError: Si la reproducción falla.
        """
        if not audio_path.exists():
            raise TTSError(f"Archivo de audio no encontrado: {audio_path}")

        logger.debug("Reproduciendo audio: %s", audio_path)

        try:
            result = subprocess.run(
                ["paplay", str(audio_path)],
                capture_output=True,
                text=True,
                timeout=60,
            )

            if result.returncode != 0:
                # paplay puede devolver error por interrupción (SIGPIPE)
                # que es normal cuando se detiene la reproducción
                if "Broken pipe" not in result.stderr and result.returncode != 1:
                    logger.warning(
                        "paplay terminó con código %d: %s",
                        result.returncode,
                        result.stderr.strip(),
                    )
                else:
                    logger.debug("Reproducción interrumpida (normal).")
            else:
                logger.debug("Audio reproducido correctamente.")

        except subprocess.TimeoutExpired:
            logger.warning("La reproducción de audio excedió el tiempo límite.")
        except FileNotFoundError:
            raise TTSError(
                "'paplay' no encontrado. Asegúrate de que PipeWire/PulseAudio esté instalado."
            )
        except Exception as exc:
            raise TTSError(f"Error al reproducir audio: {exc}") from exc

    def synthesize_and_play(self, text: str) -> Path:
        """Conveniencia: sintetizar y reproducir en un solo paso.

        Args:
            text: Texto a sintetizar y reproducir.

        Returns:
            Ruta al archivo WAV generado.
        """
        audio_path = self.synthesize(text)
        self.play_audio(audio_path)
        return audio_path
