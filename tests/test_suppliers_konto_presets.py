"""Unit tests for the supplier EuroFib named-preset feature (Procesare).

Covered without a live DB:
- SupplierMasterRepository preset transaction logic: max-5 cap, first-preset-always-active,
  activation deactivating siblings, set_active flip, delete promoting a sibling.
- routes._to_invoice_config_pairs: export honours the per-invoice preset (konto_config_id) and
  falls back to the active preset when a row has none.
- eurofib_export.build_medline_rows: a given preset's konto lands in the right MEDLINE columns,
  so switching presets switches the exported accounts.
"""
import os
import sys
from unittest.mock import patch, MagicMock

os.environ.setdefault('DATABASE_URL', 'postgresql://test:test@localhost:5432/test')

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'jarvis'))

_B = 'core.base_repository'


def _mock_conn_cursor():
    return MagicMock(), MagicMock()


def _executed_sql(mock_cursor):
    """All SQL strings passed to cursor.execute, lowercased, in call order."""
    return [str(c.args[0]).lower() for c in mock_cursor.execute.call_args_list]


def _insert_call(mock_cursor):
    """The (sql, params) of the first INSERT INTO supplier_konto_config execute call."""
    for c in mock_cursor.execute.call_args_list:
        if 'insert into supplier_konto_config' in str(c.args[0]).lower():
            return c.args
    return None


