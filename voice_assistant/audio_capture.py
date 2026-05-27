"""Captura de audio desde el micrófono usando sounddevice.

Flujo continuo en un hilo separado que acumula fragmentos de audio en un
búfer circular seguro para concurrencia.  El audio se captura a 16 kHz,
mono, float32.
"""
from __future__ import annotations

import logging
import threading
from collections import deque
from typing import Optional

import numpy as np
import sounddevice as sd

logger = logging.getLogger(__name__)


class AudioCaptureError(Exception):
    """Error durante la captura de audio."""


class AudioCapture:
    """Captura continua de audio desde el micrófono.

    El flujo se ejecuta en un hilo de fondo y almacena muestras en un
    ``deque`` que actúa como búfer circular.  Al llamar a ``stop()`` se
    detiene la captura y se devuelven todas las muestras acumuladas.

    Args:
        sample_rate: Frecuencia de muestreo en Hz (por defecto 16 000).
        channels: Número de canales (1 = mono).
        dtype: Tipo de dato de las muestras (numpy float32).
        block_size: Tamaño del bloque por callback (512 = 32 ms a 16 kHz).
        max_duration_sec: Duración máxima de grabación en segundos.
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        channels: int = 1,
        dtype: str = "float32",
        block_size: int = 512,
        max_duration_sec: float = 30.0,
    ) -> None:
        self.sample_rate = sample_rate
        self.channels = channels
        self.dtype = dtype
        self.block_size = block_size
        self.max_duration_sec = max_duration_sec

        # Búfer circular basado en deque (seguro entre hilos)
        self._buffer: deque[np.ndarray] = deque()
        self._lock = threading.Lock()

        # Control de flujo
        self._stream: Optional[sd.InputStream] = None
        self._recording = threading.Event()
        self._recording.clear()

    # ------------------------------------------------------------------
    # Callback de audio (invocado por sounddevice en hilo separado)
    # ------------------------------------------------------------------

    def _audio_callback(
        self,
        indata: np.ndarray,
        frames: int,
        time_info: object,
        status: sd.CallbackFlags,
    ) -> None:
        """Callback invocado por sounddevice con cada bloque de audio."""
        if status:
            logger.warning("Estado del flujo de audio: %s", status)

        if not self._recording.is_set():
            return

        # Calcular muestras máximas antes de cortar
        with self._lock:
            total_samples = sum(chunk.shape[0] for chunk in self._buffer)
            max_samples = int(self.max_duration_sec * self.sample_rate)
            if total_samples + frames > max_samples:
                logger.debug("Duración máxima alcanzada, deteniendo captura.")
                self._recording.clear()
                return

        # Copiar datos para evitar referencias compartidas con sounddevice
        chunk = indata.copy()
        if self.channels == 1:
            chunk = chunk.flatten()

        with self._lock:
            self._buffer.append(chunk)

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Iniciar la captura de audio.

        Levanta ``AudioCaptureError`` si no se puede abrir el micrófono.
        """
        if self._recording.is_set():
            logger.warning("La captura ya está en curso.")
            return

        self._buffer.clear()
        self._recording.set()

        try:
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype=self.dtype,
                blocksize=self.block_size,
                callback=self._audio_callback,
            )
            self._stream.start()
            logger.info(
                "Captura de audio iniciada (%d Hz, %d ch, %s).",
                self.sample_rate,
                self.channels,
                self.dtype,
            )
        except Exception as exc:
            self._recording.clear()
            raise AudioCaptureError(f"No se pudo iniciar la captura de audio: {exc}") from exc

    def stop(self) -> np.ndarray:
        """Detener la captura y devolver el audio grabado.

        Returns:
            Array numpy 1-D con las muestras (float32, 16 kHz, mono).
        """
        if not self._recording.is_set() and not self._buffer:
            logger.warning("No hay captura en curso ni datos acumulados.")
            return np.array([], dtype=np.float32)

        self._recording.clear()

        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as exc:
                logger.warning("Error al cerrar el flujo de audio: %s", exc)
            self._stream = None

        # Consolidar búfer en un solo array
        with self._lock:
            if not self._buffer:
                audio = np.array([], dtype=np.float32)
            else:
                audio = np.concatenate(list(self._buffer), axis=0).astype(np.float32)
            self._buffer.clear()

        duration = len(audio) / self.sample_rate
        logger.info("Captura detenida. Audio: %.2f s, %d muestras.", duration, len(audio))
        return audio

    @property
    def is_recording(self) -> bool:
        """Indica si la captura está activa."""
        return self._recording.is_set()

    def get_buffered_duration(self) -> float:
        """Devolver la duración actual del búfer en segundos."""
        with self._lock:
            total_samples = sum(chunk.shape[0] for chunk in self._buffer)
        return total_samples / self.sample_rate
