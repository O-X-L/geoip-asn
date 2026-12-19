# Builds the OXL IP-to-ASN databases (MMDB + JSON) inside a container.
# See scripts/run-container.sh for a convenient way to run it and
# copy the resulting databases back to the host.

FROM python:3.13-slim

ARG UID=1000

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    GEOIP_OUT_DIR=/var/local/geoip \
    GEOIP_WORK_DIR=/var/cache/geoip-asn \
    PATH=/home/geoip/.local/bin:/usr/local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

WORKDIR /app

COPY requirements.txt /app/requirements.txt

COPY src/build.py /app/build.py

# tini as PID 1 so SIGINT/SIGTERM are forwarded to the build and Ctrl+C works
RUN apt-get update \
    && apt-get install -y --no-install-recommends tini \
    && rm -rf /var/lib/apt/lists/*

# unprivileged service user - the container is run with --user "$(id -u):$(id -g)"
# so the build never runs as root and the UID matches the invoking user.
RUN useradd --create-home --shell /usr/sbin/nologin --uid $UID --user-group geoip \
    && mkdir -p "${GEOIP_OUT_DIR}" "${GEOIP_WORK_DIR}" \
    && chmod 0777 "${GEOIP_OUT_DIR}" "${GEOIP_WORK_DIR}"

USER geoip

RUN pip install --user -r /app/requirements.txt

ENTRYPOINT ["/usr/bin/tini", "--", "python3", "/app/build.py"]
