"""Flux 01 flow-step names and readiness blocker kinds, defined ONCE (plan
Sequencing) so Flux 02/03 reuse the same strings rather than scattering them.
Mirrored in frontend/src/api/logistics.ts where the UI renders them.

- flow_step values live on logistics_tasks.flow_step (Task 1).
- blocker kinds are the `kind` field of readiness.evaluate()'s blockers
  (Task 6); each maps to the flow step / fact that clears it.
"""

# ── Task flow steps ──
FLOW_DAMAGE_CLAIM = 'damage_claim'        # send the damage file to the importer (Logistică)
FLOW_DAMAGE_REPAIR = 'damage_repair'      # repair the CMR damage (Service)
FLOW_TECH_CHECK = 'tech_check'            # technical delivery check (Service)
FLOW_COSMETIC = 'cosmetic'                # wash/clean/polish (Logistică), after tech_check
FLOW_PLATES = 'plates'                    # number plates ready (Logistică)
FLOW_ACCESSORIES_CHECK = 'accessories_check'  # ordered accessories present (Logistică)

# ── Readiness blocker kinds (Task 6) ──
BLOCKER_REPARATIE = 'reparatie'           # an open CMR repair
BLOCKER_TEHNIC = 'tehnic'                 # technical check not passed
BLOCKER_COSMETICA = 'cosmetica'           # cosmetics not complete
BLOCKER_NUMERE = 'numere'                 # plates/warranty/documents missing
BLOCKER_ACCESORIU = 'accesoriu'           # an ordered accessory not in the car
BLOCKER_FARA_SOLICITARE = 'fara_solicitare'  # no delivery request yet
BLOCKER_FLUX_NEDEFINIT = 'flux_nedefinit'  # the car's destination has no flow registry entry
