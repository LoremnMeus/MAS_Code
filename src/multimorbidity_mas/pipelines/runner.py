from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
from collections.abc import Callable
from typing import TypeVar

from pydantic import BaseModel

from multimorbidity_mas.experiment.manifest import write_manifest
from multimorbidity_mas.experiment.store import RunStore, stable_hash
from multimorbidity_mas.experiment.trace import AttemptErrorTrace, Condition, TraceRecord
from multimorbidity_mas.llm.base import ModelClient
from multimorbidity_mas.models.analysis import GeneralistAnalysis, SpecialistRequest
from multimorbidity_mas.models.case import ClinicalCase
from multimorbidity_mas.models.plan import FinalTreatmentPlan, validate_enhanced_plan, validate_plan_against_analysis
from multimorbidity_mas.models.pipeline import (
    EnhancedBudgetRecord,
    EnhancedReviewInput,
    GeneralistAnalysisInput,
    MASSynthesisInput,
    RoutingRecord,
    SingleFinalInput,
    SpecialistConsultInput,
)
from multimorbidity_mas.models.specialist import SpecialistOpinion
from multimorbidity_mas.routing.router import route_specialists

T = TypeVar("T", bound=BaseModel)


def _model_visible_payload(payload: BaseModel) -> dict:
    """Serialize a stage payload without curator-only case annotations."""
    if isinstance(payload, ClinicalCase):
        return payload.model_dump(mode="json", exclude={"clinical_context"})
    return payload.model_dump(mode="json", exclude={"case": {"clinical_context"}})


