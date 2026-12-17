# Podman-native alias for the same build as Dockerfile.
#   podman build -t localhost/cephci-ai-log-triage:poc .
#   # or: podman build -f Containerfile -t localhost/cephci-ai-log-triage:poc .

FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TRIAGE_CONFIG=/app/config/triage.yaml

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY config ./config
COPY templates ./templates

ENTRYPOINT ["python", "-m", "app.main"]
CMD ["--help"]
