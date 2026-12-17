from dataclasses import dataclass
from collections.abc import Callable
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class ModelConfig:
    model: str
    model_version: str = "unspecified"
    temperature: float = 0.2
    max_output_tokens: int = 4096
    reasoning_effort: str | None = None


@dataclass
class ModelResponse:
    raw_output: str
    parsed_output: BaseModel
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    reasoning_tokens: int | None = None
    total_tokens: int | None = None
    cached_input_tokens: int | None = None
    finish_reason: str | None = None
    latency_ms: int = 0
    attempt: int = 1


class ModelClient(Protocol):
    config: ModelConfig

    def generate(
        self,
        messages: list[dict[str, str]],
        response_model: type[T],
        on_attempt_error: Callable[[int, Exception], None] | None = None,
        semantic_validator: Callable[[T], None] | None = None,
        semantic_retry_message: Callable[[Exception], str] | None = None,
    ) -> ModelResponse: ...


def canonical_payload(value: Any) -> str:
    if isinstance(value, BaseModel):
        return value.model_dump_json(exclude_none=False)
    raise TypeError("payload must be a Pydantic model")