# ═══════════════════════════════════════════════
# Repository preset transaction logic
# ═══════════════════════════════════════════════
class TestCreatePreset:

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_enforces_max_five(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import (
            SupplierMasterRepository, PresetLimitError, MAX_PRESETS_PER_SUPPLIER_COMPANY)
        conn, cursor = _mock_conn_cursor()
        mock_get_db.return_value = conn
        mock_get_cursor.return_value = cursor
        cursor.fetchone.side_effect = [{'n': MAX_PRESETS_PER_SUPPLIER_COMPANY}]

        repo = SupplierMasterRepository()
        with pytest.raises(PresetLimitError):
            repo.create_preset(1, 2, 'Marfă', is_active=False, konto_debit='628701')
        # No INSERT should have been attempted once the cap is hit.
        assert _insert_call(cursor) is None

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_first_preset_forced_active(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cursor = _mock_conn_cursor()
        mock_get_db.return_value = conn
        mock_get_cursor.return_value = cursor
        cursor.fetchone.side_effect = [{'n': 0}, {'id': 11}]

        repo = SupplierMasterRepository()
        # is_active explicitly False, but as the first preset it must still be created active.
        new_id = repo.create_preset(1, 2, 'Servicii', is_active=False, konto_debit='628701')
        assert new_id == 11
        sql, params = _insert_call(cursor)
        assert params[3] is True  # is_active column value

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_second_preset_inactive_by_default(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cursor = _mock_conn_cursor()
        mock_get_db.return_value = conn
        mock_get_cursor.return_value = cursor
        cursor.fetchone.side_effect = [{'n': 1}, {'id': 12}]

        repo = SupplierMasterRepository()
        repo.create_preset(1, 2, 'Marfă', is_active=False, konto_debit='371000')
        sql, params = _insert_call(cursor)
        assert params[3] is False
        # Not activating → no sibling-deactivation UPDATE.
        assert not any('is_active = false' in s for s in _executed_sql(cursor))

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_active_preset_deactivates_siblings(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cursor = _mock_conn_cursor()
        mock_get_db.return_value = conn
        mock_get_cursor.return_value = cursor
        cursor.fetchone.side_effect = [{'n': 1}, {'id': 13}]

        repo = SupplierMasterRepository()
        repo.create_preset(1, 2, 'Chirie', is_active=True, konto_debit='612000')
        sql, params = _insert_call(cursor)
        assert params[3] is True
        assert any('is_active = false' in s for s in _executed_sql(cursor))


class TestSetActive:

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_flips_active(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cursor = _mock_conn_cursor()
        mock_get_db.return_value = conn
        mock_get_cursor.return_value = cursor
        cursor.fetchone.side_effect = [{'supplier_id': 1, 'company_id': 2}]

        repo = SupplierMasterRepository()
        assert repo.set_active(13) == 1
        sqls = _executed_sql(cursor)
        assert any('is_active = false' in s for s in sqls)
        assert any('is_active = true' in s and 'where id = %s' in s for s in sqls)

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_missing_preset_returns_zero(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cursor = _mock_conn_cursor()
        mock_get_db.return_value = conn
        mock_get_cursor.return_value = cursor
        cursor.fetchone.side_effect = [None]

        repo = SupplierMasterRepository()
        assert repo.set_active(999) == 0
        # Only the lookup ran — no UPDATEs.
        assert not any('update' in s for s in _executed_sql(cursor))


class TestDeletePreset:

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_delete_active_promotes_sibling(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cursor = _mock_conn_cursor()
        mock_get_db.return_value = conn
        mock_get_cursor.return_value = cursor
        cursor.fetchone.side_effect = [{'supplier_id': 1, 'company_id': 2, 'is_active': True}]

        repo = SupplierMasterRepository()
        assert repo.delete_preset(13) == 1
        sqls = _executed_sql(cursor)
        assert any(s.startswith('delete from supplier_konto_config') for s in sqls)
        assert any('is_active = true' in s for s in sqls)  # promotion

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_delete_inactive_no_promotion(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cursor = _mock_conn_cursor()
        mock_get_db.return_value = conn
        mock_get_cursor.return_value = cursor
        cursor.fetchone.side_effect = [{'supplier_id': 1, 'company_id': 2, 'is_active': False}]

        repo = SupplierMasterRepository()
        assert repo.delete_preset(14) == 1
        sqls = _executed_sql(cursor)
        assert any(s.startswith('delete from supplier_konto_config') for s in sqls)
        assert not any('is_active = true' in s for s in sqls)


# ═══════════════════════════════════════════════
# Export wiring: per-invoice override → chosen preset
# ═══════════════════════════════════════════════
class _FakeRepo:
    """Stand-in for SupplierMasterRepository capturing which resolver each invoice used."""
    def __init__(self):
        self.by_id_calls = []
        self.effective_calls = []

    def get_konto_by_id(self, preset_id):
        self.by_id_calls.append(preset_id)
        return {'konto': {'konto_debit': f'BYID-{preset_id}'}, 'konto_config_id': preset_id, 'name': 'X'}

    def get_effective_konto(self, supplier_id, company_id):
        self.effective_calls.append((supplier_id, company_id))
        return {'konto': {'konto_debit': 'ACTIVE'}, 'has_company_config': True,
                'konto_config_id': 99, 'name': 'Implicit'}

    def list_line_overrides(self, invoice_id):
        return getattr(self, 'line_over', {})

    def list_invoice_allocations_with_konto(self, invoice_id):
        return getattr(self, 'allocs', [])


class TestExportPairWiring:

    def _row(self, **over):
        row = {'id': 1, 'supplier': 'A24', 'supplier_id': 5, 'invoice_number': 'F1',
               'invoice_date': '2026-08-31', 'net_value': 100, 'invoice_value': 119,
               'subtract_vat': True, 'due_date': '2026-09-30'}
        row.update(over)
        return row

    def test_uses_override_preset_when_present(self):
        from core.suppliers import routes
        fake = _FakeRepo()
        with patch.object(routes, '_repo', fake):
            pairs = routes._to_invoice_config_pairs([self._row(konto_config_id=7)], company_id=2, skipped=[])
        assert len(pairs) == 1
        _invoice, konto = pairs[0]
        assert konto['konto_debit'] == 'BYID-7'
        assert fake.by_id_calls == [7]
        assert fake.effective_calls == []

    def test_falls_back_to_active_without_preset(self):
        from core.suppliers import routes
        fake = _FakeRepo()
        with patch.object(routes, '_repo', fake):
            pairs = routes._to_invoice_config_pairs([self._row(konto_config_id=None)], company_id=2, skipped=[])
        _invoice, konto = pairs[0]
        assert konto['konto_debit'] == 'ACTIVE'
        assert fake.effective_calls == [(5, 2)]
        assert fake.by_id_calls == []

    def test_text_built_from_first_line_name_and_description(self):
        from core.suppliers import routes
        row = self._row(line_items_json=[{'name': 'Transport', 'description': 'Cursă BV-CJ'}])
        with patch.object(routes, '_repo', _FakeRepo()):
            pairs = routes._to_invoice_config_pairs([row], company_id=2, skipped=[])
        invoice, _konto = pairs[0]
        assert invoice['line_description'] == 'Transport — Cursă BV-CJ'

    def test_text_falls_back_to_efactura_xml_when_line_items_empty(self):
        from core.suppliers import routes
        row = self._row(line_items_json=None)  # no stored line_items → XML fallback
        xml_map = {1: '<xml/>'}
        target = 'core.connectors.efactura.services.invoice_allocation_service.xml_to_line_items'
        with patch.object(routes, '_repo', _FakeRepo()), \
             patch(target, return_value=[{'name': 'Din XML', 'description': 'detaliu'}]) as parse:
            pairs = routes._to_invoice_config_pairs([row], company_id=2, skipped=[], xml_map=xml_map)
        invoice, _konto = pairs[0]
        assert invoice['line_description'] == 'Din XML — detaliu'
        parse.assert_called_once_with('<xml/>')

    def test_text_empty_when_no_line_items_and_no_xml(self):
        from core.suppliers import routes
        row = self._row(line_items_json=None)
        with patch.object(routes, '_repo', _FakeRepo()):
            pairs = routes._to_invoice_config_pairs([row], company_id=2, skipped=[], xml_map={})
        invoice, _konto = pairs[0]
        assert invoice['line_description'] == ''


# ═══════════════════════════════════════════════
# Pure export: the chosen preset's accounts drive the rows
# ═══════════════════════════════════════════════
class TestImportStatusMarking:

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_mark_imported_sets_importat_from_bugetata(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cursor = _mock_conn_cursor()
        mock_get_db.return_value = conn
        mock_get_cursor.return_value = cursor
        repo = SupplierMasterRepository()
        repo.mark_invoices_imported([1, 2, 3])
        sql = str(cursor.execute.call_args_list[-1].args[0]).lower()
        assert "status = 'importat'" in sql
        assert "lower(status) = 'bugetata'" in sql

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_unmark_reverts_importat_to_bugetata(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cursor = _mock_conn_cursor()
        mock_get_db.return_value = conn
        mock_get_cursor.return_value = cursor
        repo = SupplierMasterRepository()
        repo.unmark_imported_invoices([1])
        sql = str(cursor.execute.call_args_list[-1].args[0]).lower()
        assert "status = 'bugetata'" in sql
        assert "lower(status) = 'importat'" in sql

    def test_mark_imported_empty_is_noop(self):
        from core.suppliers.repository import SupplierMasterRepository
        assert SupplierMasterRepository().mark_invoices_imported([]) == 0

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_import_ready_ids_returns_query_ids(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cursor = _mock_conn_cursor()
        mock_get_db.return_value = conn
        mock_get_cursor.return_value = cursor
        cursor.fetchall.return_value = [{'id': 5}, {'id': 9}]
        repo = SupplierMasterRepository()
        assert repo.import_ready_ids([5, 7, 9], company_id=2) == [5, 9]
        sql = str(cursor.execute.call_args_list[-1].args[0]).lower()
        assert "lower(i.status) = 'bugetata'" in sql
        assert 'kc.is_active' in sql

    def test_import_ready_ids_empty_is_noop(self):
        from core.suppliers.repository import SupplierMasterRepository
        assert SupplierMasterRepository().import_ready_ids([]) == []


class TestSchemasForInvoiceHelpers:

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_get_invoice_override_returns_id(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cursor = _mock_conn_cursor()
        mock_get_db.return_value = conn
        mock_get_cursor.return_value = cursor
        cursor.fetchone.return_value = {'konto_config_id': 42}
        assert SupplierMasterRepository().get_invoice_override(7) == 42

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_get_invoice_override_none_when_absent(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cursor = _mock_conn_cursor()
        mock_get_db.return_value = conn
        mock_get_cursor.return_value = cursor
        cursor.fetchone.return_value = None
        assert SupplierMasterRepository().get_invoice_override(7) is None

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_invoice_supplier_name(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cursor = _mock_conn_cursor()
        mock_get_db.return_value = conn
        mock_get_cursor.return_value = cursor
        cursor.fetchone.return_value = {'supplier': 'A24 ROAD PATROL SRL'}
        assert SupplierMasterRepository().invoice_supplier_name(7) == 'A24 ROAD PATROL SRL'


class TestBuildMedlineRowsUsesConfig:

    def _invoice(self):
        return {'supplier': 'A24', 'invoice_number': '2195', 'invoice_date': '2026-08-31',
                'due_date': '2026-09-30', 'net_amount': 100, 'vat_amount': 19, 'gross_amount': 119}

    def test_different_presets_yield_different_accounts(self):
        from core.suppliers.eurofib_export import build_medline_rows, _COL_INDEX
        cfg_a = {'konto_debit': '628701', 'konto_credit': '40102793', 'klient': '140',
                 'steuercode': '621', 'belegart': 'JC'}
        cfg_b = {'konto_debit': '371000', 'konto_credit': '40100001', 'klient': '140',
                 'steuercode': '622', 'belegart': 'JC'}
        credit_a, debit_a = build_medline_rows(self._invoice(), cfg_a)
        credit_b, debit_b = build_medline_rows(self._invoice(), cfg_b)
        assert debit_a[_COL_INDEX['konto']] == '628701'
        assert credit_a[_COL_INDEX['konto']] == '40102793'
        assert debit_b[_COL_INDEX['konto']] == '371000'
        assert credit_b[_COL_INDEX['konto']] == '40100001'
        # amounts identical, only the accounts differ with the preset
        assert debit_a[_COL_INDEX['betrag']] == debit_b[_COL_INDEX['betrag']] == '100.00'


class TestBuildMedlineRowsPerLine:
    def _invoice(self):
        return {'supplier': 'A24', 'invoice_number': '2195', 'invoice_date': '2026-08-31',
                'due_date': '2026-09-30'}

    def test_balanced_credit_debit_pair_per_line(self):
        # Since 5f7731a34, EACH budgeting line is a balanced credit(Haben, gross)+debit(Soll, net)
        # pair on that line's own schema; base_config only backfills klient/belegart/extbeleg.
        from core.suppliers.eurofib_export import build_medline_rows_per_line, _COL_INDEX, _MARKER_INDEX
        base = {'konto_credit': '40102793', 'klient': '140', 'belegart': 'JC',
                'gegenkonto_credit': '', 'text_template': ''}
        lines = [
            {'net': 100.0, 'vat': 21.0, 'text': 'Gaze naturale',
             'config': {'konto_debit': '628701', 'konto_credit': '40102793', 'steuercode': '621',
                        'gegenkonto_debit': '', 'kostenstelle_debit': '0393'}},
            {'net': 50.0, 'vat': 10.5, 'text': 'Acciza',
             'config': {'konto_debit': '635000', 'konto_credit': '40102794', 'steuercode': '622',
                        'gegenkonto_debit': '', 'kostenstelle_debit': '0393'}},
        ]
        rows = build_medline_rows_per_line(self._invoice(), base, lines)
        assert len(rows) == 4  # 2 lines x (credit + debit)
        c1, d1, c2, d2 = rows
        # credits carry the 'x' new-document marker; debits don't
        assert c1[_MARKER_INDEX] == 'x' and c2[_MARKER_INDEX] == 'x'
        assert d1[_MARKER_INDEX] == '' and d2[_MARKER_INDEX] == ''
        assert [r[_COL_INDEX['soll_haben']] for r in rows] == ['h', 's', 'h', 's']
        # pair 1 — line 1's own schema, klient backfilled from base_config
        assert c1[_COL_INDEX['konto']] == '40102793'
        assert c1[_COL_INDEX['betrag']] == '121.00'   # gross = 100 + 21
        assert c1[_COL_INDEX['klient']] == '140'
        assert d1[_COL_INDEX['konto']] == '628701'
        assert d1[_COL_INDEX['betrag']] == '100.00'
        assert d1[_COL_INDEX['steuerbetrag']] == '21.00'
        assert d1[_COL_INDEX['steuercode']] == '621'
        assert d1[_COL_INDEX['text']] == 'Gaze naturale'
        # pair 2 — line 2's own schema (its own credit konto wins over base_config's)
        assert c2[_COL_INDEX['konto']] == '40102794'
        assert c2[_COL_INDEX['betrag']] == '60.50'    # gross = 50 + 10.5
        assert d2[_COL_INDEX['konto']] == '635000'
        assert d2[_COL_INDEX['betrag']] == '50.00'
        # credits still sum to the invoice gross total
        credit_total = sum(float(r[_COL_INDEX['betrag']]) for r in rows
                           if r[_COL_INDEX['soll_haben']] == 'h')
        assert credit_total == 181.50

    def test_empty_line_configs_returns_empty(self):
        from core.suppliers.eurofib_export import build_medline_rows_per_line
        assert build_medline_rows_per_line(self._invoice(), {'konto_credit': '4'}, []) == []


class TestPerLineRepo:
    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_set_per_line_false_clears_line_rows(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cur = _mock_conn_cursor(); mock_get_db.return_value = conn; mock_get_cursor.return_value = cur
        SupplierMasterRepository().set_invoice_per_line(7, False)
        sqls = _executed_sql(cur)
        assert any('delete from invoice_line_konto_override' in s for s in sqls)
        assert any('insert into invoice_konto_override' in s for s in sqls)

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_set_line_preset_null_deletes(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cur = _mock_conn_cursor(); mock_get_db.return_value = conn; mock_get_cursor.return_value = cur
        SupplierMasterRepository().set_invoice_line_preset(7, 2, None)
        assert any('delete from invoice_line_konto_override' in s for s in _executed_sql(cur))

    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_get_override_full_returns_per_line(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cur = _mock_conn_cursor(); mock_get_db.return_value = conn; mock_get_cursor.return_value = cur
        cur.fetchone.return_value = {'konto_config_id': 5, 'per_line': True}
        assert SupplierMasterRepository().get_invoice_override_full(7) == {'konto_config_id': 5, 'per_line': True}


class TestPerLineExportWiring:
    def _row(self, **over):
        row = {'id': 1, 'supplier': 'A24', 'supplier_id': 5, 'invoice_number': 'F1',
               'invoice_date': '2026-08-31', 'net_value': 150, 'invoice_value': 178.50,
               'subtract_vat': True, 'due_date': '2026-09-30'}
        row.update(over)
        return row

    def test_per_line_builds_line_configs(self):
        from core.suppliers import routes
        fake = _FakeRepo()
        fake.line_over = {}  # both lines use base preset id 7
        items = [{'amount': 100, 'vat_rate': 19, 'name': 'A'}, {'amount': 50, 'vat_rate': 19, 'name': 'B'}]
        with patch.object(routes, '_repo', fake):
            pairs = routes._to_invoice_config_pairs(
                [self._row(per_line=True, konto_config_id=7, line_items_json=items)], company_id=2, skipped=[])
        assert len(pairs) == 1
        invoice, _konto = pairs[0]
        lc = invoice['line_configs']
        assert len(lc) == 2
        assert lc[0]['net'] == 100.0 and lc[0]['vat'] == 19.0 and lc[0]['text'] == 'A'
        assert lc[0]['config']['konto_debit'] == 'BYID-7'
        assert lc[1]['net'] == 50.0 and lc[1]['vat'] == 9.5

    def test_per_line_totals_mismatch_skipped(self):
        from core.suppliers import routes
        fake = _FakeRepo(); fake.line_over = {}
        items = [{'amount': 100, 'vat_rate': 19, 'name': 'A'}]  # gross 119 != invoice_value 178.50
        skipped = []
        with patch.object(routes, '_repo', fake):
            pairs = routes._to_invoice_config_pairs(
                [self._row(per_line=True, konto_config_id=7, line_items_json=items)], company_id=2, skipped=skipped)
        assert pairs == []
        assert skipped and skipped[0]['reason'] == 'line_totals_mismatch'


class TestAllocExportWiring:
    """Per alocare (Phase 4): _build_line_configs sources one config per allocation zone
    (its allocated net + its schema), falling back to the invoice base preset, and skips the
    invoice when Σ(net+VAT) across zones diverges from the invoice gross."""

    def _row(self, **over):
        row = {'id': 1, 'supplier': 'A24', 'supplier_id': 5, 'invoice_number': 'F1',
               'invoice_date': '2026-08-31', 'net_value': 150, 'invoice_value': 178.50,
               'subtract_vat': True, 'due_date': '2026-09-30'}
        row.update(over)
        return row

    def test_alloc_builds_zone_configs(self):
        from core.suppliers import routes
        fake = _FakeRepo()
        # Zone A carries its own schema (id 8); Zone B has none → falls back to base preset 7.
        fake.allocs = [
            {'value': 100, 'vat_rate': 19, 'konto_config_id': 8, 'line_name': 'Gaze', 'department': 'VW'},
            {'value': 50, 'vat_rate': 19, 'konto_config_id': None, 'line_name': 'Acciza', 'department': 'Audi'},
        ]
        with patch.object(routes, '_repo', fake):
            pairs = routes._to_invoice_config_pairs(
                [self._row(alloc_mode=True, konto_config_id=7)], company_id=2, skipped=[])
        assert len(pairs) == 1
        invoice, _konto = pairs[0]
        lc = invoice['line_configs']
        assert len(lc) == 2
        assert lc[0]['net'] == 100.0 and lc[0]['vat'] == 19.0
        assert lc[0]['text'] == 'Gaze · VW'
        assert lc[0]['config']['konto_debit'] == 'BYID-8'   # zone's own schema
        assert lc[1]['net'] == 50.0 and lc[1]['vat'] == 9.5
        assert lc[1]['config']['konto_debit'] == 'BYID-7'   # base fallback

    def test_alloc_totals_mismatch_skipped(self):
        from core.suppliers import routes
        fake = _FakeRepo()
        fake.allocs = [{'value': 100, 'vat_rate': 19, 'konto_config_id': None, 'line_name': 'A', 'department': 'VW'}]
        skipped = []
        with patch.object(routes, '_repo', fake):
            pairs = routes._to_invoice_config_pairs(
                [self._row(alloc_mode=True, konto_config_id=7)], company_id=2, skipped=skipped)  # 119 != 178.50
        assert pairs == []
        assert skipped and skipped[0]['reason'] == 'line_totals_mismatch'


class TestAllocRepo:
    @patch(f'{_B}.release_db')
    @patch(f'{_B}.get_cursor')
    @patch(f'{_B}.get_db')
    def test_list_allocations_with_konto_shape(self, mock_get_db, mock_get_cursor, mock_release):
        from core.suppliers.repository import SupplierMasterRepository
        conn, cur = _mock_conn_cursor(); mock_get_db.return_value = conn; mock_get_cursor.return_value = cur
        row = {'line_index': 0, 'value': 100.0, 'department': 'VW',
               'konto_config_id': 8, 'vat_rate': 19.0, 'line_name': 'Gaze'}
        cur.fetchall.return_value = [row]
        rows = SupplierMasterRepository().list_invoice_allocations_with_konto(7)
        # Contract _build_line_configs depends on: exactly these keys, passed straight through.
        assert rows == [row]
        sql = str(cur.execute.call_args_list[-1].args[0]).lower()
        assert 'from allocations a' in sql and 'join invoices i' in sql
        assert 'a.invoice_id = %s' in sql
        assert cur.execute.call_args_list[-1].args[1] == (7,)
