"""Daily logistics document-expiry alert.

`find_expiring_documents` + `build_alert_html` are pure (unit-tested);
`send_expiry_alerts` is the scheduler entry point — best-effort, it never raises
into the scheduler. Recipients come from `LOGISTICS_ALERT_RECIPIENTS` (comma-
separated); unset → no-op.
"""
import logging
import os
from html import escape
from typing import Any, Dict, List

from logistics.repositories.document_repository import LogisticsDocumentRepository
from core.notifications.repositories.notification_repository import NotificationRepository

logger = logging.getLogger('jarvis.logistics')

_WARN_DAYS = 30

# Notification-settings key (Settings → Notificări) holding the comma-separated
# alert recipients. The DB setting is primary so an admin can manage it in-app;
# the LOGISTICS_ALERT_RECIPIENTS env var is a fallback.
_RECIPIENTS_SETTING_KEY = 'logistics_alert_recipients'


def find_expiring_documents(warn_days: int = _WARN_DAYS) -> Dict[int, List[Dict[str, Any]]]:
    """Expiring/expired logistics documents grouped by company_id."""
    groups: Dict[int, List[Dict[str, Any]]] = {}
    for row in LogisticsDocumentRepository().list_expiring(warn_days):
        groups.setdefault(row['company_id'], []).append(row)
    return groups


def build_alert_html(docs: List[Dict[str, Any]]) -> str:
    """One company's expiring documents as an HTML table (values escaped)."""
    def cell(v: Any) -> str:
        return escape(str(v if v is not None else ''))

    rows = ''.join(
        f'<tr><td>{cell(d.get("order_ref"))}</td><td>{cell(d.get("model"))}</td>'
        f'<td>{cell(d.get("document_type"))}</td><td>{cell(d.get("title"))}</td>'
        f'<td>{cell(d.get("expires_on"))}</td></tr>'
        for d in docs
    )
    return (
        '<p>Documente de logistică care expiră sau au expirat:</p>'
        "<table border='1' cellpadding='6' cellspacing='0'>"
        '<tr><th>Comandă</th><th>Model</th><th>Tip</th><th>Titlu</th><th>Expiră</th></tr>'
        f'{rows}</table>'
    )


def _resolve_recipients() -> List[str]:
    """Alert recipients — the `logistics_alert_recipients` notification setting
    (managed in Settings → Notificări) first, else the LOGISTICS_ALERT_RECIPIENTS
    env var. Comma-separated; blanks dropped."""
    raw = ''
    try:
        raw = (NotificationRepository().get_settings() or {}).get(_RECIPIENTS_SETTING_KEY) or ''
    except Exception:
        logger.warning('Could not read logistics_alert_recipients setting', exc_info=True)
    if not raw:
        raw = os.environ.get('LOGISTICS_ALERT_RECIPIENTS', '')
    return [r.strip() for r in raw.split(',') if r.strip()]


def send_expiry_alerts(warn_days: int = _WARN_DAYS) -> int:
    """Daily job: email each company its expiring documents. Returns the number
    of companies notified. Never raises — a mail failure is logged."""
    recipients = _resolve_recipients()
    if not recipients:
        logger.info('No logistics alert recipients configured — skipping expiry alert')
        return 0
    notified = 0
    for company_id, docs in find_expiring_documents(warn_days).items():
        try:
            from core.services.notification_service import send_email
            html = build_alert_html(docs)
            subject = f'Documente logistică care expiră ({len(docs)})'
            for to in recipients:
                send_email(to, subject, html)
            notified += 1
        except Exception:
            logger.error('Logistics expiry alert failed for company %s', company_id, exc_info=True)
    return notified
