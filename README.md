# AI Log Triage Agent (POC)

Portable **containerized** test-log triage for CephCI (and generic) runs.

**Pipeline:** parse facts → **YAML rules** → optional **local LLM** (Ollama) → HTML + JSON report.

- Deterministic parsers and rules own **facts** and Critical classification.
- The LLM is **advisory only** (never flips CI Pass/Fail; cannot downgrade Critical rules).
- **No mocked LLM responses.** If Ollama is required and unavailable, the run fails clearly. Use `--no-llm` for facts+rules only.

This is **Layer B** (offline diagnosis). Live cluster silent-crash hard-fail belongs in CephCI `run.py` (Layer A), not here.

---

## Quick start (rules only — no model)

```bash
cd /path/to/ai-log-triage

# Put a real CephCI run directory here (Jenkins/Magna download or local run.py output)
mkdir -p input/my_run output/my_run
# cp -a /path/to/real/run_dir/. input/my_run/
# or: ln -s /path/to/real/run_dir input/my_run

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python -m app.main triage \
  --input input/my_run \
  --output output/my_run \
  --framework cephci \
  --no-llm

open output/my_run/report.html   # or xdg-open
```

---

## Container image (call anywhere)

```bash
docker build -t cephci-ai-log-triage:poc .

# Facts + rules only
docker run --rm \
  -v /abs/path/to/real/run_dir:/data/input:ro \
  -v /abs/path/to/out:/data/output \
  -v "$(pwd)/config:/app/config:ro" \
  cephci-ai-log-triage:poc \
  triage --input /data/input --output /data/output --framework cephci --no-llm
```

### With real Ollama LLM

```bash
# Terminal A — start Ollama (Docker)
docker compose up -d ollama
docker compose exec ollama ollama pull qwen2.5:0.5b

# Terminal B — triage with LLM
docker run --rm --add-host=host.docker.internal:host-gateway \
  -e OLLAMA_HOST=http://host.docker.internal:11434 \
  -e OLLAMA_MODEL=qwen2.5:0.5b \
  -v /abs/path/to/real/run_dir:/data/input:ro \
  -v /abs/path/to/out:/data/output \
  -v "$(pwd)/config:/app/config:ro" \
  cephci-ai-log-triage:poc \
  triage --input /data/input --output /data/output --framework cephci
```

On Linux, if `host.docker.internal` is unavailable, use `--network host` and `OLLAMA_HOST=http://127.0.0.1:11434`.

Compose helper (app profile):

```bash
docker compose up -d ollama
docker compose exec ollama ollama pull qwen2.5:0.5b
docker compose run --rm triage-app \
  triage --input /data/input/my_run --output /data/output/my_run --framework cephci
```

Place logs under `./input/my_run` first.

---

## How to read results

| Section | Trust level |
|---------|-------------|
| **Observed facts** | High — parser extractions; open the cited file:line |
| **Rule hits** | High — deterministic YAML matches (Critical cannot be waived by LLM) |
| **AI diagnosis** | Advisory — hypotheses + recommended checks |
| **Limitations** | Read these — missing daemon logs, LLM errors, etc. |

Files written:

- `report.html` — human report  
- `report.json` — machine-readable  
- `evidence/*.json` — per-failure fact dumps  

---

## Rules (edit without changing the model)

Rule packs live in `config/rules/`:

- `cephci_critical.yaml` — crash, SIGSEGV/assert, coredump, OOM, Oops, Ganesha fatal  
- `common_failures.yaml` — timeout, network, config, test assert, cloud/SSH  

Add patterns as needed; remount `config/` or rebuild the image.

---

## Who decides what?

| Layer | Decides |
|-------|---------|
| Parsers | Which TC failed, messages, line refs |
| YAML rules | Critical tags + fixed classification when matched |
| LLM (optional) | Narrative / likely causes for ambiguous cases |
| This tool | **Never** suite Pass/Fail (that is CI / CephCI `run.py`) |

If the model is weak: improve **rules** and feed richer logs (crash summaries, daemon logs), do **not** add an autonomous decision agent.

---

## Expected inputs (real CephCI `run_dir`)

Useful contents:

- `*.log` / `*.err` per test  
- optional `xunit.xml`  
- optional `post_test_triage_summary.json` (from future Layer A)  
- optional `startup.log` / Jenkins console dump  

---

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| `Cannot reach Ollama` | Start Ollama or pass `--no-llm` |
| `Model not found` | `ollama pull qwen2.5:0.5b` |
| Empty report | Confirm `--input` has `.log`/`.err` or `xunit.xml` |
| Wrong classification | Add/adjust YAML rules; re-run with `--no-llm` to isolate |

---

## Layout

```text
ai-log-triage/
├── Dockerfile
├── compose.yaml
├── app/           # parsers, rules_engine, llm_client, report
├── config/rules/  # YAML rule packs
├── templates/     # report.html.j2
├── input/         # mount real logs here
└── output/        # reports land here
```

## License / status

POC for Red Hat Storage QE experimentation. Not a CI gate by itself.
