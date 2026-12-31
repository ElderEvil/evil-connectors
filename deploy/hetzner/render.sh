#!/usr/bin/env bash
# Render locally. This script makes no cluster calls.
set -eu
cd "$(dirname "$0")"
[[ ${CONNECTION_UUID:?} =~ ^[a-f0-9]{8}-([a-f0-9]{4}-){3}[a-f0-9]{12}$ ]]
[[ ${CONNECTORS_IMAGE:?} =~ ^[a-z0-9./:_-]+@sha256:[a-f0-9]{64}$ ]]
for ip in "${KUBE_API_IP:?}" "${KUBE_SERVICE_IP:?}"; do
    python3 -c 'import ipaddress,sys; ipaddress.IPv4Address(sys.argv[1])' "$ip"
done
digest=${CONNECTORS_IMAGE##*@sha256:}
for manifest in access.yaml database.yaml app.yaml workloads.yaml ingress.yaml; do
    [[ -z ${1:-} || "$1" == "$manifest" ]] || continue
    echo '---'
    sed -e "s/CONNECTION_UUID/$CONNECTION_UUID/g" \
        -e "s/RELEASE_ID/${digest:0:12}/g" \
        -e "s|CONNECTORS_IMAGE|$CONNECTORS_IMAGE|g" \
        -e "s/KUBE_API_IP/$KUBE_API_IP/g" \
        -e "s/KUBE_SERVICE_IP/$KUBE_SERVICE_IP/g" "$manifest"
done
