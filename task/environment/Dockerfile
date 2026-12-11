FROM python:3.12-slim

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir "pytest>=8,<10" "ruff>=0.6,<1"

COPY repo/ /app/
COPY GUIDELINES.md /app/GUIDELINES.md

RUN pip install --no-cache-dir --no-deps -e /app

CMD ["python", "-m", "pytest", "-q"]
