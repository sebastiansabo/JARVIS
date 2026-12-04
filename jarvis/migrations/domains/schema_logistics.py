"""JARVIS Parc (Logistics / Yard-Ops) schema — Task 1 of the spine plan.

See docs/superpowers/specs/2026-11-27-jarvis-parc-design.md §3 "Core domain
model" for the field list and enumerations this mirrors.

Tables (creation order respects FK dependencies):
  logistics_locations       — physical yard locations (name, code)
  logistics_positions       — bays within a location (A-01, Rampă 1, Atelier…)
  logistics_vehicles        — the stock register (order_ref = identity)
  logistics_intake_events   — raw jarvis-alpha event log (idempotency/ordering)
  logistics_tasks           — Kanban cards (one per unit of work on a car)
  logistics_vehicle_history — audit trail (every state change)
  logistics_mapping_rules   — event -> action rules (Reguli Dispo)
  logistics_checklists      — Setări → Checklist, one row per destinatie
  logistics_care_programs   — Setări → Programe de îngrijire

Every table carries `company_id` (independent module, shared Postgres,
company_id-scoped per §5 of the design spec). `CREATE TABLE IF NOT EXISTS`
throughout — safe to re-run on every app boot (database.init_db()).
"""


def create_schema_logistics(conn, cursor):
    """Create all JARVIS Parc (logistics) module tables and indexes."""

    # ── Locations (must exist before vehicles/positions FK) ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_locations (
            id SERIAL PRIMARY KEY,
            name VARCHAR(200) NOT NULL,
            code VARCHAR(20) NOT NULL UNIQUE,
            company_id INTEGER,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # ── Positions (bays within a location: A-01, Rampă 1, Atelier…) ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_positions (
            id SERIAL PRIMARY KEY,
            location_id INTEGER NOT NULL REFERENCES logistics_locations(id) ON DELETE CASCADE,
            code VARCHAR(30) NOT NULL,
            company_id INTEGER,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (location_id, code)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lpos_location ON logistics_positions(location_id)')

    # ── Vehicles: the stock register. order_ref (AW-####) is identity — the
    # dedup key the intake pipeline (Task 2) matches "same order delivered
    # twice" against. ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_vehicles (
            id SERIAL PRIMARY KEY,

            order_ref VARCHAR(50) NOT NULL UNIQUE,
            vin VARCHAR(17),
            model VARCHAR(200),
            plate VARCHAR(20),
            destinatie VARCHAR(20),

            location_id INTEGER REFERENCES logistics_locations(id),
            position_id INTEGER REFERENCES logistics_positions(id),

            etapa_parc VARCHAR(20) NOT NULL DEFAULT 'În tranzit',
            predare VARCHAR(30) NOT NULL DEFAULT 'În așteptare',

            eta TIMESTAMP,
            arrived_at TIMESTAMP,

            -- Fields a human has confirmed (bay, VIN, keys, condition…) at
            -- Recepție — authoritative over the feed per §2 acceptance test 3:
            -- a later *older* intake event must not overwrite these.
            confirmed_fields JSONB NOT NULL DEFAULT '{}',

            -- Monotonic event timestamp/sequence of the last intake event
            -- applied to this vehicle — the stale-event ordering guard.
            last_event_ts BIGINT,

            -- Per-car completion of the destination checklist: the set of
            -- ticked item labels. The checklist template itself (and its own
            -- `done` default) lives per company+destinatie in Setări.
            checklist_done JSONB NOT NULL DEFAULT '[]',

            company_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute("ALTER TABLE logistics_vehicles ADD COLUMN IF NOT EXISTS checklist_done JSONB NOT NULL DEFAULT '[]'")
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lveh_company ON logistics_vehicles(company_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lveh_etapa ON logistics_vehicles(etapa_parc)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lveh_location ON logistics_vehicles(location_id)')
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_lveh_vin ON logistics_vehicles(vin) WHERE vin IS NOT NULL")

    # ── Intake events: the raw jarvis-alpha event log. Not FK'd to a vehicle
    # (an event for an order that doesn't have a vehicle row yet is still
    # logged) — matched back to a vehicle by order_ref at processing time
    # (Task 2). ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_intake_events (
            id SERIAL PRIMARY KEY,
            order_ref VARCHAR(50) NOT NULL,
            code VARCHAR(100) NOT NULL,
            payload JSONB NOT NULL DEFAULT '{}',
            event_ts BIGINT NOT NULL,
            received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            result VARCHAR(20),
            company_id INTEGER
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lie_order_ref ON logistics_intake_events(order_ref)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lie_event_ts ON logistics_intake_events(event_ts)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lie_code ON logistics_intake_events(code)')

    # ── Tasks: Kanban cards, one per unit of work on a car. ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_tasks (
            id SERIAL PRIMARY KEY,
            vehicle_id INTEGER NOT NULL REFERENCES logistics_vehicles(id) ON DELETE CASCADE,

            action TEXT NOT NULL,
            type VARCHAR(20) NOT NULL,

            location_id INTEGER REFERENCES logistics_locations(id),
            position_id INTEGER REFERENCES logistics_positions(id),

            assignee VARCHAR(100),
            due_at TIMESTAMP,
            status VARCHAR(20) NOT NULL DEFAULT 'De făcut',

            -- Move-gate fields (→ Blocat requires both; §4.2)
            block_reason TEXT,
            block_next_action TEXT,

            -- Move-gate field (Îngrijire/battery checks before Finalizat; §4.2)
            measured_result JSONB,

            -- The intake event that created/last touched this task, if any
            -- (so an ETA-update event can be traced back to the task it moved).
            source_event_id INTEGER REFERENCES logistics_intake_events(id) ON DELETE SET NULL,

            -- Recurring-task cadence: NULL = one-time; N = repeats every N days
            -- (completing a recurrent task rolls the next occurrence forward).
            recurrence_days INTEGER,

            company_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_ltask_vehicle ON logistics_tasks(vehicle_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_ltask_status ON logistics_tasks(status)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_ltask_type ON logistics_tasks(type)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_ltask_company ON logistics_tasks(company_id)')
    # recurring-task cadence (added after launch)
    cursor.execute('ALTER TABLE logistics_tasks ADD COLUMN IF NOT EXISTS recurrence_days INTEGER')

    # ── Vehicle history: audit trail, one row per state change. ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_vehicle_history (
            id SERIAL PRIMARY KEY,
            vehicle_id INTEGER NOT NULL REFERENCES logistics_vehicles(id) ON DELETE CASCADE,
            event_type VARCHAR(50) NOT NULL,
            old_value JSONB,
            new_value JSONB,
            actor VARCHAR(100),
            company_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lvh_vehicle ON logistics_vehicle_history(vehicle_id)')

    # ── Mapping rules: event -> action rules (Setări → Reguli / "Reguli
    # Dispo"), versioned (rev) with a Simulare/Activ mode. ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_mapping_rules (
            id SERIAL PRIMARY KEY,
            name VARCHAR(120),
            trigger_code VARCHAR(100) NOT NULL,
            actions JSONB NOT NULL DEFAULT '{}',
            rev INTEGER NOT NULL DEFAULT 1,
            mode VARCHAR(20) NOT NULL DEFAULT 'Simulare',
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            company_id INTEGER,
            created_by INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    # `name` (human-readable label, e.g. "Transport către parc") was added
    # after the table's first release on this branch -- idempotent ALTER
    # so an already-created table (local/staging) picks it up too.
    cursor.execute('ALTER TABLE logistics_mapping_rules ADD COLUMN IF NOT EXISTS name VARCHAR(120)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lmr_trigger ON logistics_mapping_rules(trigger_code)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lmr_active ON logistics_mapping_rules(is_active, mode)')

    # ── Checklists: Setări → Checklist, one row per (company, destinatie) —
    # the UNIQUE constraint is also the upsert key ChecklistRepository.
    # upsert_for_destinatie() targets via ON CONFLICT. ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_checklists (
            id SERIAL PRIMARY KEY,
            company_id INTEGER,
            destinatie VARCHAR(24) NOT NULL,
            items JSONB NOT NULL DEFAULT '[]',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (company_id, destinatie)
        )
    ''')

    # ── Care programs: Setări → Programe de îngrijire (periodic maintenance
    # routines; approval_state mirrors the Reguli Dispo Simulare/Activ-style
    # workflow -- new programs default to pending approval). ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_care_programs (
            id SERIAL PRIMARY KEY,
            company_id INTEGER,
            name VARCHAR(120) NOT NULL,
            interval_days INTEGER,
            unit VARCHAR(16),
            requires_measured_result BOOLEAN NOT NULL DEFAULT TRUE,
            approval_state VARCHAR(32) NOT NULL DEFAULT 'Așteaptă aprobare',
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lcp_company ON logistics_care_programs(company_id)')

    # ── Logistics-own cost lines (Fișa → Costuri "Adaugă cost"). Shown next to
    # the read-only CarPark costs matched by VIN. Add + delete only; rows carry
    # their own company_id (writes are strictly own-company). ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_vehicle_costs (
            id SERIAL PRIMARY KEY,
            vehicle_id INTEGER NOT NULL REFERENCES logistics_vehicles(id) ON DELETE CASCADE,
            company_id INTEGER,
            cost_type VARCHAR(40) NOT NULL,
            description TEXT,
            amount NUMERIC(12,2) NOT NULL DEFAULT 0,
            currency VARCHAR(3) NOT NULL DEFAULT 'RON',
            incurred_on DATE,
            created_by INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lvcost_vehicle ON logistics_vehicle_costs(vehicle_id)')

    # ── Logistics-own documents (Fișa → Documente "Încarcă document"). File in
    # Spaces (file_url = key) or an external link; shown next to the read-only
    # CarPark documents matched by VIN. Add + delete only; own company_id. ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_vehicle_documents (
            id SERIAL PRIMARY KEY,
            vehicle_id INTEGER NOT NULL REFERENCES logistics_vehicles(id) ON DELETE CASCADE,
            company_id INTEGER,
            document_type VARCHAR(50) NOT NULL,
            title VARCHAR(300),
            file_url TEXT,
            mime_type VARCHAR(100),
            file_size INTEGER,
            uploaded_by INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lvdoc_vehicle ON logistics_vehicle_documents(vehicle_id)')
    # Optional expiry date (ITP/RCA/rovinietă…) — drives the Fișă badge, the
    # register doc-alert column, and the daily expiry email.
    cursor.execute('ALTER TABLE logistics_vehicle_documents ADD COLUMN IF NOT EXISTS expires_on DATE')

    # ── Logistics-own photo gallery (Fișă → Poze "Adaugă poză"). url = Spaces
    # key (presigned for display). Own company_id (writes own-company). ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_vehicle_photos (
            id SERIAL PRIMARY KEY,
            vehicle_id INTEGER NOT NULL REFERENCES logistics_vehicles(id) ON DELETE CASCADE,
            company_id INTEGER,
            url TEXT NOT NULL,
            caption TEXT,
            file_size INTEGER,
            uploaded_by INTEGER,
            is_cover BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lvphoto_vehicle ON logistics_vehicle_photos(vehicle_id)')
    # the user-chosen cover photo for the Fișă/Dash card (added after launch)
    cursor.execute('ALTER TABLE logistics_vehicle_photos ADD COLUMN IF NOT EXISTS is_cover BOOLEAN NOT NULL DEFAULT FALSE')

    # ── Logistics-own damage records (Fișă → Daune "Adaugă daună"). Structured:
    # zone + description + severity + an optional photo (Spaces key). ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_vehicle_damages (
            id SERIAL PRIMARY KEY,
            vehicle_id INTEGER NOT NULL REFERENCES logistics_vehicles(id) ON DELETE CASCADE,
            company_id INTEGER,
            zone VARCHAR(120),
            description TEXT,
            severity VARCHAR(16),
            photo_url TEXT,
            created_by INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lvdamage_vehicle ON logistics_vehicle_damages(vehicle_id)')

    # ── Permission column on roles table: can_access_logistics ──
    # Mirrors carpark's `roles` column pattern (schema_carpark.py) EXACTLY.
    # CRITICAL no-lockout requirement: the Parc module is Service/CarPark-
    # adjacent and used by the same team, so defaults to the SAME value as
    # can_access_carpark for every existing role -- a role that already has
    # CarPark access gets Logistics access automatically, with no separate
    # Setări → Roluri control surface yet (Phase-2; see routes/vehicles.py's
    # module docstring). Runs on every boot: ADD COLUMN is idempotent, and
    # the UPDATE unconditionally re-syncs can_access_logistics from
    # can_access_carpark's current value (not just a one-time TRUE flip), so
    # a later change to a role's carpark access also carries over. This runs
    # AFTER create_schema_carpark (see init_schema.py's call order), so
    # can_access_carpark already has its fully-resolved value (including the
    # v2-permissions-based backfill) by the time this UPDATE runs.
    cursor.execute('ALTER TABLE roles ADD COLUMN IF NOT EXISTS can_access_logistics BOOLEAN DEFAULT FALSE')
    cursor.execute('UPDATE roles SET can_access_logistics = can_access_carpark')

    # ════════════════════════════════════════════════════════════════════
    # Flux 01 — Mașină nouă / Client direct (reception → damage lifecycle →
    # delivery preparation). See docs/superpowers/plans/2026-12-04-jarvis-
    # parc-flux-01-masina-noua-client-direct.md. All additive and idempotent
    # (ADD COLUMN / CREATE TABLE IF NOT EXISTS) — never drops or renames.
    # ════════════════════════════════════════════════════════════════════

    # ── logistics_vehicles: sales advisor (from the Dispo feed), stock type,
    # client, VIN-association state, signed CMR document, inspection checklist
    # completion (one entry per template item, each ticked). ──
    cursor.execute('ALTER TABLE logistics_vehicles ADD COLUMN IF NOT EXISTS sales_user_id INTEGER')
    cursor.execute('ALTER TABLE logistics_vehicles ADD COLUMN IF NOT EXISTS sales_advisor_name VARCHAR(200)')
    cursor.execute('ALTER TABLE logistics_vehicles ADD COLUMN IF NOT EXISTS tip_stoc VARCHAR(30)')
    cursor.execute('ALTER TABLE logistics_vehicles ADD COLUMN IF NOT EXISTS client_name VARCHAR(200)')
    # association_status: 'Asociat' (matched to a Dispo order) or 'În
    # clarificare' (received on VIN+CMR before Dispo confirmed the position).
    cursor.execute(
        "ALTER TABLE logistics_vehicles ADD COLUMN IF NOT EXISTS "
        "association_status VARCHAR(20) NOT NULL DEFAULT 'Asociat'"
    )
    cursor.execute('ALTER TABLE logistics_vehicles ADD COLUMN IF NOT EXISTS received_cmr_document_id INTEGER')
    cursor.execute(
        "ALTER TABLE logistics_vehicles ADD COLUMN IF NOT EXISTS "
        "reception_checklist JSONB NOT NULL DEFAULT '[]'"
    )

    # ── logistics_tasks: flow-step identity + dependency (for the delivery
    # preparation step gate) + per-task ETA (missing-car follow-up, tech-check
    # re-verification). flow_step indexed (readiness/dependency lookups). ──
    cursor.execute('ALTER TABLE logistics_tasks ADD COLUMN IF NOT EXISTS flow_step VARCHAR(40)')
    cursor.execute('ALTER TABLE logistics_tasks ADD COLUMN IF NOT EXISTS depends_on_step VARCHAR(40)')
    cursor.execute('ALTER TABLE logistics_tasks ADD COLUMN IF NOT EXISTS eta TIMESTAMP')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_ltask_flow_step ON logistics_tasks(flow_step)')

    # ── logistics_vehicle_damages: CMR-vs-other source, repair lifecycle, and
    # importer claim tracking. source default 'Altă daună' so existing Fișă
    # damage rows stay non-CMR. ──
    cursor.execute(
        "ALTER TABLE logistics_vehicle_damages ADD COLUMN IF NOT EXISTS "
        "source VARCHAR(20) NOT NULL DEFAULT 'Altă daună'"
    )
    cursor.execute('ALTER TABLE logistics_vehicle_damages ADD COLUMN IF NOT EXISTS repair_status VARCHAR(20)')
    cursor.execute('ALTER TABLE logistics_vehicle_damages ADD COLUMN IF NOT EXISTS repair_closed_by INTEGER')
    cursor.execute('ALTER TABLE logistics_vehicle_damages ADD COLUMN IF NOT EXISTS repair_closed_at TIMESTAMP')
    cursor.execute('ALTER TABLE logistics_vehicle_damages ADD COLUMN IF NOT EXISTS claim_status VARCHAR(30)')
    cursor.execute('ALTER TABLE logistics_vehicle_damages ADD COLUMN IF NOT EXISTS claim_sent_at TIMESTAMP')
    cursor.execute('ALTER TABLE logistics_vehicle_damages ADD COLUMN IF NOT EXISTS claim_notes TEXT')

    # ── logistics_vehicle_photos: optional link to a damage record (overview +
    # detail photos for a CMR damage). ON DELETE SET NULL — deleting a damage
    # keeps the photos in the gallery, just unlinked. ──
    cursor.execute(
        'ALTER TABLE logistics_vehicle_photos ADD COLUMN IF NOT EXISTS '
        'damage_id INTEGER REFERENCES logistics_vehicle_damages(id) ON DELETE SET NULL'
    )

    # ── roles.can_request_delivery: the Sales delivery-surface permission
    # (D7). Off by default. NO auto-sync from any other flag — unlike
    # can_access_logistics above, this is an independent, opt-in grant. ──
    cursor.execute('ALTER TABLE roles ADD COLUMN IF NOT EXISTS can_request_delivery BOOLEAN DEFAULT FALSE')

    # ── logistics_group_members: the four role-groups (Dispo, Logistică,
    # Vânzări, Service) that drive notifications and who may close which step
    # (D6). JARVIS has roles but no user-group table, so Parc owns this one.
    # Unique per (company, group, user). ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_group_members (
            id SERIAL PRIMARY KEY,
            company_id INTEGER,
            group_name VARCHAR(20) NOT NULL,
            user_id INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (company_id, group_name, user_id)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lgm_company_group ON logistics_group_members(company_id, group_name)')

    # ── logistics_dispo_stock: mirror of Dispo rows still shown in the Curtici
    # stock, used ONLY for the yard VIN lookup (Task 3). Not a vehicle, not a
    # task — just enough to pre-fill an unmatched reception. Unique per
    # (company, vin). ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_dispo_stock (
            id SERIAL PRIMARY KEY,
            company_id INTEGER,
            vin VARCHAR(17) NOT NULL,
            order_ref VARCHAR(50),
            model VARCHAR(200),
            dispo_status VARCHAR(50),
            sales_advisor_name VARCHAR(200),
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (company_id, vin)
        )
    ''')

    # ── logistics_delivery_requests: Sales' request to prepare a car for
    # handover (Task 7). One active request per vehicle. short_notice flags a
    # sub-2-day request (warning only). provisional = stored but no prep tasks
    # yet (an open repair blocks). plates date is read from warranty_start_date
    # (no separate plates date — Task 8). ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_delivery_requests (
            id SERIAL PRIMARY KEY,
            vehicle_id INTEGER NOT NULL REFERENCES logistics_vehicles(id) ON DELETE CASCADE,
            company_id INTEGER,
            requested_by INTEGER,
            sales_user_id INTEGER,
            delivery_date DATE,
            short_notice BOOLEAN NOT NULL DEFAULT FALSE,
            provisional BOOLEAN NOT NULL DEFAULT FALSE,
            status VARCHAR(20) NOT NULL DEFAULT 'Solicitată',
            warranty_start_date DATE,
            plates_status VARCHAR(20),
            fiscal_cert_document_id INTEGER,
            insurance_document_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_ldr_vehicle ON logistics_delivery_requests(vehicle_id)')

    # ── logistics_delivery_accessories: the ordered-accessories list Sales
    # sends; Logistics checks each in the car (Task 8). status one of
    # Comandat / Accesoriu nepregătit / În mașină. ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_delivery_accessories (
            id SERIAL PRIMARY KEY,
            request_id INTEGER REFERENCES logistics_delivery_requests(id) ON DELETE CASCADE,
            vehicle_id INTEGER NOT NULL REFERENCES logistics_vehicles(id) ON DELETE CASCADE,
            company_id INTEGER,
            name VARCHAR(200) NOT NULL,
            status VARCHAR(30) NOT NULL DEFAULT 'Comandat',
            eta TIMESTAMP,
            checked_by INTEGER,
            checked_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lda_vehicle ON logistics_delivery_accessories(vehicle_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_lda_request ON logistics_delivery_accessories(request_id)')

    # ── logistics_outbound_events: facts Parc exposes for jarvis-alpha to pull
    # (Task 5) — e.g. 'Livrat dealer' after reception. jarvis-alpha is the only
    # writer of the Dispo table; it polls this and acks (delivered_at set on
    # ack). ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_outbound_events (
            id SERIAL PRIMARY KEY,
            order_ref VARCHAR(50),
            vin VARCHAR(17),
            code VARCHAR(50) NOT NULL,
            payload JSONB NOT NULL DEFAULT '{}',
            company_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            delivered_at TIMESTAMP
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_loe_company_id ON logistics_outbound_events(company_id, id)')

    # ── Task 5c (D1): configurable Dispo-status inbound. NO Dispo status string
    # is hardcoded in Parc — jarvis-alpha publishes its status catalog here, and
    # Setări maps statuses to the three roles (intrare_flux / stoc_curtici /
    # livrat_dealer). The `Status Dispo` intake rule resolves the role from the
    # map. ──
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_dispo_statuses (
            id SERIAL PRIMARY KEY,
            company_id INTEGER,
            status VARCHAR(100) NOT NULL,
            position INTEGER,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (company_id, status)
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logistics_dispo_status_map (
            id SERIAL PRIMARY KEY,
            company_id INTEGER,
            role VARCHAR(30) NOT NULL,
            status VARCHAR(100) NOT NULL,
            updated_by INTEGER,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (company_id, role, status)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_ldsm_company_status ON logistics_dispo_status_map(company_id, status)')

    conn.commit()
