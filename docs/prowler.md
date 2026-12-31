# Hetzner deployment and Prowler handoff

The [Hetzner manifests](../deploy/hetzner/) serve the full Evil Connectors UI, API and WebSockets at `https://connectors.evillab.tech`. Traefik terminates HTTPS using a Let's Encrypt certificate. Users sign in directly with administrator-created accounts. Registration, the AI assistant and Jev are disabled in this profile.

The login route admits five attempts per normalized account per minute. Success clears that account's counter. Traefik separately limits login requests to 12 per minute on average with a burst of six and three in flight. Report reads use a connection key and do not call login. Account counters are in process memory. Use one API process for this small node. Move counters to shared storage before scaling.

## Release preparation

1. Verify DNS, cert-manager's `letsencrypt` ClusterIssuer, Traefik's `default` namespace middleware, local storage, network policy enforcement and spare capacity. Confirm the `posture` and `evil-connectors-staging` namespaces. Follow [backup and recovery checks](k3s.md#acceptance-and-recovery) for upgrades.
2. Build from the reviewed revision with `backend/Dockerfile` and an empty `VITE_API_URL`. After deployment approval, copy the image to the private registry and verify its digest. Set `CONNECTORS_IMAGE` to the full reference ending in `@sha256:…`, `CONNECTION_UUID` to the reserved lowercase UUID, and `KUBE_API_IP` and `KUBE_SERVICE_IP` to the IPv4 addresses of the default Kubernetes API endpoint and Service. Verify the endpoint port is 6443.
3. Render with `bash deploy/hetzner/render.sh | kubectl apply --dry-run=server -f -`. Review all resources. For rollout, pass one filename at a time to the renderer, pipe the output to `kubectl apply -f -` and wait at each step below. Do not apply the combined dry-run stream as a release.

| Step | Action |
| --- | --- |
| `access.yaml` | Establish default-deny policies and one service account. Its Role allows only get on `posture/prowler-report`. Check that listing ConfigMaps and reading Secrets are denied. |
| Secrets | In `evil-connectors-staging`, provision `postgres` with `POSTGRES_DB=app` and a random `POSTGRES_PASSWORD`. Provision `app` with the matching psycopg `DATABASE_URL` for host `postgres`, independent random `SECRET_KEY` and `JWT_SECRET_KEY`, `FIRST_SUPERUSER` and a unique random `FIRST_SUPERUSER_PASSWORD`. Use a secret manager and back up the encryption secret separately. |
| `database.yaml` | Wait for the dedicated PostgreSQL deployment to become ready. |
| `app.yaml` | Wait for the digest-specific preparation Job to complete. It migrates the application database, seeds the administrator and provisions the connection idempotently. It refuses conflicting or deleted IDs. |
| `workloads.yaml` | Verify API readiness, worker heartbeat and the shared data PVC. Only the API mounts the rotating Kubernetes credentials. Verify audit retention and check memory pressure. |
| `ingress.yaml` | Wait for certificate readiness. Verify HTTP redirection, HTTPS, closed signup, login, WebSockets and the report path. |

By default, network policy allows DNS, application database access and API access to Kubernetes. SQLite and DuckDB use persistent storage. Allow specific remote data sources for the API and worker before using them. Keep the application database separate from user connectors.

## Handoff and rotation

Publish a [compatible report](access.md#kubernetes-reports) in `posture/prowler-report` under `data["prowler.csv"]` before live acceptance. A missing ConfigMap returns 503. The Connectors manifests do not publish sample reports or change any consumer resources.

Use `https://connectors.evillab.tech` as the origin and `/api/v1/connectors/{connection_id}/prowler` as the GET path. The consumer operator must allow HTTPS egress to this origin. Give them only the origin, stable connection UUID and read-only Connectors key. Never share the Kubernetes token, application secrets or administrator credentials.

After approval and rollout, issue the key in an authenticated operator shell with tracing disabled on a private encrypted filesystem or tmpfs. The key ID and expiry appear on stderr. Redirect stdout to a protected file or directly to a secret manager.

```bash
set -eu
umask 077
handoff=$(mktemp -d)
kubectl -n evil-connectors-staging exec deployment/connectors-api -c api -- \
  python -m app.modules.connectors.prowler_admin issue > "$handoff/connector-key"
test -s "$handoff/connector-key"
```

Deliver the credential through a restricted, expiring, single-use secret-manager share. Remove the temporary copy after receipt. Record the nonsecret key ID and expiry. The receiving operator sets `EVIL_CONNECTORS_URL`, `CONNECTION_ID` and `CONNECTORS_KEY` and omits `REPORT_FILE`. The downstream delivery token stays separate. Do not enable consumer schedules during a Connectors rollout.

Keys expire in 30 days. Verify a replacement over HTTPS before revoking the old key. Revoke immediately if a handoff fails or a key might have been exposed.

```bash
kubectl -n evil-connectors-staging exec deployment/connectors-api -c api -- \
  python -m app.modules.connectors.prowler_admin revoke --key-id "$OLD_KEY_ID"
```

Verify the revoked key returns 401. For rollback, pause schedules, stop the worker, check schema compatibility and restore the previous image and matching configuration. Preserve both persistent volumes and the encryption key.
