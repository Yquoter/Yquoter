# Contributing to Yquoter

We welcome contributions of all forms: bug reports, documentation
improvements, feature requests, and code contributions.

## Development Setup

```bash
git clone https://github.com/YottaAlpha/Yquoter && cd Yquoter
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

This installs Yquoter in editable mode with test dependencies.

## Code Style

Yquoter follows **PEP 8** with a 120-character line limit:

```bash
pip install flake8
flake8 src/yquoter --max-line-length=120 --statistics
```

Continuous Integration enforces:

- **E9/F63/F7/F82** (critical errors) — **must pass** (exit code 1)
- **All other flake8 rules** — advisory (exit code 0)

## Type Annotations

All public functions **must** have complete type annotations (parameters
and return type).  Internal helpers should also be annotated where
practical.  This ensures compatibility with future MCP tool generation.

## Testing

Yquoter uses **pytest**.  All tests run without network access.

```bash
pip install pytest pytest-cov
pytest tests/ --cov=src/yquoter --cov-report=term-missing
```

Test requirements:

- Every new feature must include tests.
- Tests must not depend on live APIs (use ``MockDataSource``).
- Run the full suite before submitting a PR; all 93+ tests must pass.

## Data Source Plugins

See [Plugin Development Guide](docs/plugin_guide.md) for detailed
instructions on creating and publishing third-party data sources.

## Pull Request Checklist

1. Branch from ``main``.
2. Implement your change and add tests.
3. Run flake8 and fix any E9/F63/F7/F82 errors.
4. Run pytest and ensure all tests pass.
5. Update documentation (docstrings, README, or examples) as needed.
6. Open a PR with a clear title and description.

## Project Structure

```
src/yquoter/                 # Layered package source
├── __init__.py              # Public facade (zero import-time disk side effects)
├── mcp_server.py            # Backward-compatible `python -m yquoter.mcp_server` entry
├── core/                    # L0: config, exceptions, logger, runtime, cache, utils, configs/
├── sources/                 # L1: DataSource ABC, registry, dispatcher, spider/, tushare
├── analytics/               # L2: technical indicators
├── llm/                     # L2: multi-provider LLM gateway & prompt templates
├── reporting/               # L3: Markdown/HTML report engine & pluggable chart renderers
└── interfaces/              # L4: Stock SDK, compat wrappers, MCP server

tests/                       # Offline pytest suite mirroring src/
├── conftest.py              # MockDataSource + isolated tmp_path fixtures
├── core/
├── sources/
├── analytics/
├── llm/
├── reporting/
└── interfaces/

docs/                        # Documentation
└── plugin_guide.md          # Plugin development tutorial
```

## License

By contributing, you agree that your contributions will be licensed
under the Apache License 2.0.
