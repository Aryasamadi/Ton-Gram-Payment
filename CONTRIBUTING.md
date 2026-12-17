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

2. Run the test suite (runs on simulated TON/TRON chains, no network required):
   ```bash
   PYTHONPATH=src python -m unittest discover -s tests -t . -v
   ```

3. Run static analysis checks before opening a pull request:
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
