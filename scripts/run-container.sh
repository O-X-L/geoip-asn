#!/bin/bash

# Build the ASN databases inside a container and copy the resulting
# databases/files back to the host.
#
# Usage:
#   scripts/run-container.sh [output-dir]
#
# output-dir defaults to ./output (relative to the repository root).
#
# The PeeringDB sqlite cache and the downloaded BGP data are bind-mounted from
# the host (GEOIP_CACHE_DIR, default ./cache) so a full re-sync is only done
# when the cache is missing. Set GEOIP_REFRESH=1 to force a re-sync/download.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

# shellcheck source=scripts/util_container_engine.sh
source "${SCRIPT_DIR}/util_container_engine.sh"

IMAGE="geoip-asn-builder"
CONTAINER="geoip-asn-builder"
DB_DIR="/var/local/geoip"
WORK_DIR="/var/cache/geoip-asn"
OUTPUT_DIR="${1:-${PROJECT_DIR}/output}"
CACHE_DIR="${GEOIP_CACHE_DIR:-${PROJECT_DIR}/cache}"

echo "### BUILDING IMAGE '${IMAGE}' (using ${CONTAINER_ENGINE}) ###"
"${CONTAINER_ENGINE}" build --build-arg "UID=$(id -u)" -t "${IMAGE}" "${PROJECT_DIR}"

mkdir -p "${OUTPUT_DIR}" "${CACHE_DIR}"

# remove any leftover container from a previous run
"${CONTAINER_ENGINE}" rm -f "${CONTAINER}" >/dev/null 2>&1 || true

echo "### RUNNING BUILD ###"
# run as an unprivileged user with the invoking user's UID/GID (never root)
# the PeeringDB/BGP cache is bind-mounted so re-runs skip the full re-sync
# pass through any extra env-vars so the build can be tweaked
# (e.g. GEOIP_IPV6=0 GEOIP_JSON=0 GEOIP_REFRESH=1 GEOIP_PROGRESS=1 scripts/run-container.sh)
# shellcheck disable=SC2086
"${CONTAINER_ENGINE}" run --name "${CONTAINER}" --log-driver=none ${CONTAINER_ENGINE_ARGS} \
    --user "$(id -u):$(id -g)" \
    -e "GEOIP_REFRESH=${GEOIP_REFRESH:-0}" \
    -e "GEOIP_PROGRESS=${GEOIP_PROGRESS:-0}" \
    -v "${CACHE_DIR}:${WORK_DIR}" \
    "${IMAGE}"

echo "### COPYING DATABASES TO HOST (${OUTPUT_DIR}) ###"
"${CONTAINER_ENGINE}" cp "${CONTAINER}:${DB_DIR}/." "${OUTPUT_DIR}/"

"${CONTAINER_ENGINE}" rm -f "${CONTAINER}" >/dev/null 2>&1 || true

echo "### DONE ###"
ls -la "${OUTPUT_DIR}"
