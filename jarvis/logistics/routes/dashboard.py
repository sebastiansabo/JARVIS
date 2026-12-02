"""Azi (today) dashboard route — the browser-facing Parc landing-page
aggregate API.

Same surface as routes/vehicles.py and routes/tasks.py (NOT jarvis-alpha's
server-to-server intake feed in routes/intake.py) — gated by
`@login_required`, with the acting company resolved from `current_user` via
the shared `_user_company_id()` helper (imported from vehicles.py — see that
module's docstring for the Phase-1 scope this rides on).

No SQL here (per repo convention) — every query goes through
`DashboardRepository.today`. Exception mapping mirrors routes/vehicles.py's
documented convention:
  ValueError      -> 400
  anything else   -> 500 (logged)
"""
import logging
from datetime import date

from flask import jsonify
from flask_login import login_required

from logistics import logistics_bp
from logistics.repositories.dashboard_repository import DashboardRepository
from .vehicles import _user_company_id, logistics_required

logger = logging.getLogger('jarvis.logistics')

_dashboard_repo = DashboardRepository()


@logistics_bp.route('/api/logistics/today', methods=['GET'])
@login_required
@logistics_required
def get_today():
    """Azi dashboard aggregate — stat cards + agenda + situația parcului for
    the caller's own company (see _user_company_id), as of the server's
    current date.

    company_id is never a query param here — it's always the caller's own
    company, so a request can't read another tenant's dashboard by passing
    a different id.
    """
    company_id = _user_company_id()
    try:
        snapshot = _dashboard_repo.today(company_id, date.today())
        return jsonify(snapshot), 200
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        logger.error(
            'Azi dashboard query failed (company_id=%r): %s',
            company_id, e, exc_info=True,
        )
        return jsonify({'error': 'Internal error'}), 500
