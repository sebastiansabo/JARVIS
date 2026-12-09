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
from datetime import datetime

# Optional invoice-header fields passed straight through to InvoiceRepository.save
# when present. (Required fields + currency/distributions/allocation_mode are set
# explicitly in _validate_insert.)
_OPTIONAL_PASSTHROUGH = (
    'drive_link', 'comment', 'payment_status', 'subtract_vat', 'vat_rate',
    'net_value', 'value_ron', 'value_eur', 'exchange_rate', 'invoice_template',
)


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
    if invoice_value <= 0:
        return None, 'invoice_value must be greater than 0'

    distributions = data.get('distributions') or []
    dist_err = _validate_distributions(distributions)
    if dist_err:
        return None, dist_err

    clean = {
        'supplier': str(data['supplier']),
        'invoice_number': str(data['invoice_number']),
        'invoice_date': invoice_date,
        'invoice_value': invoice_value,
        'currency': data.get('currency') or 'RON',
        'distributions': distributions,
        'allocation_mode': data.get('allocation_mode') or 'whole',
    }
    for key in _OPTIONAL_PASSTHROUGH:
        if key in data:
            clean[key] = data[key]
    return clean, None
