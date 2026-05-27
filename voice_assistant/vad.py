"""Detección de actividad de voz (VAD) con Silero VAD v5.

Envuelve el modelo ONNX de Silero VAD para detectar fragmentos de habla
en una señal de audio.  El modelo se descarga automáticamente y se
almacena en caché.
"""
from __future__ import annotations

import logging
import time
import urllib.request
from pathlib import Path
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)

# URL del modelo Silero VAD v5
SILERO_VAD_URL = (
    "https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx"
)

# Tamaño de ventana: 512 muestras = 32 ms a 16 kHz
WINDOW_SIZE = 512


class VADError(Exception):
    """Error durante la detección de actividad de voz."""


class VoiceActivityDetector:
    """Detector de actividad de voz basado en Silero VAD v5.

    Args:
        model_path: Ruta al archivo ONNX del modelo.  Si es ``None`` se
            descargará a ``models_dir``.
        models_dir: Directorio para cachear el modelo descargado.
        threshold: Umbral de decisión (0.0–1.0).  Valores más altos
            requieren mayor confianza para clasificar como voz.
        sample_rate: Frecuencia de muestreo esperada (16 kHz).
    """

    def __init__(
        self,
        model_path: Optional[Path] = None,
        models_dir: Optional[Path] = None,
        threshold: float = 0.5,
        sample_rate: int = 16000,
    ) -> None:
        self.threshold = threshold
        self.sample_rate = sample_rate
        self._session = None
        self._sr_tensor = np.array(sample_rate, dtype=np.int64)
        # Estado oculto del modelo (2 capas, 1 batch, 128 dims para v5)
        self._state = np.zeros((2, 1, 128), dtype=np.float32)

        if model_path is not None:
            self._model_path = model_path
        else:
            models_dir = models_dir or Path.home() / ".local" / "share" / "local-voice-assistant" / "models"
            models_dir.mkdir(parents=True, exist_ok=True)
            self._model_path = models_dir / "silero_vad.onnx"

    # ------------------------------------------------------------------
    # Carga del modelo (perezosa)
    # ------------------------------------------------------------------

    def _load_model(self) -> None:
        """Cargar el modelo ONNX (descargar si no existe)."""
        if self._session is not None:
            return

        if not self._model_path.exists():
            logger.info("Descargando modelo Silero VAD desde %s ...", SILERO_VAD_URL)
            self._download_model()

        # Importación perezosa de onnxruntime
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 2
        self._session = ort.InferenceSession(
            str(self._model_path),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        logger.info("Modelo Silero VAD cargado desde %s", self._model_path)

    def _download_model(self) -> None:
        """Descargar el modelo ONNX con reintentos."""
        max_retries = 3
        for attempt in range(1, max_retries + 1):
            try:
                urllib.request.urlretrieve(SILERO_VAD_URL, self._model_path)
                logger.info("Modelo descargado correctamente.")
                return
            except Exception as exc:
                logger.warning(
                    "Intento %d/%d falló al descargar: %s",
                    attempt,
                    max_retries,
                    exc,
                )
                if attempt == max_retries:
                    raise VADError(
                        f"No se pudo descargar el modelo Silero VAD tras {max_retries} intentos: {exc}"
                    ) from exc
                time.sleep(2)

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------

    def reset_state(self) -> None:
        """Reiniciar el estado oculto del modelo.

        Llamar entre conversaciones o cuando se reinicia la escucha.
        """
        self._state = np.zeros((2, 1, 128), dtype=np.float32)

    def is_speech(self, audio_chunk: np.ndarray) -> bool:
        """Determinar si un fragmento contiene voz.

        Args:
            audio_chunk: Array numpy 1-D (float32, 16 kHz).
                Longitud ideal: 512 muestras (32 ms).

        Returns:
            ``True`` si el fragmento se clasifica como voz.
        """
        self._load_model()

        # Asegurar que el fragmento tiene al menos WINDOW_SIZE muestras
        if len(audio_chunk) < WINDOW_SIZE:
            # Rellenar con ceros si es más corto
            padded = np.zeros(WINDOW_SIZE, dtype=np.float32)
            padded[: len(audio_chunk)] = audio_chunk
            audio_chunk = padded

        input_tensor = audio_chunk[:WINDOW_SIZE].reshape(1, -1).astype(np.float32)

        # Silero VAD v5 espera 3 inputs: input, state, sr
        input_names = [inp.name for inp in self._session.get_inputs()]
        ort_inputs = {
            input_names[0]: input_tensor,   # input
            input_names[1]: self._state,    # state (hidden)
            input_names[2]: self._sr_tensor, # sr (sample rate)
        }
        output = self._session.run(None, ort_inputs)
        probability = float(output[0][0][0])

        # Actualizar estado oculto para la siguiente llamada
        self._state = output[1]

        return probability >= self.threshold

    def get_speech_probability(self, audio_chunk: np.ndarray) -> float:
        """Obtener la probabilidad de voz para un fragmento.

        Args:
            audio_chunk: Array numpy 1-D (float32, 16 kHz).

        Returns:
            Probabilidad de voz entre 0.0 y 1.0.
        """
        self._load_model()

        if len(audio_chunk) < WINDOW_SIZE:
            padded = np.zeros(WINDOW_SIZE, dtype=np.float32)
            padded[: len(audio_chunk)] = audio_chunk
            audio_chunk = padded

        input_tensor = audio_chunk[:WINDOW_SIZE].reshape(1, -1).astype(np.float32)

        input_names = [inp.name for inp in self._session.get_inputs()]
        ort_inputs = {
            input_names[0]: input_tensor,
            input_names[1]: self._state,
            input_names[2]: self._sr_tensor,
        }
        output = self._session.run(None, ort_inputs)

        # Actualizar estado oculto
        self._state = output[1]

        return float(output[0][0][0])

    def detect_segments(
        self,
        audio: np.ndarray,
        min_speech_duration_ms: int = 250,
        min_silence_duration_ms: int = 300,
        max_speech_duration_s: float = 30.0,
    ) -> list[tuple[float, float]]:
        """Detectar segmentos de voz en un array de audio completo.

        Usa un enfoque de ventana deslizante con histeresis para agrupar
        frames consecutivos de voz en segmentos.

        Args:
            audio: Array numpy 1-D (float32, 16 kHz).
            min_speech_duration_ms: Duración mínima de un segmento de voz (ms).
            min_silence_duration_ms: Silencio mínimo para separar segmentos (ms).
            max_speech_duration_s: Duración máxima de un segmento (s).

        Returns:
            Lista de tuplas ``(inicio_seg, fin_seg)`` con los segmentos de voz.
        """
        self._load_model()

        if len(audio) == 0:
            return []

        window_shift = WINDOW_SIZE // 2  # 256 muestras = 16 ms
        total_frames = (len(audio) - WINDOW_SIZE) // window_shift + 1
        if total_frames <= 0:
            return []

        # Clasificar cada ventana
        speech_frames: list[bool] = []
        for i in range(total_frames):
            start = i * window_shift
            end = start + WINDOW_SIZE
            if end > len(audio):
                end = len(audio)
                chunk = np.zeros(WINDOW_SIZE, dtype=np.float32)
                chunk[: end - start] = audio[start:end]
            else:
                chunk = audio[start:end]
            speech_frames.append(self.is_speech(chunk))

        # Convertir índices de frames a tiempo
        frame_to_time = lambda idx: (idx * window_shift) / self.sample_rate  # noqa: E731

        # Agrupar frames consecutivos de voz en segmentos
        min_speech_frames = max(1, int(min_speech_duration_ms * self.sample_rate / 1000 / window_shift))
        min_silence_frames = max(1, int(min_silence_duration_ms * self.sample_rate / 1000 / window_shift))
        max_speech_frames = int(max_speech_duration_s * self.sample_rate / window_shift)

        segments: list[tuple[float, float]] = []
        seg_start: Optional[int] = None
        speech_count = 0
        silence_count = 0

        for i, is_speech in enumerate(speech_frames):
            if is_speech:
                if seg_start is None:
                    seg_start = i
                speech_count += 1
                silence_count = 0

                # Cortar si se supera la duración máxima
                if speech_count >= max_speech_frames:
                    start_time = frame_to_time(seg_start)
                    end_time = frame_to_time(i + 1)
                    segments.append((start_time, end_time))
                    seg_start = None
                    speech_count = 0
            else:
                if seg_start is not None:
                    silence_count += 1
                    # Finalizar segmento si hay suficiente silencio
                    if silence_count >= min_silence_frames:
                        if speech_count >= min_speech_frames:
                            start_time = frame_to_time(seg_start)
                            end_time = frame_to_time(i - silence_count + 1)
                            segments.append((start_time, end_time))
                        seg_start = None
                        speech_count = 0
                        silence_count = 0

        # Cerrar último segmento pendiente
        if seg_start is not None and speech_count >= min_speech_frames:
            start_time = frame_to_time(seg_start)
            end_time = frame_to_time(len(speech_frames) - 1)
            segments.append((start_time, end_time))

        logger.debug("VAD: %d segmento(s) de voz detectados.", len(segments))
        for i, (s, e) in enumerate(segments):
            logger.debug("  Segmento %d: %.2f s - %.2f s (%.2f s)", i, s, e, e - s)

        return segments
