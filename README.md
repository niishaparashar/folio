# Folio · The Observer

An editorial blogging platform for people who want to write in their own voice.
Folio combines a React interface with Django REST services for accounts, posts,
comments and research. AI retrieves Wikipedia introductions and available scholarly abstracts from Crossref, then answers the user's question directly with relevant citations where available; it does **not** write the
article for the author. Writing analysis exposes the original six-criterion weighted human-like/AI-like style score alongside descriptive linguistic metrics. These are not probabilities of authorship or proof of how much text was written by AI.

## Run locally with Docker Compose

Requirements: Docker Desktop with Compose v2, Python 3 (only for generating
local credentials), and an internet connection to pull/build the images.

```sh
python scripts/init_env.py
docker compose up -d --build --wait
```

Open **http://localhost:5173**. Register an account, browse the feed, create and
edit private drafts, publish immutable articles, and comment. The gateway serves the compiled React app and
proxies all API calls through one origin. No direct service or database ports are
published. Change `FOLIO_PORT` in `.env` if port 5173 is occupied.

The generator adds missing settings to your ignored `.env` and never prints or
overwrites existing credentials. Set `GROQ_API_KEY` in that file only if you want
research assistance; independent source lookup and the rest of Folio work without a key.
The default model is `openai/gpt-oss-20b`; override it using `GROQ_MODEL` if your account supports a different model. The previous Llama 3.3 default was retired for non-enterprise accounts ([Groq deprecation notice](https://console.groq.com/docs/deprecations)). No live provider account is
needed for the tests.

**Upgrading an older local installation:** back up your database first. Keep the
actual credentials of your existing `postgres_data` volume in `.env`; a new
`POSTGRES_PASSWORD` does not change an existing PostgreSQL role's password.
Generate fresh Django, JWT and internal-service secrets (never reuse previously
published development keys). Existing JWT sessions will need to sign in again.
The new migrations are additive and preserve published posts. Do not delete
the volume to resolve a credential problem.

Useful commands:

```sh
docker compose ps
docker compose logs --tail 100
docker compose stop
docker compose start
docker compose down
```

`down` leaves the named database volume intact. Do not add `--volumes` unless
you intentionally want to delete local data.

## Account authentication

Existing accounts still sign in with their email address and password. New
email registrations require a six-digit email verification code before creating
the account. Forgot password for existing password-based accounts uses a separate code and email template. Provider-only accounts sign in using their connected provider. Successful
password reset replaces the password and revokes existing refresh tokens; an
already-issued access token can remain usable for up to its existing 15-minute
lifetime. No OTP is required during regular password sign-in.

OTP security limits: codes expire after 10 minutes and are single-use; five wrong attempts invalidate a challenge, resend cooldown is 60 seconds, three sends/hour/email/purpose, 20 sends/hour/IP/purpose, 30 verification attempts/minute/IP/purpose. Existing login and registration limits remain. OAuth attempts expire after 10 minutes; completion after 5 minutes. OAuth endpoint limits are 10 starts, 30 callbacks and 20 completions per minute per IP.

### Configure transactional email (Brevo)

1. Run `python scripts/init_env.py` to append missing variables to your ignored
   local `.env` without replacing existing values.
2. In [Brevo](https://app.brevo.com/), configure a verified sender address and
   create a server-side API key. Set `BREVO_API_KEY`, `BREVO_SENDER_EMAIL` and
   optionally `BREVO_SENDER_NAME` in `.env`.
3. Preserve the randomly generated `FOLIO_EMAIL_OTP_SECRET`. Never commit
   these credentials or paste them into a chat, browser JavaScript or URL.
4. Leave `FOLIO_REQUIRE_EMAIL_VERIFICATION=True` for normal use. New email
   registrations are blocked if mail delivery is not configured; existing users
   can still sign in with a password. Disposable CI tests explicitly disable
   email verification for pre-existing non-OTP test scenarios.

The Brevo free plan has a daily sending quota, shared with other applications
using the same Brevo account. Failed or deferred delivery is not proof that a
user received an OTP; test a real disposable account and verify inbox delivery.
No paid email subscription is needed for development.

### Configure Google and GitHub sign-in

Set `FOLIO_OAUTH_ORIGIN=http://localhost:5173` (exactly the address used to
visit Folio; update when the local port changes). Do not use a private client
secret in the React application. Each provider is optional until configured.

- [Google Cloud Console](https://console.cloud.google.com/apis/credentials):
  create an OAuth Web application client. Set its authorized redirect URI to
  `http://localhost:5173/api/auth/oauth/google/callback/`. Configure the OAuth
  consent screen and test users when required. Put the resulting client ID and
  client secret in `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET`.
- [GitHub OAuth apps](https://github.com/settings/developers): register a new
  OAuth app, use `http://localhost:5173` for its homepage and
  `http://localhost:5173/api/auth/oauth/github/callback/` for its authorization
  callback URL. Put its client ID and client secret in
  `GITHUB_OAUTH_CLIENT_ID` and `GITHUB_OAUTH_CLIENT_SECRET`.

After configuring credentials, rebuild the auth service and frontend. The first
time a new user signs in with a provider, Folio verifies the provider identity
and lets them choose a unique username. Existing Folio accounts are never
silently replaced or linked just because provider email matches. Sign in with
the existing Folio password and connect each desired provider from your own
profile. OAuth uses only identity/email scopes, not repository or broader Google
permissions. Provider secrets and tokens never belong in local storage.

For public hosting, configure the exact HTTPS origin and callbacks, enable
secure transport, and use separate production provider credentials. No
Kubernetes manifests or infrastructure are changed by this feature.

## Architecture

```mermaid
flowchart LR
    Browser[React browser] --> Gateway[Nginx gateway + static build]
    Gateway --> Auth[Auth service]
    Gateway --> Posts[Post service]
    Gateway --> Comments[Comment service]
    Gateway --> AI[AI and writing service]
    Comments -->|Verify published post owner| Posts
    Comments -->|Authenticated notification event| Auth
    Auth --> DB[(PostgreSQL)]
    Posts --> DB
    Comments --> DB
    AI --> DB
    Auth & Posts & Comments & AI --> Cache[(Redis throttle cache)]
    Auth -->|Verification and password-reset codes| Brevo[Brevo API]
    Auth -->|Server-side identity verification| IdPs[Google and GitHub]
    AI -->|Optional research brief synthesis| Groq[Groq API]
    AI -->|Source metadata lookup| Sources[Wikipedia and Crossref]
```

The four services own separate Django apps and tables but currently share one
PostgreSQL instance/database in Compose. This is a deliberate local development
trade-off: no claim of independent database ownership or deployed Kubernetes.
Services are started in dependency order; health checks verify database
connectivity instead of fixed startup sleeps. The gateway blocks the internal
notification-creation path from browsers.

| Service | Responsibility |
|---|---|
| Auth | Email verification, password sign-in/reset, Google and GitHub sign-in, rotating JWT refresh, logout, profile, follow, notifications |
| Posts | Paginated feed, search, tags, published posts, private drafts, likes |
| Comments | Comments on verified existing posts; authenticated notification delivery |
| AI | Six-criterion writing-style heuristic and descriptive metrics, question-first research answers and independent Wikipedia/Crossref source metadata |

## Main API paths

All paths below are relative to the gateway.

- `POST /api/auth/register/` (with email challenge ID and code), `POST /api/auth/login/`
- `GET /api/auth/email-otp/config/`, `POST /api/auth/email-otp/signup/request/`, `POST /api/auth/email-otp/reset/request/`, `POST /api/auth/email-otp/reset/complete/`
- `GET /api/auth/oauth/config/`, `POST /api/auth/oauth/{provider}/start/`, provider callback GET, `POST /api/auth/oauth/exchange/`
- `POST /api/auth/token/refresh/`, `POST /api/auth/logout/` (refresh token in request)
- `GET/PUT /api/auth/profile/`, `GET /api/auth/users/{username}/`
- `POST/DELETE /api/auth/profile/avatar/` (authenticated, multipart field `image` for upload); `GET /api/auth/users/{username}/avatar/` returns the public normalized profile image
- `POST /api/auth/users/{username}/follow/`
- `GET /api/posts/?page=1&page_size=20&search=...&tag=...&author=...`
  returns `count`, `next`, `previous`, `results` with bounded excerpts, tags
  and likes state; full content is only in the detail endpoint
- `POST /api/posts/create/`, `GET/DELETE /api/posts/{id}/` (published articles cannot be edited; their authors may delete them)
- `POST /api/posts/images/` (authenticated, multipart `image`); `GET /api/posts/images/{uuid}/` serves the owner's image or a published image
- `GET/POST /api/posts/drafts/`, `GET/PATCH/DELETE /api/posts/drafts/{id}/`,
  `POST /api/posts/drafts/{id}/publish/`
- `POST /api/posts/{id}/like/` accepts optional `{"liked": true}` for an idempotent update
- `GET /api/comments/{post_id}/`, `POST /api/comments/`
- `GET /api/auth/notifications/` and `GET /api/posts/notifications/`;
  `POST .../notifications/read/` marks the caller's notifications as read
- `POST /api/ai/analyze-writing/` with `{"content":"..."}`
- `POST /api/ai/research-sources/` with `{"topic":"..."}` (links to retrieved source records)
- `POST /api/ai/generate-blog/` with `{"topic":"..."}` (legacy route name;
  returns a direct answer with an adaptive structure and relevant citations rather than a completed article)

When a Groq key is configured, both research actions make one short query-reformulation request to turn the entered question into focused search terms. Find Sources can still work without Groq using the original query. Wikipedia and Crossref receive only search terms, never the article; source candidates are filtered and ranked for topical match. Find Sources returns real metadata links, not verified facts, and shows the effective search terms. AI Research also fetches introductory Wikipedia extracts and available Crossref abstracts, sends the original question and relevant bounded source evidence to Groq for its answer, and renders citations from retrieved source records. Metadata-only records are further reading, not evidence. AI Research returns Groq's free-form Markdown answer rather than requesting structured JSON; headings and lists depend on the question. Only citations to real retrieved excerpts are clickable, and unrelated uncited search records are not displayed. If retrieval fails or finds no useful excerpts, the answer still renders and is labelled as model knowledge. AI synthesis is not an independent fact-check, and current claims without adequate evidence should remain unconfirmed.

Mutating resources require access tokens. Drafts are owner-only; published
articles can be read by anyone. Use `Authorization: Bearer <access token>`.

### Image uploads

Profile photos and article images use the existing PostgreSQL database in separate image records. The existing database backup and persistent volume include the images; the additive migrations do not replace existing user or article data. No paid storage service or ephemeral container directory is required. The API is same-origin, so a future object-storage implementation can keep the same frontend URLs.

- Upload a still JPEG, PNG or WebP file up to 5 MiB; other formats, malformed files, and animations are rejected. Images are decoded with bounded dimensions and converted to metadata-free WebP; avatar maximum output edge is 512 pixels, article image maximum edge is 1920 pixels. Avatar input is limited to 16 megapixels, article input to 25 megapixels and 16,384 pixels per side, for decoder memory safety.
- Avatar and article upload endpoints each have a separate 10-upload/minute per-account limit. Only those two gateway routes allow a 6 MiB multipart body; the existing 1 MiB limit stays elsewhere.
- A profile photo can be replaced or removed only by its owner. Uploaded article images are private to the owner until a published post references them. The editor previews private images through authenticated requests without making their URLs public. Deleting the last published article that references an image makes the image private again. Unused article image records are retained privately; no automated deletion of draft assets occurs.
- For a public deployment, plan database/storage budgets, abuse quotas and backups before launch. An object store and unused-image lifecycle can be added separately; Kubernetes and cloud configuration are intentionally untouched.

## Security and reliability

- Django secret keys differ per service; one separate, random JWT signing
  key verifies short-lived access tokens across services. Refresh tokens
  rotate and are blacklisted at refresh/logout. Issuer/audience checks prevent
  unrelated JWTs being accepted. Existing access tokens expire after 15 minutes.
- Explicit allowed hosts/CORS origins, debug off in Compose, generic errors, bounded
  input, account ownership enforcement and Redis-backed rate limiting.
- Internal comment notification calls use a separate service credential and
  authoritative author lookup; duplicate events are idempotent. Notification
  delivery is best-effort if the auth service is unavailable (logged, not yet a
  durable outbox).
- The browser keeps bearer tokens in a single localStorage record, not HttpOnly
  cookies. A Content Security Policy and safe Markdown rendering reduce script
  injection exposure; a future public deployment may choose cookie-based auth.
  Draft recovery copies are account-scoped local browser storage.
- Feed pagination, bounded excerpt queries, database indexes and aggregate
  queries avoid per-post database lookups. Draft publication is transactional.
- PostgreSQL holds durable data; Redis is an ephemeral cache, not a source of truth.
- The supplied Compose stack is deliberately **bound to loopback HTTP**.
  Before any public deployment configure appropriate TLS, explicit hosts,
  `FOLIO_SECURE_TRANSPORT=True`, secure proxy handling and secret management;
  do not simply expose this development machine to the internet.
  Django defaults to secure transport outside the local Compose configuration.

## Development and testing

Frontend:

```sh
cd frontend
npm ci
npm run lint
npm run build
```

Vite's development server proxies `/api` to service-specific local ports by
default. For separate local dev servers, configure `DEV_AUTH_TARGET`,
`DEV_POST_TARGET`, `DEV_COMMENT_TARGET`, `DEV_AI_TARGET` in your frontend
environment. The built frontend uses same-origin APIs by default; optional
`VITE_*_URL` settings support explicitly configured separate origins at build time.

Backend tests use disposable databases and mock external AI/network calls.
CI runs the four suites against PostgreSQL and builds/lints React, then starts
an isolated Compose stack and exercises the gateway through HTTP and a browser.
The smoke tests create synthetic accounts and posts and must only run against
a disposable stack.

For independently running a service's tests, install its requirements in a
virtual environment, configure test-only secrets and PostgreSQL, and run
`python manage.py test -v 2` from its service directory.
For a quick disposable SQLite check, set `DEBUG=True`,
`FOLIO_TEST_SQLITE=1`, and distinct long test-only `SECRET_KEY` and
`JWT_SIGNING_KEY`. PostgreSQL CI is the authoritative database test.

## What is intentionally left to implement

Kubernetes manifests, cloud infrastructure and a public deployment are not part
of this version. The `k8s/` and `infrastructure/` folders remain unchanged
for the author's own learning. The Docker stack and service health endpoints
are a starting point, not a claim of an existing AWS or EKS deployment.
