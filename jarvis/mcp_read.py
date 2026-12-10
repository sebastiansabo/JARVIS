"""Read-only MCP (Model Context Protocol) endpoint for external AI assistants.

Exposes POST /api/mcp/<token> as a streamable-HTTP MCP server named
"jarvis-main-read". The token in the URL path must match the
JARVIS_READONLY_API_TOKEN environment variable (timing-safe compare,
minimum 32 characters). Every query runs inside an explicit
READ ONLY transaction with a 15s statement timeout and is always
rolled back, so the endpoint cannot modify data.

Tools exposed:
  - read_query: run a single read-only SQL statement.
  - describe_data: return a guide for discovering the schema.
"""

import hmac
import json
import logging
import os

from flask import Blueprint, Response, request

from database import get_db_connection

logger = logging.getLogger(__name__)

mcp_read_bp = Blueprint('mcp_read', __name__)

PROTOCOL_VERSIONS = ('2025-06-18', '2025-03-26', '2024-11-05')
DEFAULT_PROTOCOL = '2025-06-18'
SERVER_INFO = {'name': 'jarvis-main-read', 'version': '1.0.0'}

DEFAULT_MAX_ROWS = 500
HARD_MAX_ROWS = 2000
STATEMENT_TIMEOUT = '15s'
ALLOWED_PREFIXES = ('select', 'with', 'explain', 'show', 'values', 'table')

DATA_GUIDE = """JARVIS main database (jarvis.autoworld.ro) — read-only access.

This is the production database of the JARVIS dealership-management app
(Autoworld, Romania). PostgreSQL. Three schemas: public (default), hr, ai_agent.

Main domains (table names from the app's schema; always verify against the
live database before relying on them):
- Accounting / e-Factura: invoices, invoice_templates, vat_rates,
  efactura_invoices, efactura_invoice_refs, efactura_invoice_artifacts,
  efactura_supplier_mappings, efactura_sync_runs, efactura_sync_errors,
  efactura_company_connections, vendor_mappings, reinvoice_destinations.
- Banking: bank_statements, bank_statement_transactions, allocations,
  auto_tag_rules.
- Organization: companies, brands, company_brands, departments,
  subdepartments, department_structure.
- People & access: users, roles, permissions, role_permissions, user_events.
- Approvals: approval_flows, approval_steps, approval_requests,
  approval_decisions, approval_delegations, approval_audit_log.
- Tagging: tags, tag_groups, entity_tags.
- Notifications: notifications, notification_log, notification_settings.
- HR (schema hr): hr.events, hr.event_bonuses, hr.bonus_types.
- AI agent (schema ai_agent): ai_agent.conversations, ai_agent.messages,
  ai_agent.rag_documents, ai_agent.model_configs.

Discovery recipes (run these first when unsure):
1. List tables with sizes:
   SELECT schemaname, relname, n_live_tup FROM pg_stat_user_tables
   ORDER BY n_live_tup DESC;
2. Columns of a table:
   SELECT column_name, data_type FROM information_schema.columns
   WHERE table_schema = 'public' AND table_name = 'invoices'
   ORDER BY ordinal_position;
3. Sample rows: SELECT * FROM invoices ORDER BY id DESC LIMIT 5;

Query rules:
- One statement per call; SELECT / WITH / EXPLAIN / SHOW / VALUES / TABLE only.
- Rows are capped (default 500, max 2000) — aggregate in SQL instead of
  fetching everything.
- Amounts are typically RON unless a currency column says otherwise.
- Prefer inlining literal values in the SQL. If you pass "params", use
  psycopg2-style %s placeholders and escape any literal % in the SQL as %%.
"""

TOOLS = [
    {
        'name': 'read_query',
        'description': (
            'Run a single read-only SQL statement against the JARVIS main '
            'PostgreSQL database and return the rows. Allowed statements: '
            'SELECT, WITH, EXPLAIN, SHOW, VALUES, TABLE. The query runs in a '
            'READ ONLY transaction with a 15s timeout. Prefer inlining '
            'literal values; if you use "params", placeholders are '
            'psycopg2-style %s (escape literal % as %%). Call describe_data '
            'first if you do not know the schema.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'sql': {
                    'type': 'string',
                    'description': 'The read-only SQL statement to execute.',
                },
                'params': {
                    'type': 'array',
                    'items': {'type': ['string', 'number', 'boolean', 'null']},
                    'description': (
                        'Optional positional values for %s placeholders.'
                    ),
                },
                'maxRows': {
                    'type': 'integer',
                    'description': 'Row cap (default 500, max 2000).',
                },
            },
            'required': ['sql'],
        },
    },
    {
        'name': 'describe_data',
        'description': (
            'Return a guide to the JARVIS main database: schemas, main '
            'tables by business domain, discovery queries and query rules. '
            'Call this before writing SQL if you do not know the schema.'
        ),
        'inputSchema': {'type': 'object', 'properties': {}},
    },
]


