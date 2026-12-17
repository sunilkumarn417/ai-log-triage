# AI Log Triage Agent (POC)

Portable **containerized** test-log triage for CephCI (and generic) runs.

**Runtime:** **Podman** (preferred on this laptop) **or Docker** — same `Dockerfile` / `Containerfile` and `compose.yaml`.

**Pipeline:** parse facts → **YAML rules** → optional **local LLM** (Ollama) → HTML + JSON report.

- Deterministic parsers and rules own **facts** and Critical classification.
- The LLM is **advisory only** (never flips CI Pass/Fail; cannot downgrade Critical rules).
- **No mocked LLM responses.** If Ollama is required and unavailable, the run fails clearly. Use `--no-llm` for facts+rules only.

This is **Layer B** (offline diagnosis). Live cluster silent-crash hard-fail belongs in CephCI `run.py` (Layer A), not here.

---

## Choose a runtime

| | Podman | Docker |
|--|--------|--------|
| Start engine | `podman machine start` | Start **Docker Desktop** (or Colima) |
| Check | `podman info` | `docker info` |
| Image name used below | `localhost/cephci-ai-log-triage:poc` | `cephci-ai-log-triage:poc` |

If you see `Cannot connect to the Docker daemon`, either start Docker Desktop **or** use the Podman column.

---

## Quick start (rules only — no model)

### Without containers (local venv)

```bash
cd /path/to/ai-log-triage

mkdir -p input/my_run output/my_run
# cp -a /path/to/real/run_dir/. input/my_run/

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python -m app.main triage \
  --input input/my_run \
  --output output/my_run \
  --framework cephci \
  --no-llm

open output/my_run/report.html
```

### Build image

```bash
# Podman
podman machine start   # macOS, if needed
podman build -t localhost/cephci-ai-log-triage:poc .

# Docker
docker build -t cephci-ai-log-triage:poc .
```

### Run (facts + rules only)

```bash
# Podman
podman run --rm \
  -v /abs/path/to/real/run_dir:/data/input:ro \
  -v /abs/path/to/out:/data/output \
  -v "$(pwd)/config:/app/config:ro" \
  localhost/cephci-ai-log-triage:poc \
  triage --input /data/input --output /data/output --framework cephci --no-llm

# Docker
docker run --rm \
  -v /abs/path/to/real/run_dir:/data/input:ro \
  -v /abs/path/to/out:/data/output \
  -v "$(pwd)/config:/app/config:ro" \
  cephci-ai-log-triage:poc \
  triage --input /data/input --output /data/output --framework cephci --no-llm
```

Example with the local PR-6460 download:

```bash
# Podman
podman run --rm \
  -v "$(pwd)/input/PR-6460/6460:/data/input:ro" \
  -v "$(pwd)/output/PR-6460:/data/output" \
  -v "$(pwd)/config:/app/config:ro" \
  localhost/cephci-ai-log-triage:poc \
  triage --input /data/input --output /data/output --framework cephci --no-llm

# Docker
docker run --rm \
  -v "$(pwd)/input/PR-6460/6460:/data/input:ro" \
  -v "$(pwd)/output/PR-6460:/data/output" \
  -v "$(pwd)/config:/app/config:ro" \
  cephci-ai-log-triage:poc \
  triage --input /data/input --output /data/output --framework cephci --no-llm
```

---

## With real Ollama LLM

### Compose (app + Ollama)

```bash
# Podman
podman machine start
podman compose up -d ollama
podman compose exec ollama ollama pull qwen2.5:0.5b
podman compose run --rm triage-app \
  triage --input /data/input/my_run --output /data/output/my_run --framework cephci

# Docker
docker compose up -d ollama
docker compose exec ollama ollama pull qwen2.5:0.5b
docker compose run --rm triage-app \
  triage --input /data/input/my_run --output /data/output/my_run --framework cephci
```

Place logs under `./input/my_run` first.  
If `podman compose` is missing: `podman-compose` (same `compose.yaml`).

### Standalone image talking to Ollama on the host

```bash
# Podman (Ollama published on host :11434)
podman run --rm \
  -e OLLAMA_HOST=http://host.containers.internal:11434 \
  -e OLLAMA_MODEL=qwen2.5:0.5b \
  -v /abs/path/to/real/run_dir:/data/input:ro \
  -v /abs/path/to/out:/data/output \
  -v "$(pwd)/config:/app/config:ro" \
  localhost/cephci-ai-log-triage:poc \
  triage --input /data/input --output /data/output --framework cephci

# Docker
docker run --rm --add-host=host.docker.internal:host-gateway \
  -e OLLAMA_HOST=http://host.docker.internal:11434 \
  -e OLLAMA_MODEL=qwen2.5:0.5b \
  -v /abs/path/to/real/run_dir:/data/input:ro \
  -v /abs/path/to/out:/data/output \
  -v "$(pwd)/config:/app/config:ro" \
  cephci-ai-log-triage:poc \
  triage --input /data/input --output /data/output --framework cephci
```

On Linux, if the host alias is unavailable, use `--network host` and `OLLAMA_HOST=http://127.0.0.1:11434`.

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
| `Cannot connect to the Docker daemon` | Start Docker Desktop **or** switch to Podman: `podman machine start` |
| `Cannot connect to Podman` / connection refused | `podman machine stop && podman machine start`; unset `DOCKER_HOST` / `CONTAINER_HOST` if set |
| `Cannot reach Ollama` | Start Ollama via compose, or pass `--no-llm` |
| `Model not found` | `podman compose exec ollama ollama pull qwen2.5:0.5b` (or `docker compose exec …`) |
| Empty report | Confirm `--input` has `.log`/`.err` or `xunit.xml` |
| Wrong classification | Add/adjust YAML rules; re-run with `--no-llm` to isolate |

---

## Layout

```text
ai-log-triage/
├── Dockerfile / Containerfile   # same image; Podman or Docker
├── compose.yaml                 # podman compose or docker compose
├── app/                         # parsers, rules_engine, llm_client, report
├── config/rules/                # YAML rule packs
├── templates/                   # report.html.j2
├── input/                       # mount real logs here
└── output/                      # reports land here
```

## License / status

POC for Red Hat Storage QE experimentation. Not a CI gate by itself.
