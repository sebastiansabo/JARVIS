"""Mapping-rule dispatch for the intake pipeline — trigger_code -> handler.

A plain dict registry (not an if/elif chain) so a later task can add the
`ETA actualizat` rule (Task 3 of the spine plan) by adding one entry to
RULES, without touching the dispatch logic in intake.py or any existing
handler.

Each handler owns the full idempotency decision for its own trigger_code —
e.g. the default "create" handler below treats a pre-existing vehicle as a
duplicate, while a future "update" handler (ETA actualizat) would instead
require the vehicle to already exist. That's why handlers receive the repos
and return the complete `{"result": ..., ...}` outcome rather than a central
dedup check living in intake.py.

No SQL here — all DB access goes through the Task 1 repositories bundled
into RuleContext.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional

from logistics.repositories.damage_repository import DamageRepository
from logistics.repositories.dispo_status_repository import DispoStatusRepository
from logistics.repositories.dispo_stock_repository import DispoStockRepository
from logistics.repositories.history_repository import HistoryRepository
from logistics.repositories.outbound_event_repository import OutboundEventRepository
from logistics.repositories.task_repository import TaskRepository
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository

# Exact Romanian-diacritic enum values the design spec fixes for this rule.
_RECEPTIE_TASK_TYPE = 'Recepție'
_RECEPTIE_ACTION = 'Recepționează mașina'
_ETAPA_IN_TRANZIT = 'În tranzit'
_HISTORY_CREATED = 'created'
_HISTORY_ETA_UPDATED = 'eta_updated'
_HISTORY_ETA_NO_OPEN_TASK = 'eta_no_open_task'
_HISTORY_INTAKE_BACKFILL = 'intake_backfill'
_INTAKE_ACTOR = 'intake:jarvis-alpha'
# import_centralizator.py's "no real order number yet" placeholder for a
# missing model -- backfill treats it the same as NULL.
_MODEL_PLACEHOLDER = '—'

# Flux 01: sales/stock identity carried on the feed payload (D5) — stored on
# the vehicle at create AND backfilled (missing->fill) on a later push.
_FEED_IDENTITY_FIELDS = ('tip_stoc', 'sales_user_id', 'sales_advisor_name', 'client_name')
# VIN-association state + the unmatched-reception placeholder order_ref prefix.
_ASSOCIATION_ASOCIAT = 'Asociat'
_ASSOCIATION_CLARIFICARE = 'În clarificare'
_VIN_PLACEHOLDER_PREFIX = 'VIN:'
_RESULT_IGNORED = 'ignored'
_OUTBOUND_LIVRAT_DEALER = 'Livrat dealer'


@dataclass
class RuleContext:
    """Everything a rule handler needs, bundled so dispatch stays a plain
    dict lookup instead of threading a long argument list through intake.py."""
    order_ref: str
    payload: Dict[str, Any]
    event_ts: Optional[int]
    company_id: int
    vehicle_repo: LogisticsVehicleRepository
    task_repo: TaskRepository
    history_repo: HistoryRepository


RuleHandler = Callable[[RuleContext], Dict[str, Any]]


def _apply_confirmed_guard(vehicle: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    """Strip any key from `patch` that's marked confirmed (truthy) in
    `vehicle['confirmed_fields']` before it reaches `update_vehicle`.

    Human-confirmed data at Recepție (bay, VIN, keys, condition…) is
    authoritative over the intake feed (design spec §2 acceptance test 3) —
    an intake-driven update to an EXISTING vehicle's columns must never
    silently overwrite it. The ordering guard in intake.py already stops
    the one required scenario (a stale event) before any handler runs;
    this is the belt-and-suspenders for any vehicle-column update a
    handler makes on a *non-stale* event.
    """
    confirmed = vehicle.get('confirmed_fields') or {}
    return {k: v for k, v in patch.items() if not confirmed.get(k)}


def _forward_watermark(vehicle: Dict[str, Any], event_ts: Optional[int]) -> Optional[int]:
    """Return `event_ts` only when it strictly advances the vehicle's
    `last_event_ts` high-water mark; None when there's nothing to stamp (no
    event_ts, or an event_ts that is not newer than what's already
    recorded).

    `last_event_ts` is a monotonic watermark: intake.py's ordering guard
    relies on it only ever moving forward. The guard stops strictly-older
    events for the path it covers (order_ref-or-vin, company-scoped), but a
    handler that resolves its row differently — e.g. `handle_eta_actualizat`
    matches order_ref GLOBALLY — can still be reached by an out-of-order
    event the guard didn't catch (a cross-company / company_id-omitting
    delivery). Writing that event's older ts would drag the watermark
    backward and silently disable the guard for every later event on the
    row. Gating every stamp through this keeps the watermark forward-only no
    matter which path reaches the write."""
    if event_ts is None:
        return None
    current = vehicle.get('last_event_ts')
    if current is not None and event_ts <= current:
        return None
    return event_ts


def _create_vehicle_with_reception_task(ctx: RuleContext) -> Dict[str, Any]:
    """Create a new vehicle (etapa_parc='În tranzit', destinatie/vin/model/
    plate from payload) plus its first Recepție task (due_at from
    payload['eta']), and record the `created` history entry.

    vin/model/plate are mapped straight through from the payload (when
    present) so a push that already carries identity doesn't need a second
    event to fill it in — the backfill path (`handle_transport_in_derulare`)
    only has work to do for a push that arrives in SEPARATE pieces.

    Shared by `handle_transport_in_derulare` (every new order) and
    `handle_eta_actualizat`'s first-seen upsert — an `ETA actualizat` event
    can be the very first thing jarvis-alpha sends for an order, in which
    case it must stand up the same vehicle+card shape, just with the ETA
    already attached.

    All three writes — vehicle insert, task insert, `created` history row —
    run inside ONE `execute_many()` transaction (same discipline as
    moves.py's `_confirm_reception`), so a mid-write failure rolls back all
    of them. Without this, a crash right after the vehicle commits would
    leave a vehicle with NO Recepție card; on retry,
    `handle_transport_in_derulare`'s backfill match on order_ref/vin would
    then find the vehicle and treat it as an upsert instead of ever
    re-running this create -- the card would never get a second chance to
    be created.
    """
    vehicle_data = {
        'order_ref': ctx.order_ref,
        'vin': ctx.payload.get('vin'),
        'model': ctx.payload.get('model'),
        'plate': ctx.payload.get('plate'),
        'etapa_parc': _ETAPA_IN_TRANZIT,
        'destinatie': ctx.payload.get('destinatie'),
        'company_id': ctx.company_id,
        'last_event_ts': ctx.event_ts,
    }
    # Flux 01 (D5): carry the sales advisor / stock type / client straight
    # from the feed when present.
    for field in _FEED_IDENTITY_FIELDS:
        if ctx.payload.get(field) is not None:
            vehicle_data[field] = ctx.payload[field]

    def _work(cursor):
        vehicle = ctx.vehicle_repo.create_vehicle(vehicle_data, cursor=cursor)

        task = ctx.task_repo.create_task({
            'vehicle_id': vehicle['id'],
            'action': _RECEPTIE_ACTION,
            'type': _RECEPTIE_TASK_TYPE,
            'due_at': ctx.payload.get('eta'),
            'company_id': ctx.company_id,
        }, cursor=cursor)

        ctx.history_repo.record_history(
            vehicle['id'], _HISTORY_CREATED, None, vehicle,
            actor=_INTAKE_ACTOR, company_id=ctx.company_id, cursor=cursor,
        )

        return vehicle, task

    vehicle, task = ctx.task_repo.execute_many(_work)

    return {'result': 'created', 'vehicle_id': vehicle['id'], 'task_id': task['id']}


def _is_vin_fallback_order_ref(vehicle: Dict[str, Any]) -> bool:
    """True when `vehicle['order_ref']` is a VIN-fallback placeholder — the
    vehicle was seeded with no real order number, so order_ref was set to a
    VIN-derived placeholder instead of a real "AW-####" number. Two forms:
      - `order_ref == vin` (import_centralizator.py's `order = vin if vin
        else ...` seed convention); and
      - `order_ref == 'VIN:<vin>'` (Flux 01's unmatched/"în clarificare"
        reception — routes/reception.py).
    The real order number arriving later via jarvis-alpha is allowed to
    backfill either; a vehicle with a genuine order_ref never is."""
    vin = vehicle.get('vin')
    if not vin:
        return False
    order_ref = vehicle.get('order_ref')
    return order_ref == vin or order_ref == f'{_VIN_PLACEHOLDER_PREFIX}{vin}'


def _compute_backfill_patch(ctx: RuleContext, existing: Dict[str, Any]) -> Dict[str, Any]:
    """The subset of `ctx.payload` that fills a field on `existing` which is
    currently MISSING/weaker — never overwrites a field that already holds
    a real value (that's a human correction, not something an intake resend
    should ever do).

    Pure: doesn't apply the confirmed-fields guard or the order_ref UNIQUE
    pre-check — both are the caller's job, so this stays a plain read of
    the two dicts with no DB access.
    """
    payload = ctx.payload
    event_vin = payload.get('vin')
    patch: Dict[str, Any] = {}

    # VIN-fallback order_ref -> backfill with the real order number once a
    # push for the SAME car (matched by vin, since order_ref itself didn't
    # match) brings one. Guarded on the incoming order_ref actually being
    # different from both the current placeholder and the vin itself, so a
    # resend of the same placeholder-order push is never mistaken for a
    # real backfill.
    if (_is_vin_fallback_order_ref(existing)
            and ctx.order_ref != existing.get('order_ref')
            and ctx.order_ref != event_vin
            and ctx.order_ref != f'{_VIN_PLACEHOLDER_PREFIX}{event_vin}'):
        patch['order_ref'] = ctx.order_ref

    if not existing.get('vin') and event_vin:
        patch['vin'] = event_vin

    model = payload.get('model')
    if model and existing.get('model') in (None, _MODEL_PLACEHOLDER):
        patch['model'] = model

    plate = payload.get('plate')
    if plate and not existing.get('plate'):
        patch['plate'] = plate

    # Flux 01: a Transport event that matches an unmatched ("în clarificare")
    # reception resolves it — flip the VIN association to Asociat (R2). The
    # guard is "was in clarificare", so this never re-flips an already-
    # associated row.
    if existing.get('association_status') == _ASSOCIATION_CLARIFICARE:
        patch['association_status'] = _ASSOCIATION_ASOCIAT

    # Flux 01 (D5): backfill sales/stock identity the feed now carries,
    # whenever the existing row is still missing it.
    for field in _FEED_IDENTITY_FIELDS:
        value = payload.get(field)
        if value is not None and not existing.get(field):
            patch[field] = value

    return patch


def _backfill_existing_vehicle(ctx: RuleContext, existing: Dict[str, Any]) -> Dict[str, Any]:
    """Apply a `Transport in derulare` push to a vehicle that already
    exists (matched by order_ref or vin): fill whatever identity/fields are
    still missing, record that as an `intake_backfill` history row, and —
    on EVERY matched event, backfill or not — advance the stale-guard
    watermark `last_event_ts = ctx.event_ts`.

    The watermark stamp is the non-optional half: intake.py's stale-event
    guard only works if every applied event on an existing vehicle moves
    `last_event_ts` forward (the create path and `handle_eta_actualizat`'s
    update branch both already do this). A Centralizator-seeded vehicle
    arrives with `last_event_ts` NULL; if this path backfilled its vin but
    left `last_event_ts` NULL, the guard would stay permanently disabled
    for that row and a later OUT-OF-ORDER `ETA actualizat` could wrongly
    overwrite its Recepție due_at. So a true resend that adds no new
    identity still does the minimal `update_vehicle` to stamp the
    watermark — just with result `duplicate` (nothing was backfilled) and
    no `intake_backfill` history row.
    """
    candidate_patch = _compute_backfill_patch(ctx, existing)

    # UNIQUE-constraint pre-check, not a caught IntegrityError: checking
    # first lets the vehicle UPDATE + history INSERT below share ONE
    # execute_many() transaction without a SAVEPOINT -- an IntegrityError
    # caught mid-transaction on a shared cursor would otherwise poison the
    # rest of that transaction (Postgres requires a ROLLBACK, not just a
    # caught exception, once one statement has errored). A global lookup
    # (no company_id) because order_ref's UNIQUE constraint is global, not
    # per-tenant -- the same check scoped by company would miss a
    # conflicting row that lives in a different company.
    if 'order_ref' in candidate_patch:
        conflicting = ctx.vehicle_repo.get_vehicle_by_order_ref(candidate_patch['order_ref'])
        if conflicting and conflicting['id'] != existing['id']:
            candidate_patch = {k: v for k, v in candidate_patch.items() if k != 'order_ref'}

    backfill_patch = _apply_confirmed_guard(existing, candidate_patch)

    # The actual DB patch = the backfill fields PLUS the stale-guard
    # watermark. The watermark is stamped only when the event strictly
    # advances it (_forward_watermark) — forward-only, so an out-of-order
    # event that slips past intake.py's guard can never drag it backward;
    # that also covers "event_ts is None" (nothing to stamp). Routed
    # through _apply_confirmed_guard too, matching the other path
    # (belt-and-suspenders — confirmed_fields never realistically contains
    # last_event_ts).
    db_patch = dict(backfill_patch)
    watermark = _forward_watermark(existing, ctx.event_ts)
    if watermark is not None:
        db_patch.update(_apply_confirmed_guard(existing, {'last_event_ts': watermark}))

    if not db_patch:
        # No identity to backfill AND no event_ts to stamp — genuinely
        # nothing to do (e.g. an event with no event_ts resent on an
        # already-complete vehicle).
        return {'result': 'duplicate', 'vehicle_id': existing['id']}

    result = 'updated' if backfill_patch else 'duplicate'
    old_snapshot = {field: existing.get(field) for field in backfill_patch}

    def _work(cursor):
        ctx.vehicle_repo.update_vehicle(existing['id'], db_patch, cursor=cursor)
        # Only a real identity/field backfill earns an audit row; a
        # watermark-only stamp on a true duplicate is silent.
        if backfill_patch:
            ctx.history_repo.record_history(
                existing['id'], _HISTORY_INTAKE_BACKFILL, old_snapshot, backfill_patch,
                actor=_INTAKE_ACTOR, company_id=ctx.company_id, cursor=cursor,
            )

    ctx.vehicle_repo.execute_many(_work)

    return {'result': result, 'vehicle_id': existing['id']}


def handle_transport_in_derulare(ctx: RuleContext) -> Dict[str, Any]:
    """`Transport in derulare` — a new order entering the yard, OR a push
    that completes/backfills a vehicle jarvis already has a row for.

    Matched by order_ref first, then by vin
    (`get_vehicle_by_order_ref_or_vin`) so a push can complete a vehicle
    that was seeded without its real order number yet (e.g. the
    Centralizator import's vin-as-order_ref placeholder). No match ->
    create the vehicle + its first Recepție task. A match -> backfill
    whatever identity/fields are still missing (never overwrite a field
    that already holds a real value, never touch a confirmed_fields
    column); an event that adds nothing new on top of what's already there
    is a true `duplicate` no-op -- same idempotency contract as before, now
    just reached via an empty patch instead of "any existing row at all".
    """
    existing = ctx.vehicle_repo.get_vehicle_by_order_ref_or_vin(
        ctx.order_ref, ctx.payload.get('vin'), ctx.company_id,
    )
    if existing is None:
        outcome = _create_vehicle_with_reception_task(ctx)
    else:
        outcome = _backfill_existing_vehicle(ctx, existing)
        _enqueue_livrat_dealer_on_association(ctx, existing)

    # The car is on its way now, so it's no longer just Curtici stock — drop
    # any mirror row the yard VIN lookup kept for it (R2, Task 3).
    vin = ctx.payload.get('vin')
    if vin:
        DispoStockRepository().delete_by_vin(ctx.company_id, vin)

    return outcome


def _enqueue_livrat_dealer_on_association(ctx: RuleContext, existing: Dict[str, Any]) -> None:
    """R6 deferred enqueue: an unmatched ('în clarificare') reception that was
    ALREADY received (etapa past 'În tranzit') has no real Dispo order to
    report 'Livrat dealer' against until a feed event associates it. This
    event just did (the backfill flipped association to Asociat), so enqueue it
    now with the real order number. When the car is still in transit, the later
    reception confirm handles the enqueue instead (moves._confirm_reception)."""
    was_in_clarificare = existing.get('association_status') == _ASSOCIATION_CLARIFICARE
    already_received = existing.get('etapa_parc') != _ETAPA_IN_TRANZIT
    if not (was_in_clarificare and already_received):
        return
    vin = existing.get('vin') or ctx.payload.get('vin')
    has_damage = DamageRepository().has_open_cmr_repair(existing['id'])
    # `dispo_status` is the status jarvis-alpha should write back — the one an
    # admin mapped to role `livrat_dealer` (Task 5c), null when none is
    # configured. The event CODE stays 'Livrat dealer' (the outbound type).
    dispo_status = DispoStatusRepository().get_status_for_role(ctx.company_id, 'livrat_dealer')
    OutboundEventRepository().enqueue(
        ctx.company_id, ctx.order_ref, vin, _OUTBOUND_LIVRAT_DEALER,
        {'vin': vin, 'order_ref': ctx.order_ref,
         'arrived_at': datetime.now(timezone.utc).isoformat(),
         'has_damage': has_damage, 'dispo_status': dispo_status},
    )


def handle_stoc_curtici(ctx: RuleContext) -> Dict[str, Any]:
    """`Stoc Curtici` — a Dispo row still shown in the Curtici stock. It is NOT
    a car entering the yard yet: no vehicle and no task are created. We only
    mirror the minimum the yard VIN lookup needs to pre-fill an unmatched
    reception (R2), keyed on (company, vin). Skipped (ignored) when there's no
    vin, or when a real vehicle already exists for the vin (the lookup
    prioritises the vehicle, and a later Transport event drops the mirror
    anyway)."""
    vin = ctx.payload.get('vin')
    if not vin:
        return {'result': _RESULT_IGNORED}

    if ctx.vehicle_repo.get_vehicle_by_vin(vin, ctx.company_id) is not None:
        return {'result': _RESULT_IGNORED, 'vin': vin}

    DispoStockRepository().upsert({
        'company_id': ctx.company_id,
        'vin': vin,
        'order_ref': ctx.order_ref,
        'model': ctx.payload.get('model'),
        'dispo_status': ctx.payload.get('status'),
        'sales_advisor_name': ctx.payload.get('sales_advisor_name'),
    })
    return {'result': 'updated', 'vin': vin}


def handle_eta_actualizat(ctx: RuleContext) -> Dict[str, Any]:
    """`ETA actualizat` — jarvis-alpha pushed a revised ETA for an order.

    If the order is already known, update its still-open Recepție task's
    due_at in place (never a second card) and record an `eta_updated`
    history entry. If the order is unknown (no vehicle row yet — an ETA
    event can arrive before `Transport in derulare` does), this is the
    order's first-seen upsert: create the vehicle + Recepție task exactly
    like `Transport in derulare` would, via the same shared helper.
    """
    existing = ctx.vehicle_repo.get_vehicle_by_order_ref(ctx.order_ref)
    if existing is None:
        return _create_vehicle_with_reception_task(ctx)

    task = ctx.task_repo.get_open_reception_task(existing['id'])
    if task is None:
        # No open Recepție card left on this order (e.g. already received) —
        # nothing to move, so the event had no effect: `ignored` (not
        # `updated`, which would mislead downstream consumers). Still record
        # an audit row so the trail captures the late ETA push.
        ctx.history_repo.record_history(
            existing['id'], _HISTORY_ETA_NO_OPEN_TASK,
            None, {'eta': ctx.payload.get('eta')},
            actor=_INTAKE_ACTOR, company_id=ctx.company_id,
        )
        return {'result': 'ignored', 'vehicle_id': existing['id'], 'task_id': None}

    old_due_at = task.get('due_at')
    new_eta = ctx.payload.get('eta')

    # Stamp last_event_ts so a *later* stale/out-of-order event for this
    # order is caught by intake.py's ordering guard (deferred from Task 3 —
    # the create path already sets last_event_ts; this is the only other
    # path that applies an event to an existing vehicle, so it must too).
    # Forward-only via _forward_watermark: this handler matches order_ref
    # GLOBALLY while the guard is company-scoped, so a cross-company /
    # company_id-omitting event can reach here unguarded — stamping its
    # older ts would drag the watermark backward and disable the guard for
    # every later event. Computed up front (pure, no write) so the actual
    # writes below can run inside one transaction.
    vehicle_patch = None
    watermark = _forward_watermark(existing, ctx.event_ts)
    if watermark is not None:
        candidate_patch = _apply_confirmed_guard(existing, {'last_event_ts': watermark})
        if candidate_patch:
            vehicle_patch = candidate_patch

    # All writes — task due_at update, optional vehicle last_event_ts stamp,
    # `eta_updated` history row — run inside ONE `execute_many()`
    # transaction (same discipline as moves.py's `_confirm_reception`), so a
    # mid-write failure rolls back all of them instead of leaving the task's
    # due_at changed with no corresponding audit row (or vice versa).
    def _work(cursor):
        updated = ctx.task_repo.update_task(task['id'], {'due_at': new_eta}, cursor=cursor)

        if vehicle_patch:
            ctx.vehicle_repo.update_vehicle(existing['id'], vehicle_patch, cursor=cursor)

        ctx.history_repo.record_history(
            existing['id'], _HISTORY_ETA_UPDATED,
            {'due_at': old_due_at}, {'due_at': new_eta},
            actor=_INTAKE_ACTOR, company_id=ctx.company_id, cursor=cursor,
        )

        return updated

    updated_task = ctx.task_repo.execute_many(_work)

    return {
        'result': 'updated',
        'vehicle_id': existing['id'],
        'task_id': updated_task['id'],
    }


def handle_status_dispo(ctx: RuleContext) -> Dict[str, Any]:
    """`Status Dispo` (Task 5c, D1) — the configurable inbound. jarvis-alpha
    sends the raw Dispo status in `payload['status']`; Parc resolves its role
    from `logistics_dispo_status_map` (an admin setting) and delegates. NO
    Dispo status string is hardcoded here.

    - role `intrare_flux`: a car enters the flow. First event for the order →
      `handle_transport_in_derulare` (creates the vehicle + Recepție task,
      due_at from `payload['eta']`). A repeat on the SAME order with a changed
      `eta` → `handle_eta_actualizat` semantics (the open Recepție task's
      due_at is moved, never a second card).
    - role `stoc_curtici`: a Curtici-stock mirror row → `handle_stoc_curtici`.
    - no role (unmapped status, or a `livrat_dealer`/outbound-only status):
      `{"result": "ignored"}`. apply_event still logs the raw status (payload
      is stored), so Setări → Sincronizare shows which statuses arrive
      unmapped and an admin can map them.
    """
    role = DispoStatusRepository().get_role_for_status(ctx.company_id, ctx.payload.get('status'))
    if role == 'intrare_flux':
        # Resolve the row the same way handle_eta_actualizat does (order_ref,
        # global): a known order is a repeat → ETA-update semantics; an unknown
        # order is first-seen → the full create/vin-backfill of Transport.
        if ctx.vehicle_repo.get_vehicle_by_order_ref(ctx.order_ref) is not None:
            return handle_eta_actualizat(ctx)
        return handle_transport_in_derulare(ctx)
    if role == 'stoc_curtici':
        return handle_stoc_curtici(ctx)
    return {'result': _RESULT_IGNORED}


# trigger_code -> handler. Each handler owns its own idempotency semantics
# (see module docstring) — adding a rule is one entry here plus a
# `handle_*` function, with no changes to intake.py's dispatch.
#
# `Status Dispo` is the configurable inbound (Task 5c): it resolves the role
# from settings and delegates. The literal codes below stay registered so the
# contract tests and the Setări → Sincronizare simulator can still drive the
# handlers directly without a configured status map.
RULES: Dict[str, RuleHandler] = {
    'Transport in derulare': handle_transport_in_derulare,
    'ETA actualizat': handle_eta_actualizat,
    'Stoc Curtici': handle_stoc_curtici,
    'Status Dispo': handle_status_dispo,
}


def get_handler(code: str) -> Optional[RuleHandler]:
    """The handler registered for this trigger_code, or None if there is no
    rule for it — intake.py treats None as `result: "ignored"`."""
    return RULES.get(code)
