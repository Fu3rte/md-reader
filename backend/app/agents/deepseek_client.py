"""Async DeepSeek API client via LangChain.

Wraps langchain_openai.ChatOpenAI with DeepSeek's endpoint,
tenacity retry, and convenience methods for plain invoke
and structured tool calling.
"""

from typing import Any

from langchain_core.messages import AIMessage
from langchain_openai import ChatOpenAI
from tenacity import (
    AsyncRetrying,
    before_sleep_log,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

import logging
import os

_log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration constants
# ---------------------------------------------------------------------------
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")
RETRY_MAX_ATTEMPTS = 3
RETRY_MIN_WAIT = 1  # seconds
RETRY_MAX_WAIT = 10  # seconds
DEFAULT_TEMPERATURE = 0.1


class DeepSeekClient:
    """Reusable async client for DeepSeek chat completions.

    Parameters
    ----------
    api_key : str
        DeepSeek API key (user-provided via request header).
    temperature : float, optional
        Sampling temperature (default ``0.1`` for deterministic output).
    request_timeout : int | float, optional
        Timeout for each HTTP request in seconds (default ``60``).
    """

    def __init__(
        self,
        api_key: str,
        *,
        temperature: float = DEFAULT_TEMPERATURE,
        request_timeout: int | float = 60,
    ) -> None:
        self._api_key = api_key
        self._temperature = temperature
        self._timeout = request_timeout

        self._llm = ChatOpenAI(
            api_key=self._api_key,
            base_url=DEEPSEEK_BASE_URL,
            model=DEEPSEEK_MODEL,
            temperature=self._temperature,
            timeout=self._timeout,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def invoke(self, prompt: str) -> str:
        """Send a plain-text prompt and return the model's response text.

        Retries up to ``RETRY_MAX_ATTEMPTS`` times with exponential
        back-off on transient errors.
        """
        result: str = ""  # type: ignore[assignment]

        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(RETRY_MAX_ATTEMPTS),
            wait=wait_exponential(multiplier=1, min=RETRY_MIN_WAIT, max=RETRY_MAX_WAIT),
            retry=retry_if_exception_type(Exception),
            before_sleep=before_sleep_log(_log, logging.WARNING),
            reraise=True,
        ):
            with attempt:
                response: AIMessage = await self._llm.ainvoke(prompt)  # type: ignore[assignment]
                result = response.content if isinstance(response.content, str) else ""

        return result

    async def invoke_with_tools(self, prompt: str, tools: list[dict[str, Any]]) -> AIMessage:
        """Send a prompt with tool definitions and return the raw ``AIMessage``.

        The caller inspects ``message.tool_calls`` for structured outputs.
        Retries up to ``RETRY_MAX_ATTEMPTS`` times with exponential
        back-off on transient errors.
        """
        message: AIMessage = AIMessage(content="")  # placeholder

        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(RETRY_MAX_ATTEMPTS),
            wait=wait_exponential(multiplier=1, min=RETRY_MIN_WAIT, max=RETRY_MAX_WAIT),
            retry=retry_if_exception_type(Exception),
            before_sleep=before_sleep_log(_log, logging.WARNING),
            reraise=True,
        ):
            with attempt:
                llm_with_tools = self._llm.bind_tools(tools)
                message = await llm_with_tools.ainvoke(prompt)  # type: ignore[assignment]

        return message
