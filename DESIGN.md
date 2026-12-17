# Design summary (finalized POC)

## Decisions

| Topic | Decision |
|-------|----------|
| Packaging | Separate repo + Docker image `cephci-ai-log-triage` |
| Facts | Deterministic parsers (CephCI / pytest / generic) |
| Known patterns | YAML rules; Critical cannot be downgraded by LLM |
| LLM | Optional Ollama (real inference, no mocks) |
| CI Pass/Fail | Out of scope — never decided by this tool |
| Autonomous decision agent | **No** — improve rules/evidence instead |
| Relation to CephCI | Layer B offline diagnosis; Layer A hard-fail stays in `run.py` |

## Pipeline

`logs → parsers → rules → (optional LLM) → report.html + report.json`

## Invoke anywhere

```bash
docker run --rm \
  -v /path/to/run_dir:/data/input:ro \
  -v /path/to/out:/data/output \
  cephci-ai-log-triage:poc \
  triage --input /data/input --output /data/output --framework cephci --no-llm
```

See [README.md](README.md) for full runbook.
