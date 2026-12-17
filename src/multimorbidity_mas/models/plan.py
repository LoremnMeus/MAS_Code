from typing import Literal

from pydantic import model_validator

from .analysis import ClinicalGoal, GeneralistAnalysis
from .case import ClinicalCase, StrictModel


class ActionProvenance(StrictModel):
    first_proposed_by: str
    supported_by: list[str]
    modified_by_synthesis: bool


class ManagementAction(StrictModel):
    id: str
    action_type: Literal["start", "stop", "continue", "adjust", "monitor", "investigate", "refer", "procedure", "counsel", "follow_up", "other"]
    intervention: str
    indication: str
    related_goal_ids: list[str]
    addressed_conflict_ids: list[str]
    timing: str | None = None
    rationale_summary: str
    source_agents: list[str]
    provenance: ActionProvenance


class UnresolvedConflict(StrictModel):
    conflict_id: str
    reason: str


class MonitoringAction(StrictModel):
    parameter: str
    timing: str | None = None
    rationale: str


class FollowUpAction(StrictModel):
    action: str
    timing: str | None = None


class FinalTreatmentPlan(StrictModel):
    case_id: str
    goals: list[ClinicalGoal]
    actions: list[ManagementAction]
    unresolved_conflicts: list[UnresolvedConflict] = []
    monitoring: list[MonitoringAction] = []
    follow_up: list[FollowUpAction] = []
    overall_summary: str

    @model_validator(mode="after")
    def validate_action_lineage(self):
        goal_ids = {goal.id for goal in self.goals}
        action_ids = [action.id for action in self.actions]
        if len(action_ids) != len(set(action_ids)):
            raise ValueError("action ids must be unique")
        for action in self.actions:
            if not action.source_agents:
                raise ValueError(f"action {action.id} has no source agent")
            if action.provenance.first_proposed_by not in action.source_agents:
                raise ValueError(f"action {action.id} first proposer must be a source agent")
            if not set(action.provenance.supported_by) <= set(action.source_agents):
                raise ValueError(f"action {action.id} supporters must be source agents")
            if not set(action.related_goal_ids) <= goal_ids:
                raise ValueError(f"action {action.id} refers to an unknown goal")
        return self


def validate_plan_against_analysis(plan: FinalTreatmentPlan, conflict_ids: set[str]) -> None:
    for action in plan.actions:
        unknown = set(action.addressed_conflict_ids) - conflict_ids
        if unknown:
            raise ValueError(f"action {action.id} refers to unknown conflicts: {sorted(unknown)}")
    for unresolved in plan.unresolved_conflicts:
        if unresolved.conflict_id not in conflict_ids:
            raise ValueError(f"unresolved conflict is unknown: {unresolved.conflict_id}")


def validate_enhanced_plan(
    plan: FinalTreatmentPlan,
    case: ClinicalCase,
    analysis: GeneralistAnalysis,
) -> None:
    """Check structure and generalist-only provenance. Clinical quality is not a retry criterion."""
    if plan.case_id != case.case_id:
        raise ValueError("result case_id does not match input")
    expected_goals = {goal.id: goal.model_dump() for goal in analysis.goals}
    actual_goals = {goal.id: goal.model_dump() for goal in plan.goals}
    if len(plan.goals) != len(expected_goals) or expected_goals != actual_goals:
        raise ValueError("Frozen goals were modified")
    validate_plan_against_analysis(plan, {conflict.id for conflict in analysis.conflicts})
    for action in plan.actions:
        if action.source_agents != ["generalist"]:
            raise ValueError(f"action {action.id} must come only from the generalist")
        if action.provenance.first_proposed_by != "generalist":
            raise ValueError(f"action {action.id} must be first proposed by the generalist")
        if action.provenance.supported_by:
            raise ValueError(f"action {action.id} must not cite supporting agents")
        if action.provenance.modified_by_synthesis:
            raise ValueError(f"action {action.id} must not be marked as synthesis-modified")
