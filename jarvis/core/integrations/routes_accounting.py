"""External agent-facing accounting (supplier invoice) API.

    GET  /api/integrations/accounting/invoices/exists?invoice_number=<str>
    POST /api/integrations/accounting/invoices

Lets an external agent check whether a supplier-invoice number already exists in
JARVIS accounting (the ``invoices`` table) and insert a new one. Authenticated by
a dedicated service API key (``X-API-Key`` header -> ``ACCOUNTING_AGENT_API_KEY``);
this is the first key-based machine contract (the business-control endpoints use
alpha's JWT bridge instead). Insert goes straight to ``InvoiceRepository.save`` —
no interactive side effects (notifications / auto-tag) — and rejects a duplicate
invoice number with HTTP 409.

The pure request-shaping helpers (``_validate_insert``, ``_invoice_summary``) are
kept free of Flask/DB so they unit-test in isolation, mirroring routes_facturare.
"""
import hmac
import logging
import math
import os
from datetime import datetime
from types import SimpleNamespace

from flask import jsonify, request

from core.integrations import integrations_bp
from core.integrations.routes import _audit
from core.utils.api_helpers import error_response, RateLimiter
from accounting.invoices.repositories import InvoiceRepository

logger = logging.getLogger('jarvis.integrations.accounting')

# Optional invoice-header fields passed straight through to InvoiceRepository.save
# when present. (Required fields + currency/distributions/allocation_mode and the
# no-default save() args invoice_template/drive_link are set explicitly in
# _validate_insert.)
_OPTIONAL_PASSTHROUGH = (
    'comment', 'payment_status', 'subtract_vat', 'vat_rate',
    'net_value', 'value_ron', 'value_eur', 'exchange_rate',
)

# Allocation fields this API accepts; any other entry key (e.g. the undocumented
# reinvoice_destinations) is dropped before reaching save() so a malformed nested
# shape can't turn a bad request into a 500.
_DIST_KEYS = ('company', 'brand', 'department', 'subdepartment', 'allocation')


def _iso(value):
    """ISO-string a date-ish value; pass through strings/None unchanged."""
    return value.isoformat() if hasattr(value, 'isoformat') else value


def _invoice_summary(row):
    """Shape an invoice row into the public {id, supplier, invoice_number,
    invoice_date, invoice_value, currency}. Returns None for a falsy row."""
    if not row:
        return None
    value = row.get('invoice_value')
    return {
        'id': row.get('id'),
        'supplier': row.get('supplier'),
        'invoice_number': row.get('invoice_number'),
        'invoice_date': _iso(row.get('invoice_date')),
        'invoice_value': float(value) if value is not None else None,
        'currency': row.get('currency'),
    }


def _validate_distributions(distributions):
    """Return an error string if distributions is malformed, else None.
    Each entry needs truthy company + department and allocation in (0, 1]."""
    if not isinstance(distributions, list):
        return 'distributions must be a list'
    for i, dist in enumerate(distributions):
        if not isinstance(dist, dict):
            return f'distributions[{i}] must be an object'
        if not dist.get('company') or not dist.get('department'):
            return f'distributions[{i}] requires company and department'
        alloc = dist.get('allocation')
        if not isinstance(alloc, (int, float)) or isinstance(alloc, bool) or not (0 < alloc <= 1):
            return f'distributions[{i}].allocation must be a number in (0, 1]'
    return None


def _validate_insert(data):
    """Validate + normalize an agent insert payload into ``InvoiceRepository.save``
    kwargs. Returns ``(clean, None)`` on success or ``(None, message)`` on failure."""
    if not isinstance(data, dict):
        return None, 'request body must be a JSON object'

    for key in ('supplier', 'invoice_number', 'invoice_date', 'invoice_value'):
        if key not in data or data[key] in (None, ''):
            return None, f'{key} is required'

    invoice_date = str(data['invoice_date'])
    try:
        datetime.strptime(invoice_date, '%Y-%m-%d')
    except ValueError:
        return None, 'invoice_date must be in YYYY-MM-DD format'

    try:
        invoice_value = float(data['invoice_value'])
    except (TypeError, ValueError):
        return None, 'invoice_value must be a number'
    if not math.isfinite(invoice_value) or invoice_value <= 0:
        return None, 'invoice_value must be a finite number greater than 0'

    distributions = data.get('distributions') or []
    dist_err = _validate_distributions(distributions)
    if dist_err:
        return None, dist_err
    # Forward only the documented allocation keys (drops undocumented/malformed extras).
    distributions = [{k: d[k] for k in _DIST_KEYS if k in d} for d in distributions]

    clean = {
        'supplier': str(data['supplier']),
        'invoice_number': str(data['invoice_number']),
        'invoice_date': invoice_date,
        'invoice_value': invoice_value,
        'currency': data.get('currency') or 'RON',
        # Required (no-default) positional args of InvoiceRepository.save:
        'invoice_template': data.get('invoice_template') or '',
        'drive_link': data.get('drive_link') or '',
        'distributions': distributions,
        'allocation_mode': 'whole',
    }
    for key in _OPTIONAL_PASSTHROUGH:
        if key in data:
            clean[key] = data[key]
    return clean, None


