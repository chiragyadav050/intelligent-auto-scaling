## Cursor Cloud specific instructions

This is a Python Flask application (Intelligent Auto-Scaling System). The core app has no external service dependencies (no database, cache, or queue).

### Running the app

```bash
source .venv/bin/activate
APP_ENV=development LOG_LEVEL=DEBUG python wsgi.py
```

The app listens on port 8000 by default. Key endpoints: `GET /`, `GET /health`, `POST /load`.

### Linting

No linter is configured in the repo. Use `ruff check app/ wsgi.py` (installed in the venv) for basic Python linting.

### Testing

No automated test suite exists in this repo. Validate manually with:
- `curl http://localhost:8000/health` — should return `{"status": "healthy"}`
- `curl -X POST http://localhost:8000/load -H "Content-Type: application/json" -d '{"duration_seconds":2,"workers":1}'` — should return load simulation results

### Notes

- The `requirements.txt` only contains `flask` and `gunicorn`. All other dependencies are transitive.
- Terraform and AWS infrastructure (under `terraform/`) are optional and require an AWS account — not needed for local development.
- Python 3.8+ is required (the codebase uses `str | None` union syntax which requires 3.10+; the Docker image uses 3.11).
- `python3.12-venv` system package is needed to create the virtualenv on Ubuntu 24.04.
