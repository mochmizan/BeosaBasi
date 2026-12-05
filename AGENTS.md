# BeosaBasi

Monorepo: `apps/api` (FastAPI/SQLite), `apps/web` (React/Vite/TS), `apps/worker` (Python), `contracts/openapi.yaml`, `eval/`.

Commands:
- `python3 scripts/gen_client.py`
- `python3 scripts/lint.py`
- `cd apps/api && .venv/bin/python -m pytest -q`
- `npm test --prefix apps/web -- --run`
- `npm run build --prefix apps/web`