class ResearchPipeline:
    def __init__(
        self,
        client: ModelClient,
        store: RunStore,
        prompts_dir: Path,
        *,
        specialists: tuple[str, ...],
        max_specialists: int,
        experiment_config: dict | None = None,
    ):
        self.client = client
        self.store = store
        self.prompts_dir = prompts_dir
        self.max_specialists = max_specialists
        self.specialists = frozenset(specialists)
        repository_root = prompts_dir.parent
        git_result = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repository_root,
            capture_output=True, text=True, check=False,
        )
        git_commit = git_result.stdout.strip() if git_result.returncode == 0 else None
        write_manifest(store.run_dir, {
            "model": client.config.model,
            "model_version": client.config.model_version,
            "temperature": client.config.temperature,
            "max_output_tokens": client.config.max_output_tokens,
            "reasoning_effort": client.config.reasoning_effort,
            "timeout_seconds": getattr(client, "timeout_seconds", None),
            "max_attempts": getattr(client, "max_attempts", None),
            "response_format": getattr(client, "response_format", None),
            "max_specialists": max_specialists,
            "specialist_registry_hash": stable_hash(list(specialists)),
            "specialists": list(specialists),
            "experiment_config": experiment_config or {},
            "git_commit": git_commit,
            "prompts": {
                path.name: stable_hash(path.read_text(encoding="utf-8"))
                for path in sorted(prompts_dir.glob("*.md"))
            },
        })

    def _prompt(self, name: str) -> str:
        return (self.prompts_dir / f"{name}.md").read_text(encoding="utf-8")

    def _call(
        self,
        *,
        case: ClinicalCase,
        condition: Condition,
        stage: str,
        agent: str,
        prompt_name: str,
        payload: BaseModel,
        response_model: type[T],
        semantic_validator: Callable[[T], None] | None = None,
    ) -> T:
        def record_attempt_error(attempt: int, error: Exception) -> None:
            response = getattr(error, "response", None)
            status = response.status_code if response is not None else None
            self.store.append_trace(AttemptErrorTrace(
                run_id=self.store.run_id,
                case_id=case.case_id,
                condition=condition,
                stage=stage,
                agent=agent,
                attempt=attempt,
                error_type=type(error).__name__,
                http_status=status,
                timestamp=TraceRecord.timestamp_now(),
            ))

        response = self.client.generate(
            [
                {"role": "system", "content": self._prompt(prompt_name)},
                {"role": "user", "content": json.dumps(_model_visible_payload(payload), ensure_ascii=False)},
            ],
            response_model,
            on_attempt_error=record_attempt_error,
            semantic_validator=semantic_validator,
        )
        config = self.client.config
        config_hash = stable_hash({
            "model": config.model,
            "version": config.model_version,
            "temperature": config.temperature,
            "max_output_tokens": config.max_output_tokens,
            "reasoning_effort": config.reasoning_effort,
            "prompt": self._prompt(prompt_name),
            "case": case.model_dump(mode="json"),
        })
        self.store.append_trace(TraceRecord(
            run_id=self.store.run_id,
            case_id=case.case_id,
            condition=condition,
            stage=stage,
            agent=agent,
            model=config.model,
            model_version=config.model_version,
            temperature=config.temperature,
            prompt_template_version=prompt_name,
            input=_model_visible_payload(payload),
            raw_output=response.raw_output,
            parsed_output=response.parsed_output.model_dump(mode="json"),
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            reasoning_tokens=response.reasoning_tokens,
            total_tokens=response.total_tokens,
            cached_input_tokens=response.cached_input_tokens,
            reasoning_effort=config.reasoning_effort,
            finish_reason=response.finish_reason,
            estimated_cost_usd=None,
            latency_ms=response.latency_ms,
            attempt=response.attempt,
            timestamp=TraceRecord.timestamp_now(),
            config_hash=config_hash,
            request_config_hash=config_hash,
        ))
        return response_model.model_validate(response.parsed_output)

    def shared_analysis(self, case: ClinicalCase) -> GeneralistAnalysis:
        self.store.bind_case(case)
        path = self.store.artifact_path(case.case_id, "generalist_analysis.json")
        cached = self.store.load(path, GeneralistAnalysis)
        if cached is not None:
            return cached
        envelope = GeneralistAnalysisInput(
            case=case,
            available_specialists=sorted(self.specialists),
            max_specialists=self.max_specialists,
        )
        result = self._call(case=case, condition="shared", stage="generalist_analysis", agent="generalist", prompt_name="generalist_analysis_v1", payload=envelope, response_model=GeneralistAnalysis)
        self.store.save(path, result)
        return result

    def run_single(self, case: ClinicalCase) -> FinalTreatmentPlan:
        self.store.bind_case(case)
        path = self.store.artifact_path(case.case_id, "single", "result.json")
        cached = self.store.load(path, FinalTreatmentPlan)
        if cached is not None:
            return cached
        analysis = self.shared_analysis(case)
        envelope = SingleFinalInput(case=case, analysis=analysis)
        conflict_ids = {conflict.id for conflict in analysis.conflicts}

        def validate_result(result: FinalTreatmentPlan) -> None:
            if result.case_id != case.case_id:
                raise ValueError("result case_id does not match input")
            validate_plan_against_analysis(result, conflict_ids)

        result = self._call(case=case, condition="single", stage="final_planning", agent="generalist", prompt_name="single_final_v1", payload=envelope, response_model=FinalTreatmentPlan, semantic_validator=validate_result)
        self.store.save(path, result)
        return result

    def _consult(
        self,
        case: ClinicalCase,
        analysis: GeneralistAnalysis,
        request: SpecialistRequest,
        *,
        require_frozen: bool = False,
    ) -> SpecialistOpinion:
        path = self.store.artifact_path(case.case_id, "mas", "specialists", f"{request.specialist}.json")
        cached = self.store.load(path, SpecialistOpinion)
        if cached is not None:
            return cached
        if require_frozen:
            raise ValueError(f"frozen specialist opinion is missing for {case.case_id}: {request.specialist}")
        envelope = SpecialistConsultInput(case=case, analysis=analysis, request=request)

        def validate_result(result: SpecialistOpinion) -> None:
            if result.specialist != request.specialist or not set(result.addressed_conflict_ids) <= set(request.conflict_ids):
                raise ValueError("specialist response escaped its assignment")

        result = self._call(case=case, condition="mas", stage="specialist_consult", agent=request.specialist, prompt_name="specialist_v1", payload=envelope, response_model=SpecialistOpinion, semantic_validator=validate_result)
        self.store.save(path, result)
        return result

    def _synthesize_mas(
        self,
        case: ClinicalCase,
        analysis: GeneralistAnalysis,
        opinions: list[SpecialistOpinion],
        *,
        prompt_name: str = "mas_synthesis_v1",
    ) -> FinalTreatmentPlan:
        envelope = MASSynthesisInput(case=case, analysis=analysis, specialist_opinions=opinions)
        conflict_ids = {conflict.id for conflict in analysis.conflicts}

        def validate_result(result: FinalTreatmentPlan) -> None:
            if result.case_id != case.case_id:
                raise ValueError("result case_id does not match input")
            validate_plan_against_analysis(result, conflict_ids)

        return self._call(
            case=case,
            condition="mas",
            stage="synthesis",
            agent="generalist",
            prompt_name=prompt_name,
            payload=envelope,
            response_model=FinalTreatmentPlan,
            semantic_validator=validate_result,
        )

    def run_mas(
        self,
        case: ClinicalCase,
        *,
        synthesis_prompt: str = "mas_synthesis_v1",
        require_frozen_inputs: bool = False,
    ) -> FinalTreatmentPlan:
        self.store.bind_case(case)
        path = self.store.artifact_path(case.case_id, "mas", "result.json")
        cached = self.store.load(path, FinalTreatmentPlan)
        if cached is not None:
            return cached
        if require_frozen_inputs and not self.store.artifact_path(case.case_id, "generalist_analysis.json").is_file():
            raise ValueError(f"frozen generalist analysis is missing for {case.case_id}")
        analysis = self.shared_analysis(case)
        requests = route_specialists(
            analysis,
            registry=self.specialists,
            max_specialists=self.max_specialists,
        )
        routing = RoutingRecord(
            case_id=case.case_id,
            requested_specialists=[item.specialist for item in analysis.specialist_requests],
            routed_specialists=[item.specialist for item in requests],
            specialist_count=len(requests),
            zero_specialist_fallback=not requests,
        )
        routing_path = self.store.artifact_path(case.case_id, "mas", "routing.json")
        existing_routing = self.store.load(routing_path, RoutingRecord)
        if existing_routing is not None and existing_routing != routing:
            raise ValueError(f"frozen MAS routing does not match the current router for {case.case_id}")
        if existing_routing is None:
            self.store.save(routing_path, routing)
        if not requests:
            if require_frozen_inputs and not self.store.artifact_path(case.case_id, "single", "result.json").is_file():
                raise ValueError(f"frozen single-agent plan is missing for {case.case_id}")
            result = self.run_single(case)
            self.store.save(path, result)
            return result
        if require_frozen_inputs:
            opinions = [self._consult(case, analysis, request, require_frozen=True) for request in requests]
        else:
            with ThreadPoolExecutor(max_workers=max(1, len(requests))) as executor:
                opinions = list(
                    executor.map(
                        lambda request: self._consult(case, analysis, request),
                        requests,
                    )
                )
        result = self._synthesize_mas(case, analysis, opinions, prompt_name=synthesis_prompt)
        self.store.save(path, result)
        return result

    def run_enhanced_single(
        self,
        case: ClinicalCase,
        *,
        require_frozen_analysis: bool = False,
        review_prompt: str = "enhanced_single_review_v2",
    ) -> FinalTreatmentPlan:
        """Start from the structured single-agent plan, then review k times. k=0 reuses that plan."""
        self.store.bind_case(case)
        if require_frozen_analysis and not self.store.artifact_path(case.case_id, "generalist_analysis.json").is_file():
            raise ValueError(f"frozen generalist analysis is missing for {case.case_id}")
        analysis = self.shared_analysis(case)
        requests = route_specialists(
            analysis,
            registry=self.specialists,
            max_specialists=self.max_specialists,
        )
        specialist_count = len(requests)
        budget = EnhancedBudgetRecord(
            case_id=case.case_id,
            specialist_count=specialist_count,
            planned_review_rounds=specialist_count,
            planned_branch_calls=0 if specialist_count == 0 else 1 + specialist_count,
            zero_specialist_fallback=specialist_count == 0,
            budget_policy="matched_consultation_from_single_v2",
            analysis_hash=stable_hash(analysis.model_dump(mode="json")),
        )
        budget_path = self.store.artifact_path(case.case_id, "enhanced_single", "budget.json")
        existing_budget = self.store.load(budget_path, EnhancedBudgetRecord)
        if existing_budget is not None and existing_budget != budget:
            raise ValueError("enhanced single budget does not match the frozen analysis")
        if existing_budget is None:
            self.store.save(budget_path, budget)
        result_path = self.store.artifact_path(case.case_id, "enhanced_single", "result.json")
        cached = self.store.load(result_path, FinalTreatmentPlan)
        if cached is not None:
            if specialist_count > 0:
                validate_enhanced_plan(cached, case, analysis)
            return cached
        if require_frozen_analysis and not self.store.artifact_path(case.case_id, "single", "result.json").is_file():
            raise ValueError(f"frozen single-agent plan is missing for {case.case_id}")
        if specialist_count == 0:
            result = self.run_single(case)
            self.store.save(result_path, result)
            return result
        single_plan = self.run_single(case)
        # Frozen Stage 1 single plans may use historical provenance spelling; do not
        # rewrite them. Review outputs still must satisfy validate_enhanced_plan.
        initial_path = self.store.artifact_path(case.case_id, "enhanced_single", "initial_plan.json")
        existing_initial = self.store.load(initial_path, FinalTreatmentPlan)
        if existing_initial is None:
            self.store.save(initial_path, single_plan)
            current = single_plan
        elif existing_initial != single_plan:
            raise ValueError("enhanced single initial plan does not match the frozen single-agent plan")
        else:
            current = existing_initial
        for round_index in range(1, specialist_count + 1):
            current = self._enhanced_stage(
                case,
                analysis,
                path=self.store.artifact_path(
                    case.case_id, "enhanced_single", "reviews", f"round_{round_index:02d}.json"
                ),
                stage=f"review_round_{round_index:02d}",
                prompt_name=review_prompt,
                payload=EnhancedReviewInput(case=case, analysis=analysis, current_plan=current),
            )
        self.store.save(result_path, current)
        return current

    def _enhanced_stage(
        self,
        case: ClinicalCase,
        analysis: GeneralistAnalysis,
        *,
        path: Path,
        stage: str,
        prompt_name: str,
        payload: BaseModel,
    ) -> FinalTreatmentPlan:
        cached = self.store.load(path, FinalTreatmentPlan)
        if cached is not None:
            validate_enhanced_plan(cached, case, analysis)
            return cached

        def validate_result(result: FinalTreatmentPlan) -> None:
            validate_enhanced_plan(result, case, analysis)

        result = self._call(
            case=case,
            condition="enhanced_single",
            stage=stage,
            agent="generalist",
            prompt_name=prompt_name,
            payload=payload,
            response_model=FinalTreatmentPlan,
            semantic_validator=validate_result,
        )
        self.store.save(path, result)
        return result
