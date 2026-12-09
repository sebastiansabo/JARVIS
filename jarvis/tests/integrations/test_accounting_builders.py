"""Pure validators/shaper for the accounting invoice agent-API — no DB, no Flask.

_validate_insert: validate + normalize an agent insert payload into save() kwargs.
_invoice_summary: shape an invoice row into the public {id,supplier,number,date,value,currency}.
"""
import os
os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')
import database  # noqa: F401  prime the import graph before core.integrations (avoids the core.* cold-import cycle)

import inspect
from datetime import date
from decimal import Decimal

from core.integrations.routes_accounting import _validate_insert, _invoice_summary
from accounting.invoices.repositories import InvoiceRepository


def _base():
    return {
        'supplier': 'ACME SRL',
        'invoice_number': 'INV-001',
        'invoice_date': '2026-12-09',
        'invoice_value': '1234.50',
    }


def test_validate_insert_happy_minimal():
    clean, err = _validate_insert(_base())
    assert err is None
    assert clean['supplier'] == 'ACME SRL'
    assert clean['invoice_number'] == 'INV-001'
    assert clean['invoice_date'] == '2026-12-09'
    assert clean['invoice_value'] == 1234.50
    assert clean['currency'] == 'RON'
    assert clean['distributions'] == []
    assert clean['allocation_mode'] == 'whole'


def test_validate_insert_missing_required():
    for key in ('supplier', 'invoice_number', 'invoice_date', 'invoice_value'):
        data = _base()
        del data[key]
        clean, err = _validate_insert(data)
        assert clean is None
        assert err and key in err


def test_validate_insert_bad_value():
    for bad in ('abc', 0, -5, 'nan', 'inf'):
        data = _base()
        data['invoice_value'] = bad
        clean, err = _validate_insert(data)
        assert clean is None, f'expected error for invoice_value={bad!r}'
        assert err


def test_validate_insert_bad_date():
    for bad in ('09-12-2026', '2026/12/09'):
        data = _base()
        data['invoice_date'] = bad
        clean, err = _validate_insert(data)
        assert clean is None, f'expected error for invoice_date={bad!r}'
        assert err


def test_validate_insert_distributions_ok():
    data = _base()
    data['distributions'] = [{'company': 'A', 'department': 'D', 'allocation': 0.5}]
    clean, err = _validate_insert(data)
    assert err is None
    assert clean['distributions'] == [{'company': 'A', 'department': 'D', 'allocation': 0.5}]


def test_validate_insert_distributions_bad():
    # missing department
    data = _base()
    data['distributions'] = [{'company': 'A', 'allocation': 0.5}]
    clean, err = _validate_insert(data)
    assert clean is None and err

    # allocation out of (0, 1]
    for bad_alloc in (0, 1.5):
        data = _base()
        data['distributions'] = [{'company': 'A', 'department': 'D', 'allocation': bad_alloc}]
        clean, err = _validate_insert(data)
        assert clean is None, f'expected error for allocation={bad_alloc!r}'
        assert err


def test_clean_satisfies_real_save_signature():
    # Guards against drift: every no-default param of InvoiceRepository.save must
    # be present in clean, else save(**clean) raises TypeError at runtime (500).
    clean, err = _validate_insert(_base())
    assert err is None
    sig = inspect.signature(InvoiceRepository.save)
    required = {
        name for name, p in sig.parameters.items()
        if name != 'self' and p.default is inspect.Parameter.empty
        and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
    }
    missing = required - set(clean)
    assert not missing, f'clean is missing required save() args: {missing}'


def test_validate_insert_allocation_mode_forced_whole():
    data = _base()
    data['allocation_mode'] = 'per_line'
    clean, err = _validate_insert(data)
    assert err is None
    assert clean['allocation_mode'] == 'whole'


def test_validate_insert_strips_unknown_distribution_keys():
    data = _base()
    data['distributions'] = [{
        'company': 'A', 'department': 'D', 'allocation': 0.5,
        'reinvoice_destinations': [{}],  # undocumented + malformed -> must not reach save()
        'responsible_user_id': 9,
    }]
    clean, err = _validate_insert(data)
    assert err is None
    assert clean['distributions'] == [{'company': 'A', 'department': 'D', 'allocation': 0.5}]


def test_invoice_summary_shapes_row():
    row = {
        'id': 7,
        'supplier': 'ACME SRL',
        'invoice_number': 'INV-001',
        'invoice_date': date(2026, 12, 9),
        'invoice_value': Decimal('1234.50'),
        'currency': 'RON',
    }
    out = _invoice_summary(row)
    assert out == {
        'id': 7,
        'supplier': 'ACME SRL',
        'invoice_number': 'INV-001',
        'invoice_date': '2026-12-09',
        'invoice_value': 1234.50,
        'currency': 'RON',
    }
    assert _invoice_summary(None) is None
