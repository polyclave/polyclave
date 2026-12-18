# The Polyclave library service. Built and published by .github/workflows/library-image.yml as
# ghcr.io/polyclave/library:<VERSION>. The base image comes from our mirror (mirror/images.txt);
# every Python package is pinned with its hash. Runs as a non-root user.
FROM ghcr.io/polyclave/mirror/library/python:3.13-slim

ARG VERSION=dev
LABEL org.opencontainers.image.source="https://github.com/polyclave/polyclave" \
      org.opencontainers.image.title="polyclave-library" \
      org.opencontainers.image.description="Polyclave library service: folders, their rules and where records sit" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.licenses="Apache-2.0"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    LIBRARY_VERSION=${VERSION}

WORKDIR /app
COPY requirements.txt .
RUN pip install --require-hashes --no-deps -r requirements.txt \
 && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin library
COPY library/ library/

USER 10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "library.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-server-header"]
