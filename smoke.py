'''Offline synthetic control-flow tests. No service credentials required.'''
from tempfile import TemporaryDirectory
from pathlib import Path
import sys
import json
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run import ClinicalCase, SPECIALTIES, make_pipeline, run
from multimorbidity_mas.llm.mock import MockModelClient
from multimorbidity_mas.models.analysis import GeneralistAnalysis
from multimorbidity_mas.models.plan import FinalTreatmentPlan
from multimorbidity_mas.models.specialist import SpecialistOpinion
from multimorbidity_mas.routing.router import route_specialists

if not __debug__:
    raise RuntimeError('Run without -O')
assert len(SPECIALTIES) == len(set(SPECIALTIES)) == 18
case = ClinicalCase(case_id='SYNTH', demographics={}, clinical_context='HIDDEN_CANARY',
                    task='Synthetic workflow test', source='reconstructed')


def analysis(k):
    requests = [dict(specialist=s, conflict_ids=['X'], question='fixture', priority='routine')
                for s in SPECIALTIES[:k]]
    return GeneralistAnalysis(problems=[], goals=[], current_treatment_map=[],
        conflicts=[dict(id='X', type='other', description='fixture', severity='minor',
                        needs_specialist_input=True)] if k else [],
        specialist_requests=requests + requests[:1])


def plan(label):
    return FinalTreatmentPlan(case_id='SYNTH', goals=[], actions=[], overall_summary=label)


class SyntheticClient(MockModelClient):
    def generate(self, messages, response_model, **kwargs):
        if response_model is SpecialistOpinion:
            # Parallel requests can arrive in any order.
            name = json.loads(messages[-1]['content'])['request']['specialist']
            worker = MockModelClient([SpecialistOpinion(specialist=name,
                addressed_conflict_ids=['X'], assessment='fixture', recommendations=[])])
            result = worker.generate(messages, response_model, **kwargs)
            self.calls.extend(worker.calls)
            self.messages.extend(worker.messages)
            return result
        return super().generate(messages, response_model, **kwargs)


for k in range(5):
    with TemporaryDirectory() as tmp:
        mock = SyntheticClient([analysis(k), plan('SA')] + [plan('ESA') for _ in range(k)]
                               + ([plan('MAS')] if k else []))
        pipe = make_pipeline(mock, tmp)
        expected = ['SA','ESA','MAS'] if k else ['SA'] * 3
        for _ in range(2):
            assert [x.overall_summary for x in run(pipe, case)] == expected
        assert mock.calls.count('GeneralistAnalysis') == 1
        assert mock.calls.count('SpecialistOpinion') == k
        assert len(mock.calls) == 2 + 2*k + int(k > 0)
        assert 'HIDDEN_CANARY' not in str(mock.messages)
        print('PASS k =', k, 'including cache reuse')
try:
    route_specialists(analysis(5), registry=set(SPECIALTIES), max_specialists=4)
except ValueError as exc:
    assert 'limit exceeded' in str(exc)
else:
    raise AssertionError('Exceeded specialist limit')
from pydantic import ValidationError
from multimorbidity_mas.models.analysis import SpecialistRequest
try:
    SpecialistRequest(specialist='cardiology', conflict_ids=[], question='fixture', priority='routine')
except ValidationError:
    print('PASS empty conflict request rejected')
else:
    raise AssertionError('empty conflict_ids accepted')
print('PASS routing limit')
