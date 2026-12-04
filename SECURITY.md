# Security

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private vulnerability reporting for this repository
(**Security → Report a vulnerability**). Describe what is affected, how to reproduce it and what an attacker gains.
You will get an answer within a week. A fix and an advisory follow once the issue is confirmed.

Only the latest release gets security fixes.

## How Lodestone protects itself

| Area | What is done |
|---|---|
| Sign-in | LDAP/AD bind with escaped filters; OIDC authorization code flow with PKCE, `state`, `nonce`, and `iss`/`aud`/`exp` checks against the IdP's JWKS; bcrypt for local passwords; equal timing for unknown names |
| Brute force | `LOGIN_MAX_FAILURES` failures lock a user name for `LOGIN_LOCK_MINUTES`; `LOGIN_MAX_FAILURES_IP` failures from one address block that address (password spraying) |
| Sessions | HttpOnly, `SameSite=Lax`, `Secure` cookie. Each token names a server-side session: sign-out ends it everywhere, an admin can end all sessions of a person (**Administration → Users → End all sessions**), deactivation ends them too |
| Cross-site requests | Writes from another site, sibling subdomains included, are refused by `Origin` / `Sec-Fetch-Site`. JSON endpoints also reject form posts |
| Access control | Roles of permissions, checked on every request; private projects answer 404 to outsiders; no one can grant rights they do not hold |
| Content | Markdown is sanitised (DOMPurify); a strict `Content-Security-Policy` allows only the app's own scripts; attachments are shown inline only when they are real raster images, everything else is a download with `CSP: sandbox` |
| Outgoing requests | Webhooks to private addresses are blocked (`WEBHOOK_ALLOW_PRIVATE`), and the request goes to the address that was checked, so DNS rebinding cannot redirect it. Imports are for administrators only because they reach any address |
| Secrets | Provider, SMTP and messenger secrets are encrypted in the database (`ENCRYPTION_KEY`); import credentials are deleted when the import ends |
| Transport | HSTS when `COOKIE_SECURE=true`; `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy` |
| Runtime | The image runs as an unprivileged user; the Helm chart uses a read-only root file system, drops all capabilities, and offers a NetworkPolicy |

## Hardening checklist for an installation

- Set long random `SECRET_KEY` and `ENCRYPTION_KEY`, keep them in a secret store.
- Serve only over HTTPS and keep `COOKIE_SECURE=true` (default).
- Turn on `networkPolicy.enabled` in Helm, or set `FORWARDED_ALLOW_IPS` to the proxy's addresses, so clients cannot fake their address.
- Use `LOCAL_ADMINS_ONLY=true` with LDAP or SSO, so local passwords exist only for the break-glass admin.
- Leave `WEBHOOK_ALLOW_PRIVATE=false` unless messengers are inside the network.
- Back up PostgreSQL and the attachment storage; restrict who can read both.
- Run `pip-audit -r backend/requirements.txt` and `npm audit` in `frontend/` before each release.
