FROM ghcr.io/thephaseless/byparr@sha256:874f719518f617d03a60e03411fc5d090647e1a877041e81f8dc965927c7deb6
USER root
RUN uv pip install --python /app/.venv/bin/python requests beautifulsoup4 lxml
USER 1000
ENTRYPOINT ["tini", "--", "/app/.venv/bin/python", "/indexify/scripts/byparr_source_worker.py"]
