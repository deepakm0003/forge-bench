# ForgeBench task environment - pallets/click @ 8.5.1
# Builds the repository at the pinned base commit; no task-specific files
# (tests or solutions) are ever copied into this image.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates less \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN git init -q . \
 && git remote add origin https://github.com/pallets/click.git \
 && git fetch -q --depth 1 origin cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 \
 && git checkout -q cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 \
 && git config user.email "forge@localhost" \
 && git config user.name "forge"

RUN pip install --no-cache-dir -e . pytest==8.4.1
