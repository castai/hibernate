FROM cgr.dev/chainguard/python:latest-dev@sha256:f986be537cd1915982904bb071821cc97b4dedf65e79bfad394c1c2d35dca159 AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN python -m venv /app/venv && python -m venv /tmp/poetry
RUN /tmp/poetry/bin/pip install 'poetry==2.5.2' 'poetry-plugin-export==1.10.2'

COPY /app/pyproject.toml /app/poetry.lock ./
RUN /tmp/poetry/bin/poetry export --without dev --format requirements.txt --output requirements.txt \
    && /app/venv/bin/pip install -r requirements.txt \
    && /app/venv/bin/pip uninstall --yes pip
COPY app/ /tmp/app-source/
RUN mkdir -p /tmp/runtime \
    && cp /tmp/app-source/*.py /tmp/runtime/ \
    && rm -f /tmp/runtime/test*.py
RUN --mount=type=bind,source=app,target=/test,readonly \
    /app/venv/bin/python -m unittest discover -v -s /test -p 'test_*.py'

FROM cgr.dev/chainguard/python:latest@sha256:dbf4eef72b07e2112cc104eec4fed2ddf58d2a7e2e488283371f96bab9b94ae8

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/venv/bin:$PATH"

WORKDIR /app

COPY --from=builder /app/venv /app/venv
COPY --from=builder /tmp/runtime/ ./

ENTRYPOINT ["python", "/app/main.py"]
