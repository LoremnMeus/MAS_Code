from typing import Literal

from pydantic import Field, model_validator

from .case import StrictModel


class ClinicalProblem(StrictModel):
    id: str
    description: str
    evidence: list[str] = []


class ClinicalGoal(StrictModel):
    id: str
    description: str
    priority: Literal["urgent", "high", "routine"]
    related_problem_ids: list[str]


class TreatmentGoalLink(StrictModel):
    treatment: str
    goal_ids: list[str]


class ClinicalConflict(StrictModel):
    id: str
    type: Literal["drug_drug", "drug_disease", "treatment_treatment", "goal_goal", "monitoring", "timing", "other"]
    description: str
    severity: Literal["major", "moderate", "minor", "uncertain"]
    involved_goal_ids: list[str] = []
    involved_medications: list[str] = []
    related_conditions: list[str] = []
    needs_specialist_input: bool
    uncertainty: str | None = None


class SpecialistRequest(StrictModel):
    specialist: str
    conflict_ids: list[str] = Field(min_length=1)
    question: str
    priority: Literal["urgent", "high", "routine"]


class GeneralistAnalysis(StrictModel):
    problems: list[ClinicalProblem]
    goals: list[ClinicalGoal]
    current_treatment_map: list[TreatmentGoalLink]
    conflicts: list[ClinicalConflict]
    specialist_requests: list[SpecialistRequest]

    @model_validator(mode="after")
    def validate_references(self):
        problems = {x.id for x in self.problems}
        goals = {x.id for x in self.goals}
        conflicts = {x.id: x for x in self.conflicts}
        for goal in self.goals:
            if not set(goal.related_problem_ids) <= problems:
                raise ValueError(f"goal {goal.id} refers to an unknown problem")
        for request in self.specialist_requests:
            if not set(request.conflict_ids) <= conflicts.keys():
                raise ValueError(f"request for {request.specialist} refers to an unknown conflict")
            if any(not conflicts[c].needs_specialist_input for c in request.conflict_ids):
                raise ValueError("specialist request must target specialist-required conflicts")
        for conflict in self.conflicts:
            if not set(conflict.involved_goal_ids) <= goals:
                raise ValueError(f"conflict {conflict.id} refers to an unknown goal")
        return self
