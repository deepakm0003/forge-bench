# ForgeBench runner image: python + git + docker CLI + harbor 0.25.
# Run with the host Docker socket and the repo mounted at the same path:
#   docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
#     -v "$PWD:$PWD" -w "$PWD" forgebench validate
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates curl \
 && install -m 0755 -d /etc/apt/keyrings \
 && curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc \
 && echo "deb [signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian bookworm stable" \
      > /etc/apt/sources.list.d/docker.list \
 && apt-get update && apt-get install -y --no-install-recommends docker-ce-cli \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/forgebench
COPY pyproject.toml README.md ./
COPY forgebench ./forgebench
RUN pip install --no-cache-dir ".[harbor]"

RUN git config --global --add safe.directory '*'
ENTRYPOINT ["forge"]
CMD ["--help"]
