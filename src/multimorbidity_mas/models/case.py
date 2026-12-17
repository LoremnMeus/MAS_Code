from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Demographics(StrictModel):
    age: int | None = Field(default=None, ge=0, le=125)
    sex: Literal["female", "male", "intersex", "unknown"] = "unknown"


class Condition(StrictModel):
    id: str
    name: str
    status: str | None = None


class Medication(StrictModel):
    name: str
    dose: str | None = None
    route: str | None = None
    frequency: str | None = None
    indication: str | None = None


class Intervention(StrictModel):
    name: str
    indication: str | None = None


class LabResult(StrictModel):
    name: str
    value: str
    collected_at: str | None = None


class ExamResult(StrictModel):
    name: str
    result: str


class ClinicalCase(StrictModel):
    case_id: str
    canonical_text: str | None = None
    demographics: Demographics
    current_conditions: list[Condition] = []
    new_problem: list[Condition] = []
    medications: list[Medication] = []
    non_pharmacological_treatments: list[Intervention] = []
    symptoms: list[str] = []
    labs: list[LabResult] = []
    examinations: list[ExamResult] = []
    clinical_context: str
    task: str
    source: Literal["published_benchmark", "retrospective_real", "clinician_authored", "reconstructed", "prospective"]

    @model_validator(mode="before")
    @classmethod
    def reject_identifiers(cls, value: object) -> object:
        if isinstance(value, dict):
            prohibited = {"name", "medical_record_number", "phone", "exact_address"}
            found = sorted(prohibited.intersection(value))
            if found:
                raise ValueError(f"prohibited patient identifier fields: {found}")
        return value

    @model_validator(mode="after")
    def require_published_canonical_text(self):
        if self.source == "published_benchmark" and not self.canonical_text:
            raise ValueError("published benchmark cases require canonical_text")
        return self
