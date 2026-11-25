# Prior Authorization Platform

A prior-authorization system for a fictional health plan, **Oxbridge Health**. Providers submit requests, reviewers decide them, and admins manage the registry and release decision letters. All data is synthetic.

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16
- **Frontend:** React 19, Vite, TypeScript

## Run it

```bash
make setup      # backend venv + npm install
make db         # Postgres in Docker
make migrate    # apply the schema
make seed       # demo dataset (facilities, physicians, members, reviewers, admins; no cases)
make run        # API on :8100 (Swagger at /docs)
make ui         # UI on :5173
```

`make help` lists every command. Demo accounts use the password `Welcome#2026`, for example `facility1.frontdesk`, `reviewer1`, `admin1`.

## Layout

```
backend/   app/{api,services,domain,models,schemas,security,seed}, migrations/, scripts/
frontend/  src/{api,components,features,hooks,lib,styles}
```
