FROM python:3.11-slim

WORKDIR /app

# System deps for chromadb / onnxruntime
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Pre-create storage directories
RUN mkdir -p app/storage/images app/storage/chroma

EXPOSE 8000

# Single worker: ChromaDB embedded uses file locks that break with multiple processes.
# Scale out via ChromaDB server mode + multiple app replicas instead.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
