# AGENTS.md

MCP server exposing Oracle 10g XE (via JDBC/JayDeBeApi) as tools for AI agents. Package lives under `src/jdbc_oracle_mcp/`; user-facing docs are `README.md` (Russian). Code comments, docstrings, and user-facing messages are in Russian — match that style.

## Commands

- Install (repo `.venv` is already set up on Python 3.14): `pip install -e ".[test]"`
- Test: `.venv/bin/pytest -q`
- Single test: `.venv/bin/pytest src/tests/test_dml.py -k <pattern>`
- Run server: `jdbc-oracle-mcp` (entry point `jdbc_oracle_mcp.core.server:main`) or `.venv/bin/python -m jdbc_oracle_mcp`
- No linter/formatter/typechecker is configured; the test suite is the only check (87 tests, all pass without DB/JVM).

Tests need no real DB: `conftest.py` autouse fixtures wipe config env vars, patch `jaydebeapi.connect`, and reset transaction state.

## Architecture

- `core/config.py` — all env-var config, read **at import time**. `register_write_tool(mcp)` registers DML/transaction tools only when `MCP_MODE=readwrite`.
- `core/server.py` — side-effect imports of `tools.reader`, `tools.dml`, `tools.plsql`, `db.transaction` trigger `@mcp.tool()` registration; add any new tool module there. `main()` validates config, inits PL/SQL objects, runs stdio transport.
- `core/security.py` — identifier validation, audit logger (file handler opened at import), `query_timeout` decorator, `dry_run_result`.
- `core/app.py` — shared `mcp` instance. `core/utils.py` — formatting and table/column introspection.
- `db/connection.py` — single `get_connection(autocommit=True)` entrypoint (`oracle.jdbc.OracleDriver`).
- `db/schema_pool.py` — `WRITE_SCHEMAS` allowlist and `validate_write_schema()`.
- `db/transaction.py` — module-level active-transaction state with idle timeout; DML reuses its connection when active. Transactions are bound to a single schema.
- `tools/` — `reader.py` (read-only tools), `dml.py` (insert/update/delete), `plsql.py` (packages/procedures/functions/`execute_sql_script`).

Tests that change config env vars must `importlib.reload` both `core.config` and `db.schema_pool` afterward (see `src/tests/test_config.py`), because values are bound at import time.

## Gotchas

- Edit sources only under `src/jdbc_oracle_mcp/` and `src/tests/`. `build/lib/` is a stale build copy — never edit it.
- Target DB is Oracle 10g: no `LISTAGG`, `PIVOT`, `OFFSET/FETCH`; use `ROWNUM`, `XMLAGG`/`SYS_CONNECT_BY_PATH`, and old `(+)` outer joins. Bind params as `:name` with a positional list.
- `pyproject.toml` says `requires-python = ">=3.8"` while README says 3.14+; actual dev venv is 3.14.
- `ORACLE_JDBC_JAR` / `driver/ojdbc8-12.2.0.1.jar` paths are user-supplied at runtime; never hardcode a driver path.
