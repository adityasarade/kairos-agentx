FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    KAIROS_OFFLINE=1

WORKDIR /app
COPY kairos/ kairos/
COPY starter_kit/ starter_kit/
COPY demo/ demo/
COPY outputs/dev_results.jsonl outputs/dev_results.jsonl

USER 65532:65532
EXPOSE 8080 8777
HEALTHCHECK --interval=30s --timeout=3s CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2).close()"]
CMD ["python3", "-m", "kairos.service", "--host", "0.0.0.0", "--port", "8080", "--demo-port", "8777"]
