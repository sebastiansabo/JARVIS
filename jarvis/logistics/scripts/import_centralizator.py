"""One-off importer: Centralizator Logistica Audi si AAP.xlsx -> logistics_*.

Maps the 5 vehicle tabs (INTERN, MASINI EXPUNERE, AAP, EXPORT IN DERULARE,
EXPORT LIVRATE) to logistics_vehicles + derived logistics_tasks, under one
company. Idempotent: clears the target company's logistics rows first.

Usage:
  DATABASE_URL=postgresql://localhost/defaultdb PYTHONPATH=jarvis \
    venv/bin/python jarvis/logistics/scripts/import_centralizator.py \
    "/path/Centralizator Logistica Audi si AAP.xlsx" --company 11
"""
import os, re, sys, argparse
from datetime import datetime, date

import database  # noqa: F401  (import first so init_db completes -> no circular import)
from database import get_db, get_cursor, release_db
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.repositories.task_repository import TaskRepository

_DATE_RE = re.compile(r'(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{2,4})')


def parse_date(v):
    """Return an ISO date string or None from a messy cell."""
    if v is None:
        return None
    if isinstance(v, (datetime, date)):
        return v.date().isoformat() if isinstance(v, datetime) else v.isoformat()
    s = str(v)
    m = _DATE_RE.search(s)
    if not m:
        return None
    d, mo, y = m.groups()
    y = int(y)
    if y < 100:
        y += 2000
    try:
        return date(y, int(mo), int(d)).isoformat()
    except ValueError:
        return None


def has(v, *needles):
    s = (str(v) if v is not None else '').lower()
    return any(n in s for n in needles)


def clean(v):
    if v is None:
        return None
    s = str(v).strip()
    return s or None


# Per-tab column name candidates (first match wins; case-insensitive contains).
SHEETS = {
    'INTERN':             dict(dest='Intern',   order=['nr comanda'], model=['autoturism'], vin=['serie sasiu'], client=['client'], arrive=['data sosire aw'], pdi_done=['data pdi efectuat'], daune=['obs/daune', 'daune'], seller=['vanzator']),
    'MASINI EXPUNERE':    dict(dest='Expunere', order=['nr comanda'], model=['autoturism'], vin=['serie sasiu'], client=['client'], arrive=['data sosire aw'], pdi_done=['data pdi efectuat'], daune=['obs/daune', 'daune'], seller=['vanzator']),
    'AAP':                dict(dest='AAP',      order=[],             model=['autoturism'], vin=['serie sasiu'], client=['client'], arrive=['data sosire aw'], rar=['data programare rar'], daune=['obs/daune', 'daune'], seller=['vanzator'], centru=['centru de facturare']),
    'EXPORT IN DERULARE': dict(dest='Export',   order=['comanda'],    model=['model'],      vin=['s.s'],        client=['client'], arrive=['data sosire aw'], incasare=['incasare'], pdi=['status pdi'], daune=['observatii', 'daune'], livrat=['data livrare extern']),
    'EXPORT LIVRATE':     dict(dest='Export',   order=['comanda'],    model=['model'],      vin=['s.s'],        client=['client'], arrive=['data sosire aw'], pdi=['status pdi'], livrat=['data livrare extern'], delivered=True),
}


def header_map(ws):
    hdr = next(ws.iter_rows(min_row=1, max_row=1, values_only=True))
    return [(str(h).strip().lower() if h is not None else '') for h in hdr]


def find(hdr, cands):
    for c in cands:
        for i, h in enumerate(hdr):
            if c in h:
                return i
    return None


def val(row, hdr, cands):
    i = find(hdr, cands)
    return clean(row[i]) if (i is not None and i < len(row)) else None


