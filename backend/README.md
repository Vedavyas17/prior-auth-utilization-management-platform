# Backend

FastAPI + SQLAlchemy 2 + PostgreSQL 16 + Alembic. Run every command through the root `Makefile` (`make help`), or from this folder with `.venv/bin/...`.

```
backend/
├── app/
│   ├── main.py            application factory, error handlers, middleware
│   ├── config.py          Settings: everything an operator may tune (PA_* environment variables)
│   ├── constants.py       every FIXED value: formats, lockout policy, code maps, fixed wording
│   ├── errors.py          the single error vocabulary (stable codes, one JSON envelope)
│   ├── api/               thin routers, one per portal; they only validate, authorise and call a service
│   ├── services/          business operations (case creation, review, release, registry, queries, delivery, ...)
│   ├── domain/            pure rules: eligibility, submission, duplicates, letters (no database, easy to test)
│   ├── schemas/           request and response models, one set per audience (provider, reviewer, admin, member)
│   ├── models/            SQLAlchemy tables and enums
│   ├── security/          roles and permissions, tokens, password hashing
│   └── seed.py            synthetic reference data and demo accounts
├── migrations/versions/   forward-only Alembic migrations (0001 ... 0011)
└── scripts/               seed, fax dispatcher, token minting
```

## Conventions

* **Layers:** `api -> services -> domain / models`. Routers never contain business rules; domain modules never touch the database.
* **One place per kind of value:** fixed values in `constants.py`, tunable values in `config.py`, business enums in `models/enums.py`, error codes in `errors.py`.
* **Authorisation:** every route declares exactly one permission via `require(...)`; a test fails if a route does not. Row-level scoping lives in one function, `services/visibility.py`.
* **The database is the last line of defence:** CHECK constraints, foreign keys and triggers (immutable decided cases, append-only audit, approved-physician-only cases) back up the service rules.
* **Migrations are forward-only** and are never run at app start (see the root README, "Running on AWS").
* **Style:** Python 3.12 or newer, type hints throughout, `ruff` (lint + format, 120 columns). `make format` fixes, `make lint` checks.
