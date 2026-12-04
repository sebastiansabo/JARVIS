"""Phase 2 — the derived 6-column stage board (design doc
`2026-12-04-jarvis-parc-flux01-stage-board-design.md`).

A READ-ONLY reflection of the Flux-01 engine: each car's column is COMPUTED
from existing state (etapa_parc, predare, an open CMR repair, an active
delivery request, the reception task) — it advances only through the engine's
own gates (reception confirm → delivery request → mark_ready → mark_delivered),
never by dragging a card. No new workflow engine, no new DB columns.

`derive_stage` is a PURE function: one resting column per car, evaluated 6→1
(first match wins), so a damaged car with a delivery request stays in Daună.
`list_stages` groups the company-scoped cars into the six columns and attaches
chips, reusing `readiness.evaluate` for the preparation-blocker chips. No SQL
here — the facts come from `LogisticsVehicleRepository.list_for_stages`.
"""
from typing import Any, Dict, List

from logistics.repositories._scope import _NO_SCOPE
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.services import readiness

# ── Column keys (stable ids) + Romanian labels, left→right. Single source;
#    mirrored in frontend/src/api/logistics.ts. ──
STAGE_IN_TRANZIT = 'in_tranzit'
STAGE_RECEPTIONAT = 'receptionat'
STAGE_DAUNA = 'dauna'
STAGE_IN_PREGATIRE = 'in_pregatire'
STAGE_PREGATIT = 'pregatit'
STAGE_PREDAT = 'predat'

STAGE_COLUMNS: List[tuple] = [
    (STAGE_IN_TRANZIT, 'În tranzit'),
    (STAGE_RECEPTIONAT, 'Recepționat'),
    (STAGE_DAUNA, 'Daună / Reparație'),
    (STAGE_IN_PREGATIRE, 'În pregătire livrare'),
    (STAGE_PREGATIT, 'Pregătit de predare'),
    (STAGE_PREDAT, 'Predat'),
]

# Enum values this board reads, mirrored from the vehicle schema / moves /
# readiness (the single Romanian source those modules already share).
_ETAPA_IN_TRANZIT = 'În tranzit'
_PREDARE_READY = 'Pregătit de predare'
_PREDARE_DELIVERED = 'Predat'
_ASSOCIATION_IN_CLARIFICARE = 'În clarificare'
_RECEPTION_BLOCKED = 'Blocat'

# Default owning role per resting column — overridden in the prep column by the
# open blocker's own owner (design: "owning role from the open blocker's owner
# or the stage").
_STAGE_OWNER = {
    STAGE_IN_TRANZIT: 'Logistică',
    STAGE_RECEPTIONAT: 'Logistică',
    STAGE_DAUNA: 'Service',
    STAGE_IN_PREGATIRE: 'Logistică',
    STAGE_PREGATIT: 'Logistică',
    STAGE_PREDAT: None,
}

_TONE_NEUTRAL = 'neutral'
_TONE_WARN = 'warn'
_TONE_DANGER = 'danger'


def derive_stage(facts: Dict[str, Any]) -> str:
    """The ONE resting column for a car, from existing facts, evaluated 6→1
    (first match wins): Predat > Pregătit > Daună(open repair) >
    În pregătire(active request) > Recepționat > În tranzit.

    `facts` keys read: `predare`, `etapa_parc`, `has_open_cmr_repair`,
    `has_active_request`. 'Received' = etapa_parc != 'În tranzit'."""
    predare = facts.get('predare')
    if predare == _PREDARE_DELIVERED:
        return STAGE_PREDAT
    if predare == _PREDARE_READY:
        return STAGE_PREGATIT
    received = facts.get('etapa_parc') != _ETAPA_IN_TRANZIT
    if received and facts.get('has_open_cmr_repair'):
        return STAGE_DAUNA
    if received and facts.get('has_active_request'):
        return STAGE_IN_PREGATIRE
    if received:
        return STAGE_RECEPTIONAT
    return STAGE_IN_TRANZIT


def _chip(label: str, tone: str = _TONE_NEUTRAL, eta: Any = None) -> Dict[str, Any]:
    chip = {'label': label, 'tone': tone}
    if eta:
        chip['eta'] = eta
    return chip


def _reception_chip(reception_task):
    """Col 1 ('În tranzit') chip: 'Lipsă' for a blocked reception (missing at
    unload), else 'Recepție deschisă'; carries the task's ETA when set."""
    if not reception_task:
        return None
    eta = reception_task.get('eta') or reception_task.get('due_at')
    if reception_task.get('status') == _RECEPTION_BLOCKED:
        return _chip('Lipsă', _TONE_DANGER, eta=eta)
    return _chip('Recepție deschisă', _TONE_WARN, eta=eta)


def _build_card(facts: Dict[str, Any], stage: str, blockers: List[Dict[str, Any]]) -> Dict[str, Any]:
    card = {
        'id': facts['id'],
        'model': facts.get('vehicul'),
        'order_ref': facts.get('order_ref'),
        'vin': facts.get('vin'),
        'stage': stage,
        'owner': _STAGE_OWNER.get(stage),
        'chips': [],
    }
    chips = card['chips']

    if stage == STAGE_IN_TRANZIT:
        chip = _reception_chip(facts.get('reception_task'))
        if chip:
            chips.append(chip)
    elif stage == STAGE_RECEPTIONAT:
        if facts.get('association_status') == _ASSOCIATION_IN_CLARIFICARE:
            chips.append(_chip('În clarificare', _TONE_WARN))
    elif stage == STAGE_DAUNA:
        claim = facts.get('open_repair_claim_status')
        if claim:
            chips.append(_chip(claim, _TONE_WARN))
    elif stage == STAGE_IN_PREGATIRE:
        for blocker in blockers:
            chips.append(_chip(blocker['label'], _TONE_DANGER, eta=blocker.get('eta')))
        if facts.get('request_short_notice'):
            chips.append(_chip('Preaviz sub 2 zile', _TONE_WARN))
        if blockers:
            card['owner'] = blockers[0]['owner']

    return card


def list_stages(company_id=None, company_ids=_NO_SCOPE) -> Dict[str, Any]:
    """The derived stage board for a tenant scope: the six columns (always all
    present, left→right) with each car grouped into its single resting column.

    `readiness.evaluate` runs only for the cars in 'În pregătire livrare' (the
    few in active preparation), to turn their open blockers into chips; every
    other column derives its chips straight from the bulk facts. Scope args
    match the register (single `company_id`, or `company_ids` for the Toate
    Companiile view)."""
    rows = LogisticsVehicleRepository().list_for_stages(company_id, company_ids)
    grouped: Dict[str, List[Dict[str, Any]]] = {key: [] for key, _ in STAGE_COLUMNS}

    for facts in rows:
        short_notice = facts.get('active_request_short_notice')
        facts['has_active_request'] = short_notice is not None
        facts['request_short_notice'] = bool(short_notice)
        stage = derive_stage(facts)
        blockers = (
            readiness.evaluate(facts['id'])['blockers']
            if stage == STAGE_IN_PREGATIRE else []
        )
        grouped[stage].append(_build_card(facts, stage, blockers))

    return {'columns': [{'key': key, 'label': label, 'cars': grouped[key]}
                        for key, label in STAGE_COLUMNS]}
