# Operations

## Local administration

Run `manage.py migrate` before provisioning. Use `manage.py provision --org "Buyer" --username buyer-preparer --role preparer --create-org` once, then repeat without `--create-org` using a distinct username and `--role reviewer` or `--role viewer`. The command prompts for a password. For automated provisioning inject `MIZAN_PROVISION_PASSWORD` via a secret store. Use a password manager and distribute the credentials through the customer's existing secure process. `manage.py revoke_access USERNAME` disables access while preserving attribution. Use the provisioning command's help for details.

Make organization membership changes solely via trusted administration. Revoke user access when a role or assignment ends. Each user belongs to one organization. The preparer and reviewer must hold separate accounts. Review operators' database and export access independently of workspace access.

## Deploy behind HTTPS

The Dockerfile runs Gunicorn as a non-root user. Compose binds it to host loopback at port 8786 and expects a separate PostgreSQL instance reachable from the container. Use a trusted HTTPS reverse proxy with an exact host allowlist. Have the proxy replace client forwarding headers, set `X-Forwarded-Proto` to the actual scheme, cap request bodies at 6 MiB, limit request rates and time out slow uploads. Restrict direct access to the app. Disable `MIZAN_TRUST_PROXY` when the app terminates HTTPS itself. The container health check depends on the configured trusted proxy header.

Set production secrets `MIZAN_SECRET_KEY` and `MIZAN_AUDIT_KEY` separately, plus `MIZAN_ALLOWED_HOSTS`. Use a secret store and separate randomly generated keys of at least 50 characters. Rotating the session key need not affect historical ledger signatures. Retain the original audit key with protected backups. Plan any audit-key rotation as a supervised, verified migration that preserves audit history. Database configuration uses `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` and `POSTGRES_SSLMODE`. Use verified PostgreSQL TLS with the provider's CA for remote connections. Keep the application database private. Use a dedicated migration identity where the hosting setup supports it.

```sh
docker compose config --quiet
docker compose build
docker compose run --rm app python manage.py migrate --noinput
docker compose run --rm app python manage.py check --deploy
docker compose up -d
```

Provision the first tenant using the management commands in the container. Check `/health/`, static fonts and authenticated upload over the actual proxy. HSTS covers the application host. Django warns that subdomain HSTS and preloading are disabled. Decide those settings at the target domain after verifying its subdomains.

## Operations and privacy

- Use `manage.py purge_expired` regularly to remove expired previews, sessions and login counters. The ledger stores normalized rows and source hashes. Store original source documents and proof in the buyer's controlled system. The preview becomes unusable after 30 minutes. A cleanup schedule removes the stored preview.
- Run `manage.py verify_ledger` after restore and on a regular schedule. Snapshot digests and audit signatures detect changes while the signing key remains protected. The application and database operator can access sensitive data. If stronger operator accountability is required, store independently timestamped audit anchors in an approved location.
- Back up PostgreSQL, configuration and the audit key using separate, restricted storage. Encrypt in transit and at rest. Use native PostgreSQL backups or the provider's equivalent to preserve primary keys and full timestamp precision for journal signatures. Restore in an isolated environment, run migrations and the integrity command, then verify a sample of exported evidence and the finance totals before routing traffic.
- Define retention by agreement with the customer. Handle offboarding, legal holds, export and deletion across the database, backups and operational logs. Workspace evidence exports contain financial data and username identifiers. Share only the supplier packet with suppliers. Use an approved incident procedure and subprocessor list. See [compliance](COMPLIANCE.md).
- The app currently has operator-managed accounts and password authentication. For a live buyer, apply the organization’s identity, MFA and access-review policies at the approved gateway or add an approved identity integration. Independently review the production topology before onboarding sensitive data.