# ── Auth / infra ─────────────────────────────────────────────────────────────

_ENV_KEY = 'ACCOUNTING_AGENT_API_KEY'
_invoice_repo = InvoiceRepository()
_rate_limiter = RateLimiter()
_RATE_MAX_REQUESTS = 120
_RATE_WINDOW_SECONDS = 60
# Synthetic principal for audit — these routes authenticate by key, not a user.
_PRINCIPAL = SimpleNamespace(id=None, email='accounting-agent@service')


def _agent_key_error():
    """Return an error tuple if the X-API-Key gate fails, else None.
    Env var unset -> 403 (feature disabled); missing/wrong key -> 401.

    NB: 403, not 503. DigitalOcean App Platform replaces any origin-503 response
    with its own 'failed to forward' outage page (surfaced as 504), so a disabled
    feature signalled with 503 is indistinguishable from an app outage at the edge.
    """
    configured = os.environ.get(_ENV_KEY)
    if not configured:
        return error_response('Accounting agent API is not configured', 403)
    provided = request.headers.get('X-API-Key', '')
    # Compare as bytes: hmac.compare_digest rejects str with non-ASCII code points
    # (a latin-1-decoded header byte >= 0x80 would otherwise raise TypeError -> 500).
    if not hmac.compare_digest(provided.encode('utf-8'), configured.encode('utf-8')):
        return error_response('Unauthorized', 401)
    return None


def _rate_error():
    """Return a 429 tuple if over budget (per client address), else None."""
    allowed, retry_after = _rate_limiter.is_allowed(
        f'acct:{request.remote_addr}',
        max_requests=_RATE_MAX_REQUESTS, window_seconds=_RATE_WINDOW_SECONDS)
    if not allowed:
        resp, code = error_response('Too many requests', 429)
        resp.headers['Retry-After'] = str(retry_after)
        return resp, code
    return None


def _is_unique_violation(exc):
    """True if the DB error is a unique/duplicate-key violation (409 backstop).
    InvoiceRepository.save translates the raw constraint error into a
    ValueError('Invoice <n> already exists in database'), so match that phrasing too."""
    msg = str(exc).lower()
    return 'unique' in msg or 'duplicate' in msg or 'already exists' in msg


# ── Routes ───────────────────────────────────────────────────────────────────

@integrations_bp.route('/api/integrations/accounting/invoices/exists', methods=['GET'])
def accounting_invoice_exists():
    """Does this supplier-invoice number already exist in accounting?"""
    err = _agent_key_error()
    if err:
        return err
    throttled = _rate_error()
    if throttled:
        return throttled

    invoice_number = (request.args.get('invoice_number') or '').strip()
    if not invoice_number:
        return error_response('invoice_number is required', 400)

    res = _invoice_repo.check_number_exists(invoice_number)
    _audit('accounting.invoice_exists', _PRINCIPAL, invoice_number, True)
    return jsonify({
        'success': True,
        'exists': bool(res.get('exists')),
        'invoice': _invoice_summary(res.get('invoice')),
    })


@integrations_bp.route('/api/integrations/accounting/invoices', methods=['POST'])
def accounting_invoice_insert():
    """Insert a supplier invoice (cost allocations optional). Rejects duplicates (409)."""
    err = _agent_key_error()
    if err:
        return err
    throttled = _rate_error()
    if throttled:
        return throttled

    clean, verr = _validate_insert(request.get_json(silent=True) or {})
    if verr:
        return error_response(verr, 400)

    existing = _invoice_repo.check_number_exists(clean['invoice_number'])
    if existing.get('exists'):
        return jsonify({
            'success': False,
            'error': 'invoice_number already exists',
            'existing': _invoice_summary(existing.get('invoice')),
        }), 409

    try:
        invoice_id = _invoice_repo.save(**clean)
    except Exception as exc:  # noqa: BLE001 — map the duplicate race to 409, log the rest
        if _is_unique_violation(exc):
            return jsonify({'success': False, 'error': 'invoice_number already exists'}), 409
        logger.exception('accounting agent-API insert failed')
        return error_response('Failed to insert invoice', 500)

    invoice = {
        'id': invoice_id,
        'supplier': clean['supplier'],
        'invoice_number': clean['invoice_number'],
        'invoice_date': clean['invoice_date'],
        'invoice_value': clean['invoice_value'],
        'currency': clean['currency'],
    }
    _audit('accounting.invoice_insert', _PRINCIPAL, clean['invoice_number'], True)
    return jsonify({'success': True, 'invoice_id': invoice_id, 'invoice': invoice}), 201