def _authorized(token):
    """Check the URL-path token against JARVIS_READONLY_API_TOKEN.

    Args:
        token: The token taken from the request path.

    Returns:
        True when the configured token is at least 32 characters long and
        matches the supplied token (timing-safe), otherwise False.
    """
    expected = os.environ.get('JARVIS_READONLY_API_TOKEN', '')
    if len(expected) < 32 or not token:
        return False
    return hmac.compare_digest(expected.encode('utf-8'), token.encode('utf-8'))


def _validate_sql(sql):
    """Validate that a statement is a single read-only query.

    Args:
        sql: Raw SQL text from the caller.

    Returns:
        The cleaned SQL string.

    Raises:
        ValueError: If the statement is empty, contains multiple statements,
            or does not start with an allowed read-only keyword.
    """
    cleaned = (sql or '').strip()
    if cleaned.endswith(';'):
        cleaned = cleaned[:-1].rstrip()
    if not cleaned:
        raise ValueError('Empty SQL statement.')
    if ';' in cleaned:
        raise ValueError(
            'Only a single statement per call is allowed (no ";").'
        )
    first_word = cleaned.lstrip('( \n\t').split(None, 1)[0].lower()
    if first_word not in ALLOWED_PREFIXES:
        raise ValueError(
            'Only read statements are allowed: '
            'SELECT, WITH, EXPLAIN, SHOW, VALUES, TABLE.'
        )
    return cleaned


def _run_read_query(sql, params, max_rows):
    """Execute a validated query in a READ ONLY transaction.

    Args:
        sql: Raw SQL text (validated here).
        params: Optional list of positional parameters for %s placeholders.
        max_rows: Requested row cap; clamped to [1, HARD_MAX_ROWS].

    Returns:
        Dict with columns, rows, rowCount and truncated flag.

    Raises:
        ValueError: If the SQL fails validation.
        Exception: Database errors propagate to the tool-call handler.
    """
    cleaned = _validate_sql(sql)
    try:
        max_rows = int(max_rows)
    except (TypeError, ValueError):
        max_rows = DEFAULT_MAX_ROWS
    max_rows = max(1, min(max_rows, HARD_MAX_ROWS))

    with get_db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute('BEGIN TRANSACTION READ ONLY')
            cur.execute(
                "SET LOCAL statement_timeout = %s", (STATEMENT_TIMEOUT,)
            )
            if params:
                cur.execute(cleaned, params)
            else:
                cur.execute(cleaned)
            columns = (
                [desc[0] for desc in cur.description]
                if cur.description else []
            )
            rows = cur.fetchmany(max_rows + 1) if cur.description else []
            row_count = cur.rowcount
        finally:
            try:
                cur.execute('ROLLBACK')
            except Exception:  # noqa: BLE001 - connection may already be dead
                pass
            cur.close()

    truncated = len(rows) > max_rows
    rows = rows[:max_rows]
    return {
        'columns': columns,
        'rows': [list(row) for row in rows],
        'rowCount': row_count if row_count is not None and row_count >= 0
        else len(rows),
        'truncated': truncated,
    }


def _tool_result(payload, is_error=False):
    """Wrap a payload as an MCP tools/call result.

    Args:
        payload: Dict or string to serialize into the text content block.
        is_error: Whether the result marks a tool-level failure.

    Returns:
        MCP CallToolResult dict.
    """
    text = (
        payload if isinstance(payload, str)
        else json.dumps(payload, default=str, ensure_ascii=False)
    )
    return {
        'content': [{'type': 'text', 'text': text}],
        'isError': bool(is_error),
    }


