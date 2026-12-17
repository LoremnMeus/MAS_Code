import json
from typing import TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


def parse_structured_output(raw_output: str, response_model: type[T]) -> T:
    """Validate a complete JSON response without prose extraction or regex."""
    value = json.loads(raw_output)
    return response_model.model_validate(value)
