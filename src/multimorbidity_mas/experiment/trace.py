from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


Condition = Literal["shared", "single", "enhanced_single", "mas"]


class TraceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str
    case_id: str
    condition: Condition
    stage: str
    agent: str
    model: str
    model_version: str
    temperature: float
    prompt_template_version: str
    input: dict[str, Any]
    raw_output: str
    parsed_output: dict[str, Any]
    prompt_tokens: int | None
    completion_tokens: int | None
    reasoning_tokens: int | None = None
    total_tokens: int | None = None
    cached_input_tokens: int | None = None
    reasoning_effort: str | None = None
    finish_reason: str | None = None
    estimated_cost_usd: float | None = None
    latency_ms: int
    attempt: int
    timestamp: str
    config_hash: str
    request_config_hash: str | None = None

    @classmethod
    def timestamp_now(cls) -> str:
        return datetime.now(timezone.utc).isoformat()


class AttemptErrorTrace(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_type: Literal["attempt_error"] = "attempt_error"
    run_id: str
    case_id: str
    condition: Condition
    stage: str
    agent: str
    attempt: int
    error_type: str
    http_status: int | None = None
    timestamp: str
