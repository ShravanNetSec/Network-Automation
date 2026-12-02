# Image for all mock API servers. Build from the repository root:
#   docker build -f shared/lab/mocks/Dockerfile -t netauto-mocks:0.1.0 .
FROM python:3.11.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY pyproject.toml README.md ./
COPY shared/python ./shared/python
COPY shared/lab/mocks ./shared/lab/mocks
RUN pip install --no-cache-dir . && useradd --uid 10001 --no-create-home mock

USER mock
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8000/_mock/health'); sys.exit(0)"
ENTRYPOINT ["netauto-mock"]
CMD ["panos", "--host", "0.0.0.0", "--port", "8000"]
