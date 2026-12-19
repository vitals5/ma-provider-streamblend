# The upstream entrypoint runs MA with persistent data in /data.
FROM ghcr.io/music-assistant/server:2.12.0.dev2026121903@sha256:e857a543b86e297f775d52f723fa38d1eeb2ad6f5d19b03435c53620b4b3715a
ENV PYTHONDEVMODE=1 PYTHONDONTWRITEBYTECODE=1
COPY streamblend/ /opt/test-providers/streamblend/
CMD ["--dev-providers-dir", "/opt/test-providers"]
