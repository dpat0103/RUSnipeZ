# Run it locally

```
src/rusnipez/   core (detection), soc (Rutgers client), services, bot, api, db
web/            React website
deploy/         server, backup and release scripts
legacy/v1/      the original bot, for reference
```

Requires Docker, Python 3.12 and Node 24, or 22.12 and later 22.x.

```bash
docker compose up -d db
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"   # .venv/bin/ on macOS and Linux
.venv/Scripts/rusnipez migrate
.venv/Scripts/rusnipez serve
```

The service starts fetching and polling immediately, with API docs at
<http://127.0.0.1:8000/api/docs>. In a second terminal, start the website at
<http://localhost:5173>:

```bash
npm --prefix web install
npm --prefix web run dev
```

The Discord bot starts only when `RUSNIPEZ_DISCORD_TOKEN` and the server ID are set. Terms and
other settings are in [`.env.example`](../.env.example) and
[`settings.py`](../src/rusnipez/settings.py).

## Tests

```bash
.venv/Scripts/pytest -q                 # needs the database above
.venv/Scripts/ruff check src tests
.venv/Scripts/ruff format --check src tests
npm --prefix web run lint
npm --prefix web run typecheck
npm --prefix web test
```

To run the ruff checks before each commit:
`uvx pre-commit install --allow-missing-config`.

## More

- [Architecture](architecture.md): diagrams of how it all fits together
- [Operations runbook](runbook.md): releasing, restoring and fixing it
- [Metric definitions](live-metrics.md): how each number on the site is calculated
- [v3 plan](v3-plan.md): the original plan and decisions
