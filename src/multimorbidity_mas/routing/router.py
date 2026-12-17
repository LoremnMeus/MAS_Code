from multimorbidity_mas.models.analysis import GeneralistAnalysis, SpecialistRequest

def route_specialists(
    analysis: GeneralistAnalysis,
    *,
    registry: set[str] | frozenset[str],
    max_specialists: int,
) -> list[SpecialistRequest]:
    eligible = {c.id for c in analysis.conflicts if c.needs_specialist_input}
    grouped: dict[str, list[SpecialistRequest]] = {}
    for request in analysis.specialist_requests:
        if request.specialist not in registry:
            raise ValueError(f"unknown specialist: {request.specialist}")
        if not set(request.conflict_ids) <= eligible:
            raise ValueError("request targets a conflict that does not require specialist input")
        grouped.setdefault(request.specialist, []).append(request)
    priority_rank = {"routine": 0, "high": 1, "urgent": 2}
    routed = []
    for specialist, requests in grouped.items():
        conflicts = list(dict.fromkeys(conflict for request in requests for conflict in request.conflict_ids))
        questions = list(dict.fromkeys(request.question.strip() for request in requests))
        priority = max((request.priority for request in requests), key=priority_rank.__getitem__)
        routed.append(SpecialistRequest(
            specialist=specialist,
            conflict_ids=conflicts,
            question="\n".join(questions),
            priority=priority,
        ))
    if len(routed) > max_specialists:
        raise ValueError(f"specialist limit exceeded: {len(routed)} > {max_specialists}")
    return routed
