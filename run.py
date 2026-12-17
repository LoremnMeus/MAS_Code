'''Shared entry point for the three planning workflows.'''
from pathlib import Path
import argparse
import os
import re
import sys
from tempfile import TemporaryDirectory
import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
from multimorbidity_mas.experiment.store import RunStore
from multimorbidity_mas.llm.base import ModelConfig
from multimorbidity_mas.llm.openai_compatible import OpenAICompatibleClient
from multimorbidity_mas.models.case import ClinicalCase
from multimorbidity_mas.pipelines.runner import ResearchPipeline

SPECIALTIES = tuple(yaml.safe_load(
    (ROOT / 'configs/specialists.yaml').read_text(encoding='utf-8')
)['specialists'])


def make_pipeline(client, directory):
    return ResearchPipeline(client, RunStore(Path(directory), 'run'), ROOT / 'prompts',
                            specialists=SPECIALTIES, max_specialists=4)


def run(pipe, case):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', case.case_id):
        raise ValueError('Use a short non-identifying alphanumeric case ID.')
    return (pipe.run_single(case), pipe.run_enhanced_single(case), pipe.run_mas(case))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', required=True,
                        help='Send the supplied synthetic input to the configured service')
    parser.add_argument('--case', type=Path, required=True)
    parser.add_argument('--model', required=True)
    parser.add_argument('--temperature', type=float, required=True)
    parser.add_argument('--max-tokens', type=int, required=True)
    parser.add_argument('--response-format', choices=['json_schema','json_object'], default='json_schema')
    args = parser.parse_args()
    from urllib.parse import urlsplit
    base = os.environ['MAS_BASE_URL']
    address = urlsplit(base)
    if address.scheme != 'https' or not address.hostname or address.username or address.query or address.fragment:
        parser.error('Use an HTTPS API base URL without credentials or query parameters.')
    case = ClinicalCase.model_validate_json(args.case.read_bytes())
    client = OpenAICompatibleClient(base_url=base, api_key=os.environ['MAS_API_KEY'],
        config=ModelConfig(model=args.model, temperature=args.temperature,
                           max_output_tokens=args.max_tokens),
        response_format=args.response_format, trust_env=False)
    with TemporaryDirectory() as tmp:
        plans = run(make_pipeline(client, tmp), case)
        import json
        print(json.dumps({k: v.model_dump(mode='json') for k,v in zip(('SA','ESA','MAS'),plans)},
                         ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
