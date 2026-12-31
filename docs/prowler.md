# Private Prowler report service

The [report manifests](../deploy/prowler/) run a dedicated Connectors instance in `evil-connectors-staging`. Only the fixed report GET route is exposed over cluster-internal HTTPS. The proxy listens on 8443, the API binds to loopback, and no public Ingress, DNS change, pipeline worker, scheduler or AI provider is needed. The client must resolve cluster DNS, have egress to this service and trust the service CA. The client operator controls those prerequisites independently.

## Release preparation

1. Obtain deployment approval. Confirm the `posture` and `evil-connectors-staging` namespaces, cert-manager, the default local storage class, spare capacity and network policy enforcement. Back up existing application data and encryption keys before upgrades.
2. Build the reviewed commit using `backend/Dockerfile`. Push to the private cluster registry and record the immutable digest. Set `CONNECTORS_IMAGE` to the full image reference ending in `@sha256:…`, `CONNECTION_UUID` to the reserved UUID, and `KUBE_API_IP` and `KUBE_SERVICE_IP` to the IPv4 addresses of the default Kubernetes API endpoint and Service. Verify the endpoint port is 6443.
3. Provision two Kubernetes Secrets in the Connectors namespace from the private secret manager. The `postgres` Secret needs `POSTGRES_DB=app` and a random `POSTGRES_PASSWORD`. The `app` Secret needs the matching psycopg `DATABASE_URL` for host `postgres`, independent high-entropy `SECRET_KEY` and `JWT_SECRET_KEY` values, `FIRST_SUPERUSER` and a unique random `FIRST_SUPERUSER_PASSWORD`. Keep the encryption secret stable. Never put secrets in manifests, CLI arguments or logs.
4. Render with `bash deploy/prowler/render.sh > report-release.yaml` outside the worktree or redirect to an absolute private path. Run `kubectl apply --dry-run=server -f report-release.yaml` and review the result. Apply only the approved release. Wait for PostgreSQL, certificate issuance and the report-reader rollout. The init container migrates the dedicated database and provisions the reserved connection idempotently. It refuses conflicting or deleted IDs. The API alone mounts the rotating service account token and Kubernetes CA. Its Role grants only `get` for `posture/prowler-report`.
5. Verify the reader can get that one ConfigMap and cannot list ConfigMaps, read another name or read Secrets. Confirm the service address is private. The [report format](access.md#kubernetes-reports) must pass validation before live acceptance. A missing ConfigMap returns 503. No sample report is published by this release.

## Handoff and rotation

The origin is `https://prowler.evil-connectors-staging.svc.cluster.local`. Append `/api/v1/connectors/{connection_id}/prowler`. Keep the UUID stable on upgrades. The receiving operator needs the origin, UUID, public report CA certificate and a **Connectors read-only key**. Never send a Kubernetes token, TLS private key, kubeconfig or application secret.

After approval and rollout, use an authenticated operator shell with tracing disabled. Run this outside the repository on an encrypted filesystem or private tmpfs. The issue command displays the key ID and expiry on stderr. Its stdout contains the credential exactly once.

```bash
set -eu
umask 077
handoff=$(mktemp -d)
ns=evil-connectors-staging
kubectl -n "$ns" get secret report-server -o jsonpath='{.data.ca\.crt}' |
  base64 --decode > "$handoff/report-ca.crt"
openssl x509 -in "$handoff/report-ca.crt" -noout -fingerprint -sha256
kubectl -n "$ns" exec deployment/report-reader -c api -- \
  python -m app.modules.connectors.prowler_admin issue > "$handoff/connector-key"
test -s "$handoff/connector-key"
```

Verify the certificate fingerprint through an authenticated channel. Deliver the key using a restricted, expiring, single-use secret-manager share. Remove the temporary files after secure receipt. Keep the nonsecret key ID and expiry in the rotation record. Do not paste the key into chat or disable TLS verification. The service certificate renews through cert-manager. Reload the proxy through a controlled rollout before the active certificate expires.

Keys expire in 30 days. Issue a replacement, verify it over HTTPS and revoke the old key by ID. Revoke immediately on an interrupted handoff or suspected exposure.

```bash
kubectl -n evil-connectors-staging exec deployment/report-reader -c api -- \
  python -m app.modules.connectors.prowler_admin revoke --key-id "$OLD_KEY_ID"
```

Check for a 401 on the revoked key and a valid single-cluster CSV on the new key. Never enable consumer schedules during a Connectors release. To roll back, stop the report deployment, verify schema compatibility and restore the previous pinned image and matching configuration. Keep the database volume and secrets intact.
