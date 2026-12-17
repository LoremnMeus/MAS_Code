from .case import StrictModel


class Recommendation(StrictModel):
    intervention: str
    rationale: str


class SpecialistOpinion(StrictModel):
    specialist: str
    addressed_conflict_ids: list[str]
    assessment: str
    recommendations: list[Recommendation]
    risks: list[str] = []
    monitoring: list[str] = []
    unresolved_issues: list[str] = []
