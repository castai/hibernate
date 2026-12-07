FROM cgr.dev/chainguard/python:latest-dev AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN python -m venv /app/venv && python -m venv /tmp/poetry
RUN /tmp/poetry/bin/pip install poetry poetry-plugin-export

COPY /app/pyproject.toml /app/poetry.lock ./
RUN /tmp/poetry/bin/poetry export --without dev --format requirements.txt --output requirements.txt \
    && /app/venv/bin/pip install -r requirements.txt \
    && /app/venv/bin/pip uninstall --yes pip

FROM cgr.dev/chainguard/python:latest

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/venv/bin:$PATH"

WORKDIR /app

COPY --from=builder /app/venv /app/venv
COPY app/main.py app/cast_utils.py app/k8s_utils.py app/utils.py ./

ENTRYPOINT ["python", "/app/main.py"]
