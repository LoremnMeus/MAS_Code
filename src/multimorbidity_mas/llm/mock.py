import json
from collections import deque
from collections.abc import Callable
from typing import Iterable, TypeVar

from pydantic import BaseModel

from .base import ModelConfig, ModelResponse

T = TypeVar("T", bound=BaseModel)


class MockModelClient:
    def __init__(self, responses: Iterable[BaseModel], model: str = "mock-v1"):
        self.responses = deque(responses)
        self.config = ModelConfig(model=model, model_version="test")
        self.calls: list[str] = []
        self.messages: list[list[dict[str, str]]] = []

    def generate(
        self,
        messages: list[dict[str, str]],
        response_model: type[T],
        on_attempt_error: Callable[[int, Exception], None] | None = None,
        semantic_validator: Callable[[T], None] | None = None,
        semantic_retry_message: Callable[[Exception], str] | None = None,
    ) -> ModelResponse:
        if not self.responses:
            raise RuntimeError("mock response queue exhausted")
        candidate = self.responses.popleft()
        parsed = response_model.model_validate(candidate.model_dump())
        if semantic_validator is not None:
            semantic_validator(parsed)
        self.calls.append(response_model.__name__)
        self.messages.append(messages)
        raw = json.dumps(parsed.model_dump(mode="json"), ensure_ascii=False)
        return ModelResponse(raw_output=raw, parsed_output=parsed, prompt_tokens=1, completion_tokens=1)
