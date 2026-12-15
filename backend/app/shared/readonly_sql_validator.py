"""Pure AST/lexer read-only SQL validator and JSON-safe cell serializer."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

_FORBIDDEN_KEYWORDS: frozenset[str] = frozenset({
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "TRUNCATE", "GRANT", "REVOKE",
    "COPY", "VACUUM", "ANALYZE", "ATTACH", "DETACH", "PRAGMA", "SET", "RESET", "BEGIN",
    "COMMIT", "ROLLBACK", "CALL", "EXEC", "EXECUTE", "DO", "LOCK", "LISTEN", "NOTIFY",
    "PREPARE", "DEALLOCATE", "MERGE", "INTO", "RETURNING", "PG_READ_FILE", "PG_READ_BINARY_FILE",
    "PG_LS_DIR", "PG_SLEEP", "PG_STAT_ACTIVITY", "PG_CATALOG", "INFORMATION_SCHEMA",
    "SQLITE_MASTER", "DBLINK", "LO_IMPORT", "LO_EXPORT",
})


class ReadOnlySQLViolation(ValueError):
    """Raised when a SQL query violates read-only or table allowlist constraints."""


def _read_quoted(sql: str, start: int, quote: str, label: str) -> int:
    i, n = start + 1, len(sql)
    while i < n:
        if sql[i] == quote:
            if i + 1 < n and sql[i + 1] == quote:
                i += 2
                continue
            return i + 1
        i += 1
    raise ReadOnlySQLViolation(f"Unterminated {label} in SQL query.")


def _skip_block_comment(sql: str, start: int) -> int:
    depth, i, n = 1, start + 2, len(sql)
    while i < n and depth > 0:
        if sql[i : i + 2] == "/*":
            depth, i = depth + 1, i + 2
        elif sql[i : i + 2] == "*/":
            depth, i = depth - 1, i + 2
        else:
            i += 1
    if depth > 0:
        raise ReadOnlySQLViolation("Unterminated block comment in SQL query.")
    return i


def _strip_comments_and_tokenize(sql: str) -> tuple[str, list[tuple[str, str]]]:
    out, tokens, i, n = [], [], 0, len(sql)
    while i < n:
        ch, nxt = sql[i], sql[i + 1] if i + 1 < n else ""
        if ch == "-" and nxt == "-":
            while i < n and sql[i] != "\n":
                i += 1
            out.append(" ")
        elif ch == "/" and nxt == "*":
            i = _skip_block_comment(sql, i)
            out.append(" ")
        elif ch in ("'", '"'):
            end = _read_quoted(sql, i, ch, "string literal" if ch == "'" else "quoted identifier")
            seg = sql[i:end]
            out.append(seg)
            tokens.append(("STRING", seg) if ch == "'" else ("IDENT", seg[1:-1].replace('""', '"')))
            i = end
        elif ch == "$":
            raise ReadOnlySQLViolation("Dollar-quoted strings or positional parameters ($) are blocked.")
        elif ch == ";":
            if sql[i + 1 :].strip():
                raise ReadOnlySQLViolation("Multiple SQL statements are not allowed.")
            i += 1
        elif ch in "(),.*+-/<>=!|" or ch.isspace():
            out.append(ch)
            if not ch.isspace():
                tokens.append(("PUNCT", ch))
            i += 1
        elif ch.isalnum() or ch == "_":
            start = i
            while i < n and (sql[i].isalnum() or sql[i] == "_"):
                i += 1
            word = sql[start:i]
            out.append(word)
            tokens.append(("NUMBER" if word.isdigit() else "WORD", word))
        else:
            raise ReadOnlySQLViolation(f"Unsupported character in SQL query: {ch!r}")
    return "".join(out).strip(), tokens


def _consume_parens(tokens: list[tuple[str, str]], idx: int) -> int:
    depth, j, n = 1, idx + 1, len(tokens)
    while j < n and depth > 0:
        depth += 1 if tokens[j] == ("PUNCT", "(") else (-1 if tokens[j] == ("PUNCT", ")") else 0)
        j += 1
    return j


def _extract_cte_names(tokens: list[tuple[str, str]]) -> set[str]:
    ctes: set[str] = set()
    if not tokens or tokens[0][1].upper() != "WITH":
        return ctes
    i, n = 1, len(tokens)
    while i < n:
        if tokens[i][0] in ("WORD", "IDENT"):
            j = _consume_parens(tokens, i + 1) if (i + 1 < n and tokens[i + 1] == ("PUNCT", "(")) else i + 1
            if j < n and tokens[j][0] == "WORD" and tokens[j][1].upper() == "AS":
                ctes.add(tokens[i][1].lower())
                if j + 1 < n and tokens[j + 1] == ("PUNCT", "("):
                    i = _consume_parens(tokens, j + 1)
                    if i < n and tokens[i] == ("PUNCT", ","):
                        i += 1
                        continue
                    break
        i += 1
    return ctes


def _validate_table_refs(
    tokens: list[tuple[str, str]], cte_names: set[str], allowed: frozenset[str], forbidden: frozenset[str]
) -> None:
    n = len(tokens)
    for i, (kind, val) in enumerate(tokens):
        if kind != "WORD" or val.upper() not in {"FROM", "JOIN"}:
            continue
        j = i + 1
        if j >= n:
            raise ReadOnlySQLViolation(f"Incomplete {val.upper()} clause.")
        if tokens[j] == ("PUNCT", "("):
            continue
        if tokens[j][0] not in {"WORD", "IDENT"}:
            raise ReadOnlySQLViolation(f"Invalid table reference after {val.upper()}.")
        tbl = tokens[j][1].lower()
        if j + 2 < n and tokens[j + 1] == ("PUNCT", ".") and tokens[j + 2][0] in {"WORD", "IDENT"}:
            if tbl != "public":
                raise ReadOnlySQLViolation(f"Access to schema '{tbl}' is not allowed.")
            tbl = tokens[j + 2][1].lower()
        if tbl in forbidden:
            raise ReadOnlySQLViolation(f"Table '{tbl}' is strictly forbidden.")
        if tbl not in cte_names and tbl not in allowed:
            raise ReadOnlySQLViolation(f"Table '{tbl}' is outside the allowed query scope.")


def validate_readonly_select_sql(
    sql: str, *, allowed_tables: frozenset[str], forbidden_tables: frozenset[str], max_limit: int = 200
) -> str:
    """Validate a single read-only SELECT/WITH query against explicit table allow/deny sets."""
    if not allowed_tables:
        raise ReadOnlySQLViolation("Caller must supply a non-empty allowed_tables set.")
    raw = (sql or "").strip()
    if not raw or len(raw) > 16_000:
        raise ReadOnlySQLViolation("SQL query is empty or exceeds 16,000 character limit.")
    clean_sql, tokens = _strip_comments_and_tokenize(raw)
    if not tokens or tokens[0][0] != "WORD" or tokens[0][1].upper() not in {"SELECT", "WITH"}:
        raise ReadOnlySQLViolation("Only read-only SELECT or WITH queries are permitted.")
    for kind, val in tokens:
        if kind in {"WORD", "IDENT"} and val.upper() in _FORBIDDEN_KEYWORDS:
            raise ReadOnlySQLViolation(f"Forbidden SQL keyword or identifier: {val.upper()}")
    allowed_l = frozenset(t.strip().lower() for t in allowed_tables if t and t.strip())
    forbidden_l = frozenset(t.strip().lower() for t in forbidden_tables if t and t.strip())
    _validate_table_refs(tokens, _extract_cte_names(tokens), allowed_l, forbidden_l)
    safe_limit = max(1, min(int(max_limit), 50_000))
    return f"SELECT * FROM ({clean_sql}) AS _ro_q LIMIT {safe_limit}"


def json_safe_cell(value: Any) -> Any:
    """Convert SQL row cell values (Decimal, date, UUID, nested collections) to JSON-safe types."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (list, tuple)):
        return [json_safe_cell(v) for v in value]
    return {str(k): json_safe_cell(v) for k, v in value.items()} if isinstance(value, dict) else str(value)
