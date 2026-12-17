## Summary

<!-- Describe what this PR changes and why. -->

## Checklist

- [ ] Tests added or updated (`PYTHONPATH=src python -m unittest discover -s tests -t . -v`)
- [ ] Static checks pass (`ruff check src tests`, `mypy`, `bandit -q -r src -ll -c pyproject.toml`)
- [ ] No secrets, tokens, or `.env` files included
- [ ] New database changes use a new migration file (no edits to existing `migrations/*.sql`)