def _handle_tools_call(params):
    """Dispatch an MCP tools/call request.

    Args:
        params: The JSON-RPC params object ({name, arguments}).

    Returns:
        MCP CallToolResult dict (tool errors are reported with isError).
    """
    name = (params or {}).get('name')
    arguments = (params or {}).get('arguments') or {}
    if name == 'describe_data':
        return _tool_result(DATA_GUIDE)
    if name == 'read_query':
        try:
            result = _run_read_query(
                arguments.get('sql'),
                arguments.get('params') or [],
                arguments.get('maxRows', DEFAULT_MAX_ROWS),
            )
            return _tool_result(result)
        except ValueError as exc:
            return _tool_result(str(exc), is_error=True)
        except Exception as exc:  # noqa: BLE001 - surface DB errors to caller
            logger.warning('mcp_read query failed: %s', exc)
            return _tool_result('Query failed: %s' % exc, is_error=True)
    return _tool_result('Unknown tool: %s' % name, is_error=True)


def _handle_message(message):
    """Handle one JSON-RPC message.

    Args:
        message: Parsed JSON-RPC request or notification.

    Returns:
        JSON-RPC response dict, or None for notifications.

    Raises:
        Nothing; protocol errors are returned as JSON-RPC error objects.
    """
    if not isinstance(message, dict):
        return {
            'jsonrpc': '2.0', 'id': None,
            'error': {'code': -32600, 'message': 'Invalid request.'},
        }
    method = message.get('method')
    msg_id = message.get('id')

    if msg_id is None or (method or '').startswith('notifications/'):
        return None

    if method == 'initialize':
        requested = (message.get('params') or {}).get('protocolVersion')
        version = requested if requested in PROTOCOL_VERSIONS else DEFAULT_PROTOCOL
        return {
            'jsonrpc': '2.0', 'id': msg_id,
            'result': {
                'protocolVersion': version,
                'capabilities': {'tools': {}},
                'serverInfo': SERVER_INFO,
                'instructions': (
                    'Read-only access to the JARVIS main database. '
                    'Call describe_data first, then read_query.'
                ),
            },
        }
    if method == 'ping':
        return {'jsonrpc': '2.0', 'id': msg_id, 'result': {}}
    if method == 'tools/list':
        return {'jsonrpc': '2.0', 'id': msg_id, 'result': {'tools': TOOLS}}
    if method == 'tools/call':
        return {
            'jsonrpc': '2.0', 'id': msg_id,
            'result': _handle_tools_call(message.get('params')),
        }
    return {
        'jsonrpc': '2.0', 'id': msg_id,
        'error': {'code': -32601, 'message': 'Method not found: %s' % method},
    }


def _json_response(payload, status):
    """Serialize a JSON-RPC payload to a Flask response.

    Args:
        payload: Dict or list to serialize.
        status: HTTP status code.

    Returns:
        Flask Response with application/json content type.
    """
    return Response(
        json.dumps(payload, default=str, ensure_ascii=False),
        status=status,
        mimetype='application/json',
    )


@mcp_read_bp.route(
    '/api/mcp/<token>', methods=['POST', 'GET', 'DELETE', 'OPTIONS']
)
def mcp_endpoint(token):
    """MCP streamable-HTTP endpoint (JSON responses only).

    Args:
        token: Access token from the URL path.

    Returns:
        JSON-RPC response(s), 202 for notifications, 401 for a bad token,
        405 for non-POST methods.
    """
    if request.method == 'OPTIONS':
        return Response(status=204)
    if request.method != 'POST':
        return _json_response({
            'jsonrpc': '2.0', 'id': None,
            'error': {'code': -32000, 'message': 'Method not allowed.'},
        }, 405)
    if not _authorized(token):
        logger.warning('mcp_read: rejected request with invalid token')
        return _json_response({
            'jsonrpc': '2.0', 'id': None,
            'error': {'code': -32001, 'message': 'Unauthorized.'},
        }, 401)

    payload = request.get_json(silent=True, force=True)
    if payload is None:
        return _json_response({
            'jsonrpc': '2.0', 'id': None,
            'error': {'code': -32700, 'message': 'Parse error.'},
        }, 400)

    if isinstance(payload, list):
        responses = [
            resp for resp in (_handle_message(m) for m in payload)
            if resp is not None
        ]
        if not responses:
            return Response(status=202)
        return _json_response(responses, 200)

    response = _handle_message(payload)
    if response is None:
        return Response(status=202)
    return _json_response(response, 200)
