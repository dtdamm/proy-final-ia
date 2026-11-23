# Build context is the repo root: ingest reuses backend/app (settings and the OpenSearch index definition).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv

RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu
COPY backend/requirements.txt backend-requirements.txt
COPY ingest/requirements.txt ingest-requirements.txt
RUN pip install --no-cache-dir -r backend-requirements.txt -r ingest-requirements.txt

COPY backend/app ./app
COPY ingest/pipeline.py .

CMD ["python", "pipeline.py"]