def run(path, company_id):
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    vrepo, trepo = LogisticsVehicleRepository(), TaskRepository()

    # clean slate for this company
    conn = get_db(); cur = get_cursor(conn)
    cur.execute("DELETE FROM logistics_tasks WHERE company_id=%s", (company_id,))
    cur.execute("DELETE FROM logistics_vehicles WHERE company_id=%s", (company_id,))
    conn.commit(); release_db(conn)

    seen = set()
    stats = {}
    for sheet, cfg in SHEETS.items():
        if sheet not in wb.sheetnames:
            continue
        ws = wb[sheet]
        hdr = header_map(ws)
        nv = nt = 0
        for ri, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if not any(c not in (None, '') for c in row):
                continue
            vin = val(row, hdr, cfg['vin'])
            model = val(row, hdr, cfg['model'])
            order = val(row, hdr, cfg['order']) if cfg.get('order') else None
            if not order:
                order = (f"{vin}" if vin else None) or (f"{sheet[:3].upper()}-{ri}")
            if not vin and not model and not order:
                continue
            if order in seen:
                continue
            seen.add(order)

            delivered = cfg.get('delivered') or has(val(row, hdr, cfg.get('pdi_done', [])), 'livrat') or has(val(row, hdr, cfg.get('livrat', [])), 'livrat')
            arrived = parse_date(val(row, hdr, cfg['arrive'])) is not None or has(val(row, hdr, cfg['arrive']), 'aw')
            daune = val(row, hdr, cfg.get('daune', []))
            incasare = val(row, hdr, cfg.get('incasare', []))

            if delivered:
                etapa, predare = 'În stoc', 'Predat'
            elif cfg['dest'] == 'Expunere' and arrived:
                etapa, predare = 'Expunere', 'În așteptare'
            elif arrived:
                etapa, predare = 'În pregătire', 'În așteptare'
            else:
                etapa, predare = 'În tranzit', 'În așteptare'
            # export payment gate
            if cfg['dest'] == 'Export' and not delivered and incasare and not has(incasare, 'da'):
                predare = 'Blocat'
            if daune:
                predare = 'Blocat'

            v = vrepo.create_vehicle({
                'order_ref': str(order)[:50], 'vin': (vin or None), 'model': (model or '—')[:120],
                'destinatie': cfg['dest'], 'etapa_parc': etapa, 'predare': predare,
                'arrived_at': parse_date(val(row, hdr, cfg['arrive'])), 'company_id': company_id,
            })
            nv += 1

            if not delivered:
                pdi_done = has(val(row, hdr, cfg.get('pdi_done', [])), 'da') or has(val(row, hdr, cfg.get('pdi', [])), 'efectuat')
                status = 'Finalizat' if pdi_done else ('În lucru' if arrived else 'De făcut')
                seller = val(row, hdr, cfg.get('seller', []))
                t = {'vehicle_id': v['id'], 'action': 'Recepționează mașina', 'type': 'Recepție',
                     'status': status, 'assignee': 'Logistică', 'company_id': company_id}
                if daune:
                    t['status'] = 'Blocat'; t['block_reason'] = daune[:200]; t['block_next_action'] = 'Remediere daună'
                trepo.create_task(t); nt += 1
                rar = parse_date(val(row, hdr, cfg.get('rar', [])))
                if rar:
                    trepo.create_task({'vehicle_id': v['id'], 'action': 'Confirmă programarea RAR',
                                       'type': 'Programare', 'status': 'De făcut', 'assignee': 'Logistică',
                                       'due_at': rar, 'company_id': company_id}); nt += 1
        stats[sheet] = (nv, nt)
    return stats


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('path')
    ap.add_argument('--company', type=int, default=11)
    a = ap.parse_args()
    s = run(a.path, a.company)
    tv = sum(v for v, _ in s.values()); tt = sum(t for _, t in s.values())
    for sheet, (nv, nt) in s.items():
        print(f"  {sheet}: {nv} vehicles, {nt} tasks")
    print(f"TOTAL: {tv} vehicles + {tt} tasks under company {a.company}")
