# Contributing to Ton Gram Payment

Thank you for your interest in contributing to **Ton Gram Payment**!

## Development Setup

1. Clone the repository and create a virtual environment (Python 3.11 or 3.12):
   ```bash
   git clone https://github.com/Aryasamadi/Ton-Gram-Payment.git
   cd Ton-Gram-Payment
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements-dev.txt
   ```

2. Run the unit test suite (runs on simulated TON/TRON chains, no network required):
   ```bash
   PYTHONPATH=src pytest -q
   ```

3. Run the full PostgreSQL 16 integration test suite (recommended before submitting PRs touching migrations, SQL queries, or payment state transitions):
   ```bash
   docker run -d --rm --name tgp-test-pg \
     -e POSTGRES_USER=tgp -e POSTGRES_PASSWORD=tgp -e POSTGRES_DB=tgp \
     -p 127.0.0.1:54329:5432 postgres:16-alpine
   export TEST_DATABASE_URL="postgresql://tgp:tgp@127.0.0.1:54329/tgp"
   PYTHONPATH=src DATABASE_URL="$TEST_DATABASE_URL" python -m tongrampayment migrate
   PYTHONPATH=src DATABASE_URL="$TEST_DATABASE_URL" python -m tongrampayment migrate --check
   PYTHONPATH=src TEST_DATABASE_URL="$TEST_DATABASE_URL" pytest -q
   docker stop tgp-test-pg
   ```

4. Run static analysis checks before opening a pull request:
   ```bash
   ruff check src tests
   mypy
   bandit -q -r src -ll -c pyproject.toml
   ```

## Guidelines

- **One pull request per change**, accompanied by unit or integration tests.
- **No secrets**: Never commit `.env`, API keys, tokens, or real private keys.
- **Translations**: User-facing strings are written in Persian (`fa`) in source files and translated in `src/tongrampayment/i18n/` (`en`, `ru`, `ar`). See [docs/I18N.md](docs/I18N.md).
- **Database migrations**: Never edit an already-committed SQL migration file (`migrations/*.sql`). Always add a new numbered migration instead.
- **Financial safety**: Never weaken on-chain finality checks, state-machine invariants, or transaction uniqueness constraints.
