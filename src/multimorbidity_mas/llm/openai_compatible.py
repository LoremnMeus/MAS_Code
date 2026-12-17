import json
import time
from collections.abc import Callable
from typing import Literal, TypeVar

import httpx
from pydantic import BaseModel

from .base import ModelConfig, ModelResponse
from .structured_output import parse_structured_output

T = TypeVar("T", bound=BaseModel)


def _detail_mapping(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _usage_mapping(usage: object, choice: dict) -> dict:
    usage_map = usage if isinstance(usage, dict) else {}
    prompt_details = _detail_mapping(usage_map.get("prompt_tokens_details"))
    completion_details = _detail_mapping(usage_map.get("completion_tokens_details"))
    finish_reason = choice.get("finish_reason")
    return {
        "prompt_tokens": usage_map.get("prompt_tokens"),
        "completion_tokens": usage_map.get("completion_tokens"),
        "total_tokens": usage_map.get("total_tokens"),
        "cached_input_tokens": prompt_details.get("cached_tokens"),
        "reasoning_tokens": completion_details.get("reasoning_tokens"),
        "finish_reason": finish_reason if isinstance(finish_reason, str) else None,
    }


class OpenAICompatibleClient:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        config: ModelConfig,
        timeout_seconds: float = 120,
        max_attempts: int = 3,
        response_format: Literal["json_schema", "json_object"] = "json_schema",
        extra_body: dict | None = None,
        trust_env: bool = True,
    ):
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.config = config
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max_attempts
        self.response_format = response_format
        self.extra_body = extra_body or {}
        self.trust_env = trust_env

    def generate(
        self,
        messages: list[dict[str, str]],
        response_model: type[T],
        on_attempt_error: Callable[[int, Exception], None] | None = None,
        semantic_validator: Callable[[T], None] | None = None,
        semantic_retry_message: Callable[[Exception], str] | None = None,
    ) -> ModelResponse:
        schema_instruction = (
            "Return only one JSON object that validates against this exact JSON Schema. "
            "Use the field names and nested structure exactly; do not add, rename, or omit fields.\n"
            + json.dumps(response_model.model_json_schema(), ensure_ascii=False, separators=(",", ":"))
        )
        request_messages = [{"role": "system", "content": schema_instruction}, *messages]
        if self.response_format == "json_object":
            request_messages = [
                {
                    "role": "system",
                    "content": (
                        "Return only valid JSON. Do not wrap JSON in Markdown or add prose."
                    ),
                },
                *request_messages,
            ]
            response_format = {"type": "json_object"}
        else:
            response_format = {
                "type": "json_schema",
                "json_schema": {
                    "name": response_model.__name__,
                    "strict": True,
                    "schema": response_model.model_json_schema(),
                },
            }
        payload = {
            "model": self.config.model,
            "messages": request_messages,
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_output_tokens,
            "response_format": response_format,
            **self.extra_body,
        }
        if self.config.reasoning_effort:
            payload["reasoning_effort"] = self.config.reasoning_effort
        started = time.perf_counter()
        for attempt in range(1, self.max_attempts + 1):
            try:
                with httpx.Client(timeout=self.timeout_seconds, trust_env=self.trust_env) as http:
                    response = http.post(
                        f"{self.base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {self.api_key}"},
                        json=payload,
                    )
                response.raise_for_status()
                body = response.json()
                if not isinstance(body, dict):
                    snippet = (response.text or "")[:180].replace("\n", " ")
                    raise ValueError(f"model returned a non-object response: {snippet}")
                choices = body.get("choices") or []
                if not choices or not isinstance(choices[0], dict):
                    raise ValueError("model returned no choices")
                message = choices[0].get("message") or {}
                raw = message.get("content") or message.get("reasoning_content") or ""
                if not str(raw).strip():
                    raise ValueError("model returned an empty message")
                usage = _usage_mapping(body.get("usage"), choices[0])
                parsed = parse_structured_output(raw, response_model)
                if semantic_validator is not None:
                    semantic_validator(parsed)
                return ModelResponse(
                    raw_output=raw,
                    parsed_output=parsed,
                    prompt_tokens=usage.get("prompt_tokens"),
                    completion_tokens=usage.get("completion_tokens"),
                    reasoning_tokens=usage.get("reasoning_tokens"),
                    total_tokens=usage.get("total_tokens"),
                    cached_input_tokens=usage.get("cached_input_tokens"),
                    finish_reason=usage.get("finish_reason"),
                    latency_ms=round((time.perf_counter() - started) * 1000),
                    attempt=attempt,
                )
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                if on_attempt_error is not None:
                    on_attempt_error(attempt, exc)
                if attempt == self.max_attempts:
                    raise
                if isinstance(exc, ValueError) and semantic_retry_message is not None:
                    payload["messages"] = [
                        *payload["messages"],
                        {"role": "system", "content": semantic_retry_message(exc)},
                    ]
                # Rate-limit / transient gateway errors need longer backoff.
                status = getattr(getattr(exc, "response", None), "status_code", None)
                response_text = getattr(getattr(exc, "response", None), "text", "")
                if status == 400 and "thinking" in response_text:
                    payload.pop("thinking", None)
                if status == 429 or "429" in str(exc):
                    time.sleep(min(60.0, 2.0 * (2 ** (attempt - 1))))
                else:
                    time.sleep(0.25 * (2 ** (attempt - 1)))
        raise AssertionError("unreachable")
