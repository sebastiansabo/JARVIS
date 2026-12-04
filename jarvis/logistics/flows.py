"""Per-destination preparation flows (plan §4). Flux 01 is the `Intern` entry.
Flux 02/03 (Export, Expunere, AAP, …) are added here as more entries — NOT as
new branching code. There is NO Flux 01 step list anywhere else: delivery task
creation and readiness both read this registry.

`FLOWS[destinatie]`:
  - `steps`: ordered (flow_step, assignee, action, depends_on_step) prep tasks.
  - `accessories_step`: the extra step created only when the car has accessories.
  - `blocker_kinds`: the readiness blockers this flow evaluates. `reparatie` is
    implicit for EVERY flow (a CMR repair always blocks), so it isn't listed.
  - `needs_delivery_request`: whether a Sales delivery request drives prep.

A destination with no entry here can never become ready: readiness reports
`flux_nedefinit` and delivery creates no prep tasks.
"""
from typing import Any, Dict, Optional

from logistics.flow_steps import (
    BLOCKER_ACCESORIU, BLOCKER_COSMETICA, BLOCKER_FARA_SOLICITARE, BLOCKER_NUMERE, BLOCKER_TEHNIC,
    FLOW_ACCESSORIES_CHECK, FLOW_COSMETIC, FLOW_PLATES, FLOW_TECH_CHECK,
)

FLOWS: Dict[str, Dict[str, Any]] = {
    # Flux 01 — new car for a direct client.
    'Intern': {
        'steps': [
            (FLOW_TECH_CHECK, 'Service', 'Verificare tehnică de predare', None),
            (FLOW_COSMETIC, 'Logistică', 'Cosmetică: spălare, curățare, polish', FLOW_TECH_CHECK),
            (FLOW_PLATES, 'Logistică', 'Pregătire numere de înmatriculare', None),
        ],
        'accessories_step': (FLOW_ACCESSORIES_CHECK, 'Logistică', 'Verificare accesorii comandate', None),
        'blocker_kinds': [BLOCKER_TEHNIC, BLOCKER_COSMETICA, BLOCKER_NUMERE, BLOCKER_ACCESORIU,
                          BLOCKER_FARA_SOLICITARE],
        'needs_delivery_request': True,
    },
}


def get_flow(destinatie: Optional[str]) -> Optional[Dict[str, Any]]:
    """The flow registry entry for a destination, or None when undefined."""
    if not destinatie:
        return None
    return FLOWS.get(destinatie)
