"""Cliente LLM compatible con OpenAI.

Envuelve la API de OpenAI para generar respuestas a partir de
transcripciones de voz, manteniendo un historial de conversación.
"""
from __future__ import annotations

import logging
from typing import Optional

from openai import OpenAI

logger = logging.getLogger(__name__)

# Prompt del sistema: asistente conciso en español
SYSTEM_PROMPT = (
    "Eres un asistente de voz útil y conciso. Respondes en español. "
    "Mantén tus respuestas cortas (2-3 frases máximo) ya que serán "
    "leídas en voz alta."
)

# Máximo de mensajes en el historial
MAX_HISTORY_MESSAGES = 10


class LLMError(Exception):
    """Error durante la generación de respuesta."""


class LLMClient:
    """Cliente para interactuar con un LLM mediante API OpenAI-compatible.

    Args:
        api_key: Clave API del proveedor.
        base_url: URL base del endpoint (compatible con OpenAI).
        model: Identificador del modelo a usar.
        timeout: Tiempo máximo de espera en segundos.
    """

    def __init__(
        self,
        api_key: str = "",
        base_url: str = "https://api.openai.com/v1",
        model: str = "gpt-4o-mini",
        timeout: int = 30,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self.timeout = timeout
        self._client: Optional[OpenAI] = None

        # Historial de conversación
        self._history: list[dict[str, str]] = []
        self._lock = __import__("threading").Lock()

    # ------------------------------------------------------------------
    # Cliente OpenAI (perezoso)
    # ------------------------------------------------------------------

    def _get_client(self) -> OpenAI:
        """Obtener o crear el cliente OpenAI."""
        if self._client is None:
            if not self.api_key:
                raise LLMError("LLM_API_KEY no está configurada. No se puede inicializar el cliente.")

            self._client = OpenAI(
                api_key=self.api_key,
                base_url=self.base_url,
                timeout=self.timeout,
            )
            logger.info("Cliente LLM inicializado: modelo='%s', url='%s'", self.model, self.base_url)

        return self._client

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------

    def generate(self, prompt: str) -> str:
        """Generar una respuesta del LLM a partir del prompt del usuario.

        El historial de conversación se mantiene automáticamente (últimos
        ``MAX_HISTORY_MESSAGES`` mensajes).

        Args:
            prompt: Texto transcrito del usuario.

        Returns:
            Respuesta generada por el LLM.

        Raises:
            LLMError: Si la generación falla.
        """
        if not prompt.strip():
            logger.warning("Prompt vacío, no se genera respuesta.")
            return ""

        client = self._get_client()

        # Construir mensajes para la API
        with self._lock:
            # Añadir mensaje del usuario al historial
            self._history.append({"role": "user", "content": prompt})

            # Mantener solo los últimos N mensajes (excluyendo el del sistema)
            if len(self._history) > MAX_HISTORY_MESSAGES:
                self._history = self._history[-MAX_HISTORY_MESSAGES:]

            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                *self._history,
            ]

        try:
            logger.debug("Enviando prompt al LLM (%d mensajes en historial) ...", len(self._history))

            response = client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.7,
                max_tokens=200,
            )

            content = response.choices[0].message.content or ""
            content = content.strip()

            # Añadir respuesta al historial
            with self._lock:
                self._history.append({"role": "assistant", "content": content})
                # Recortar de nuevo por si acaso
                if len(self._history) > MAX_HISTORY_MESSAGES:
                    self._history = self._history[-MAX_HISTORY_MESSAGES:]

            logger.info("Respuesta del LLM: '%s'", content[:150])
            return content

        except Exception as exc:
            raise LLMError(f"Error al generar respuesta del LLM: {exc}") from exc

    def get_history(self) -> list[dict[str, str]]:
        """Obtener una copia del historial de conversación.

        Returns:
            Lista de mensajes ``{"role": ..., "content": ...}``.
        """
        with self._lock:
            return list(self._history)

    def clear_history(self) -> None:
        """Limpiar el historial de conversación."""
        with self._lock:
            self._history.clear()
        logger.info("Historial de conversación limpiado.")
