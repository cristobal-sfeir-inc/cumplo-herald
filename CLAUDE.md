# cumplo-herald

## Overview
FastAPI service on Cloud Run that sends each alert once through every enabled channel of a user (WhatsApp through
Twilio, IFTTT, webhooks). Pub/Sub pushes the alerts through `cumplo-common`'s `PubSubMiddleware`.

## Build & Run
- Install deps: `poetry install`
- Start server locally: `uvicorn cumplo_herald.main:app --reload`
- Auto-fix lint + format: `make format`
- Verify code quality (CI gate): `make lint`
- Run tests: `poetry run pytest`

Python 3.13, Poetry 2.4.x.

## Code Quality
Three tools enforced at 120 cols — all three must agree before merging.

| Tool | Role | Command |
|---|---|---|
| Ruff | Lint + format | `make lint` / `make format` |
| basedpyright | Type checking | included in `make lint` |
| docformatter | Docstring style | included in `make lint` |

`make format` auto-fixes; `make lint` verifies (same as CI, no fixes).

## Git Workflow
- Branch prefixes: `feat/`, `fix/`, `chore/`, `ci/`. Conventional-commit subjects.
- `master` is protected: every change requires a PR + code-owner review (`@cnsfeir-reviewer`).
  Never push to `master` directly.

## Architecture
- `routers/`: HTTP only. `notifications.py` receives alerts, `whatsapp.py` receives Twilio's delivery reports.
- `business/notifications.py`: `NotificationService` claims a delivery, sends it and records the result.
- `ports/`: what the business logic needs. `Channel` reaches a user, `DeliveryStore` records deliveries.
- `adapters/`: the channels and Twilio.
- `dependencies.py`: connects ports to adapters.

## How a delivery works
- A delivery is unique per user, event, content and channel. The rules live in `cumplo-common` (`models/delivery.py`).
- Open opportunities arrive again every minute, so a blocked alert is retried when its time comes. There is no scheduler.
- A channel reports failures with three errors: `ChannelUnavailableError` (not sent, retry now), `ChannelUncertainError`
  (maybe sent, wait for the claim to expire) and `ChannelRejectedError` (never retry).
- Any answer other than 2xx makes Pub/Sub retry, so an alert that was already sent answers 204.

## Adding an alert
- Declare the event and its content in `cumplo-common`. The content needs an `id`, which makes the alert unique.
- Add a writer to `writers` in each channel. A test fails if one is missing.
- WhatsApp also needs a template approved by Meta in `TWILIO_CONTENT_SID`. Until then that channel skips the event.
- Create the topic and its subscription, which pushes to `/{event}/notify`.

## Build and deploy
- Images are built by `cloudbuild.yaml` on every push to `master` and deployed to Cloud Run.
- No registry key exists anywhere: builds mount a short-lived token as a BuildKit secret.
- Locally, `make build` uses your own `gcloud` login. For the dev container, export
  `CUMPLO_PYPI_TOKEN=$(gcloud auth print-access-token)` before opening it.

## Gotchas
- **FastAPI relaxations active:** `FAST002` (Annotated dependency) and `B008` (Depends in defaults)
  are suppressed globally — this is intentional for a FastAPI service.
- **cumplo-common blast radius:** This service depends on the shared `cumplo-common` library. Any
  change there affects all services — bump consumers with `make update-common` after a common
  version release.
- **Twilio settings** come from environment variables. All of them are required: the service doesn't start without them.
- `TWILIO_STATUS_URL` must be exactly the public URL that Twilio calls, because the signature covers it.

## Before Committing
- [ ] Run `make format`, then `make lint` and ensure it passes.
- [ ] No secrets or credential files committed.
