# Selective multi-agent planning

Research implementation of three planning workflows. All three share one generalist analysis. SA creates the initial plan. ESA reviews that plan once per planned specialty. MAS obtains independent opinions in parallel and synthesizes them. The router merges duplicate specialties and rejects more than four distinct specialties. With no eligible consultation, both comparators reuse SA.

## Offline check

Use Python 3.12 and Git on PATH. From this directory in a fresh virtual environment run

    python -m pip install -r requirements.txt
    python -I -B smoke.py

The tests use invented inputs and deterministic responses. They check routing, shared state, review counts, fallback and cache reuse. They do not evaluate clinical quality.

## Optional inference

Use only synthetic inputs. Live execution sends input to your selected provider and may incur charges. Set MAS_BASE_URL to the HTTPS API base URL (including any version prefix) and MAS_API_KEY through your environment. Do not store secrets in this repository. The client appends /chat/completions. Use a compatible endpoint with structured responses. Example invocation with illustrative settings

    python -I -B run.py --live --case synthetic.json --model MODEL_ID --temperature 0 --max-tokens 4096

Create your own synthetic.json outside the repository and substitute its path above. Minimal input shape

    {"case_id":"SYNTH","demographics":{},"clinical_context":"fixture","canonical_text":"Fictional conditions A and B have competing goals.","task":"Draft a structured plan for this fictional example.","source":"reconstructed"}

Use the same model across branches. The manuscript identifies DeepSeek-V4-Pro. Choose the provider-specific model identifier and settings explicitly. The command prints plans to standard output. Cache and call traces are created in a temporary directory during each run. Output and temporary files may contain original input. Do not publish them.

## Scope

The release covers planning and routing only. It contains no study cases, reference standards, physician submissions, scoring, statistical analyses or plotting scripts. The tests cannot reconstruct the reported study results. For research only. Do not use outputs for patient care.
