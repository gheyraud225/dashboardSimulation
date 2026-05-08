# Multi-stage: build deps on full image, run on slim
FROM python:3.11-slim AS base

WORKDIR /app

# System deps for numpy/scipy on ARM64 (Raspberry Pi)
##RUN apt-get update && apt-get install -y --no-install-recommends \
##    gcc \
##    libatlas-base-dev \
##    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Data directory for persisting portfolio.json
RUN mkdir -p /app/data

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"

CMD ["streamlit", "run", "app.py", \
     "--server.address", "0.0.0.0", \
     "--server.port", "8501", \
     "--server.headless", "true", \
     "--browser.gatherUsageStats", "false"]
