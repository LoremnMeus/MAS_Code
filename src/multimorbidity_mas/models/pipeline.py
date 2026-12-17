from .analysis import GeneralistAnalysis, SpecialistRequest
from .case import ClinicalCase, StrictModel
from .plan import FinalTreatmentPlan
from .specialist import SpecialistOpinion


class GeneralistAnalysisInput(StrictModel):
    case: ClinicalCase
    available_specialists: list[str]
    max_specialists: int


class RoutingRecord(StrictModel):
    case_id: str
    requested_specialists: list[str]
    routed_specialists: list[str]
    specialist_count: int
    zero_specialist_fallback: bool


class SingleFinalInput(StrictModel):
    case: ClinicalCase
    analysis: GeneralistAnalysis


class SpecialistConsultInput(StrictModel):
    case: ClinicalCase
    analysis: GeneralistAnalysis
    request: SpecialistRequest


class MASSynthesisInput(StrictModel):
    case: ClinicalCase
    analysis: GeneralistAnalysis
    specialist_opinions: list[SpecialistOpinion]


class EnhancedReviewInput(StrictModel):
    case: ClinicalCase
    analysis: GeneralistAnalysis
    current_plan: FinalTreatmentPlan


class EnhancedBudgetRecord(StrictModel):
    case_id: str
    specialist_count: int
    planned_review_rounds: int
    planned_branch_calls: int
    zero_specialist_fallback: bool
    budget_policy: str
    analysis_hash: str
