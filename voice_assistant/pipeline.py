"""Pipeline principal del asistente de voz.

Orquesta el flujo completo: captura de audio → VAD → STT → LLM → TTS →
reproducción.  Se ejecuta en un bucle continuo hasta recibir la señal de
apagado.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Optional

import numpy as np

from .audio_capture import AudioCapture, AudioCaptureError
from .config import AppConfig
from .llm import LLMClient, LLMError
from .stt import SpeechToText, STTError
from .tts import TextToSpeech, TTSError
from .vad import VoiceActivityDetector

logger = logging.getLogger(__name__)


class PipelineError(Exception):
    """Error en el pipeline de voz."""


class VoicePipeline:
    """Pipeline de conversación por voz.

    Coordina la captura de audio, detección de voz, transcripción,
    generación de respuesta LLM y síntesis de voz.

    Args:
        config: Configuración de la aplicación.
    """

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.sample_rate = config.sample_rate

        # Componentes del pipeline
        self._capture = AudioCapture(
            sample_rate=config.sample_rate,
            channels=1,
            dtype="float32",
            block_size=512,  # 32 ms a 16 kHz
            max_duration_sec=30.0,
        )
        self._vad = VoiceActivityDetector(
            models_dir=config.models_dir,
            threshold=config.vad_threshold,
            sample_rate=config.sample_rate,
        )
        self._stt = SpeechToText(
            model_name=config.whisper_model,
            model_dir=config.models_dir,
        )
        self._llm = LLMClient(
            api_key=config.llm_api_key,
            base_url=config.llm_base_url,
            model=config.llm_model,
        )
        self._tts = TextToSpeech(
            voice=config.tts_voice,
            models_dir=config.models_dir,
        )

        # Control de concurrencia
        self._shutdown_event = threading.Event()
        self._is_running = False

    # ------------------------------------------------------------------
    # Propiedades
    # ------------------------------------------------------------------

    @property
    def is_running(self) -> bool:
        """Indica si el pipeline está procesando."""
        return self._is_running

    @property
    def llm(self) -> LLMClient:
        """Acceso al cliente LLM para consultar historial."""
        return self._llm

    # ------------------------------------------------------------------
    # Ciclo principal
    # ------------------------------------------------------------------

    def run_conversation_loop(self) -> None:
        """Ejecutar el bucle principal de conversación por voz.

        El bucle escucha audio continuamente, detecta segmentos de voz
        usando VAD, los transcribe, genera una respuesta con el LLM y
        la reproduce con TTS.

        Se detiene cuando se llama a ``stop()``.
        """
        self._is_running = True
        self._shutdown_event.clear()
        logger.info("=== Pipeline de voz iniciado ===")

        try:
            while not self._shutdown_event.is_set():
                self._process_one_utterance()
        except Exception as exc:
            logger.error("Error fatal en el pipeline: %s", exc, exc_info=True)
        finally:
            self._cleanup()
            self._is_running = False
            logger.info("=== Pipeline de voz detenido ===")

    def stop(self) -> None:
        """Solicitar detención del pipeline."""
        logger.info("Solicitando detención del pipeline...")
        self._shutdown_event.set()
        # Detener captura si está activa
        if self._capture.is_recording:
            self._capture.stop()

    # ------------------------------------------------------------------
    # Procesamiento de una expresión
    # ------------------------------------------------------------------

    def _process_one_utterance(self) -> None:
        """Capturar, transcribir y responder una expresión del usuario."""
        # ----------------------------------------------------------
        # 1. Esperar inicio de voz (VAD en tiempo real)
        # ----------------------------------------------------------
        logger.debug("Esperando voz del usuario...")

        # Iniciar captura continua
        try:
            self._capture.start()
        except AudioCaptureError as exc:
            logger.error("Error al iniciar captura: %s", exc)
            time.sleep(1)
            return

        # Monitorear el búfer buscando voz
        speech_detected = False
        silence_after_speech_count = 0
        max_silence_frames = 15  # ~480 ms de silencio para cortar
        check_interval = 0.1  # Revisar cada 100 ms

        try:
            while not self._shutdown_event.is_set():
                time.sleep(check_interval)

                if not self._capture.is_recording:
                    break

                # Obtener fragmento reciente del búfer
                duration = self._capture.get_buffered_duration()
                if duration < 0.1:
                    continue  # No hay suficiente audio todavía

                # Obtener audio actual del búfer para análisis VAD
                audio_chunk = self._get_recent_audio(window_sec=0.5)
                if audio_chunk is None or len(audio_chunk) < 512:
                    continue

                is_speech = self._vad.is_speech(audio_chunk)

                if is_speech:
                    if not speech_detected:
                        speech_detected = True
                        logger.debug("Voz detectada, grabando...")
                    silence_after_speech_count = 0
                elif speech_detected:
                    silence_after_speech_count += 1
                    if silence_after_speech_count >= max_silence_frames:
                        logger.debug("Silencio tras voz detectado, procesando...")
                        break

                # Seguridad: no grabar más de 30 s
                if duration >= self._capture.max_duration_sec:
                    logger.debug("Duración máxima alcanzada.")
                    break

        finally:
            # ----------------------------------------------------------
            # 2. Detener captura y obtener audio
            # ----------------------------------------------------------
            audio = self._capture.stop()

        if self._shutdown_event.is_set():
            return

        if len(audio) < int(0.3 * self.sample_rate):
            # Audio demasiado corto, probablemente ruido
            logger.debug("Audio demasiado corto (%.2f s), descartando.", len(audio) / self.sample_rate)
            return

        logger.info("[VAD] Fin de expresión detectada (%.2f s)", len(audio) / self.sample_rate)

        # ----------------------------------------------------------
        # 3. Detectar segmentos de voz y extraer el mejor
        # ----------------------------------------------------------
        segments = self._vad.detect_segments(audio)
        if not segments:
            logger.debug("No se detectaron segmentos de voz claros.")
            return

        # Usar el segmento más largo (o concatenar todos)
        best_segment = max(segments, key=lambda s: s[1] - s[0])
        start_sample = int(best_segment[0] * self.sample_rate)
        end_sample = min(int(best_segment[1] * self.sample_rate), len(audio))
        speech_audio = audio[start_sample:end_sample]

        if len(speech_audio) < int(0.3 * self.sample_rate):
            logger.debug("Segmento de voz demasiado corto.")
            return

        # ----------------------------------------------------------
        # 4. Transcripción (STT)
        # ----------------------------------------------------------
        try:
            timestamp_stt = time.time()
            text = self._stt.transcribe(speech_audio)
            logger.info("[STT] Transcripción (%.2f s): '%s'", time.time() - timestamp_stt, text)
        except STTError as exc:
            logger.error("[STT] Error en transcripción: %s", exc)
            return

        if not text.strip():
            logger.debug("[STT] Texto vacío, sin respuesta del LLM.")
            return

        # ----------------------------------------------------------
        # 5. Generación de respuesta (LLM)
        # ----------------------------------------------------------
        try:
            timestamp_llm = time.time()
            response = self._llm.generate(text)
            logger.info("[LLM] Respuesta (%.2f s): '%s'", time.time() - timestamp_llm, response)
        except LLMError as exc:
            logger.error("[LLM] Error del LLM: %s", exc)
            return

        if not response.strip():
            logger.debug("[LLM] Respuesta vacía.")
            return

        # ----------------------------------------------------------
        # 6. Síntesis de voz (TTS) y reproducción
        # ----------------------------------------------------------
        try:
            timestamp_tts = time.time()
            audio_path = self._tts.synthesize_and_play(response)
            logger.info("[TTS] Reproducción completada (%.2f s): %s", time.time() - timestamp_tts, audio_path)
        except TTSError as exc:
            logger.error("[TTS] Error en TTS: %s", exc)

        # Pausa breve antes de volver a escuchar
        time.sleep(0.3)

    # ------------------------------------------------------------------
    # Utilidades internas
    # ------------------------------------------------------------------

    def _get_recent_audio(self, window_sec: float = 0.5) -> Optional[np.ndarray]:
        """Obtener el audio más reciente del búfer de captura.

        Args:
            window_sec: Segundos de audio reciente a extraer.

        Returns:
            Array numpy o ``None`` si no hay datos.
        """
        # Acceso al búfer interno de la captura
        with self._capture._lock:
            if not self._capture._buffer:
                return None

            # Calcular cuántas muestras necesitamos
            target_samples = int(window_sec * self.sample_rate)
            chunks = list(self._capture._buffer)
            total_samples = sum(c.shape[0] for c in chunks)

            # Tomar los últimos target_samples
            all_audio = np.concatenate(chunks, axis=0)
            if len(all_audio) > target_samples:
                all_audio = all_audio[-target_samples:]

            return all_audio

    def _cleanup(self) -> None:
        """Limpiar recursos al detener el pipeline."""
        try:
            if self._capture.is_recording:
                self._capture.stop()
        except Exception:
            pass
