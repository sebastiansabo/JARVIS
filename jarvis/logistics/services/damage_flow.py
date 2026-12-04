"""CMR damage flow (Task 4, R7/R8/R9): when a car is received 'Cu daună',
spin up the two follow-up tasks — the importer-claim file (Logistică) and the
repair (Service) — and notify the sales advisor (or the Dispo group when no
advisor is linked). No SQL here; all DB access is through the Task 1
repositories. Task creation runs on the reception transaction's shared cursor
(moves._confirm_reception); the notification is a post-commit side effect.
"""
import logging
from typing import Any, Dict

from logistics.flow_steps import FLOW_DAMAGE_CLAIM, FLOW_DAMAGE_REPAIR
from logistics.repositories.task_repository import TaskRepository
from logistics.services import notifications

logger = logging.getLogger('jarvis.logistics')

# Task shape for the two CMR-damage follow-ups. type stays within the existing
# logistics_tasks.type set (Documente / Programare); the flow_step identifies
# the step and drives the Service-only repair-close gate.
_CLAIM_TASK = {'type': 'Documente', 'assignee': 'Logistică',
               'action': 'Trimite dosarul de daună la importator', 'flow_step': FLOW_DAMAGE_CLAIM}
_REPAIR_TASK = {'type': 'Programare', 'assignee': 'Service',
                'action': 'Reparație daună CMR', 'flow_step': FLOW_DAMAGE_REPAIR}


def create_cmr_damage_tasks(vehicle: Dict[str, Any], cursor) -> None:
    """Create the damage_claim (Logistică) and damage_repair (Service) tasks
    for a damaged reception, on the shared reception cursor. Idempotent at the
    caller's level — only called once, from _confirm_reception when has_damage."""
    task_repo = TaskRepository()
    for spec in (_CLAIM_TASK, _REPAIR_TASK):
        task_repo.create_task({
            'vehicle_id': vehicle['id'],
            'action': spec['action'],
            'type': spec['type'],
            'assignee': spec['assignee'],
            'flow_step': spec['flow_step'],
            'company_id': vehicle.get('company_id'),
        }, cursor=cursor)


def notify_cmr_damage(vehicle: Dict[str, Any]) -> None:
    """Tell the sales advisor for the VIN that a CMR damage was recorded so
    they can talk to the client and possibly postpone (R7). When no advisor is
    linked, fall back to the Dispo group and log that no seller was linked."""
    order_ref = vehicle.get('order_ref')
    vin = vehicle.get('vin')
    title = 'Daună CMR la recepție'
    message = f'Mașina {order_ref or vin or ""} a fost recepționată cu daună CMR.'

    sales_user_id = vehicle.get('sales_user_id')
    if sales_user_id:
        notifications.notify_user(sales_user_id, title, message=message)
        return

    logger.info('CMR damage on vehicle %s has no linked sales advisor — notifying Dispo group',
                vehicle.get('id'))
    notifications.notify_group(vehicle.get('company_id'), 'Dispo', title=title, message=message)
