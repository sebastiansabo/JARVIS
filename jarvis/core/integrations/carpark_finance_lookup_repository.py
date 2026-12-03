"""Read-only CarPark per-car finance lookup for first-party integrations.

Resolves, for a batch of VINs, each vehicle's identity + sale fields + the inputs
net_buy needs, plus operational cost and revenue totals grouped by type (summed to
EUR via the canonical carpark.money rule). VIN is the UNIQUE external key; matching
is case-insensitive on the stored upper-case VIN, soft-deleted vehicles excluded.
"""
from core.base_repository import BaseRepository
from carpark.money import COST_EUR_SQL, REVENUE_EUR_SQL


class CarparkFinanceLookupRepository(BaseRepository):
    """Batch VIN → vehicle rows + per-type cost/revenue EUR totals. Read-only."""

    def by_vins(self, vins: list) -> list:
        """Vehicle rows for the (trimmed, upper-cased) VINs. Carries the sale fields
        and the acquisition columns net_buy() consumes."""
        keys = sorted({v.strip().upper() for v in vins if v and v.strip()})
        if not keys:
            return []
        return self.query_all(
            """
            SELECT id, vin, nr_stoc, company_id, sale_price, sale_date, sale_type,
                   acquisition_currency, acquisition_price, acquisition_exchange_rate,
                   purchase_price_net, purchase_vat_rate
            FROM carpark_vehicles
            WHERE UPPER(vin) = ANY(%s) AND deleted_at IS NULL
            """,
            (keys,),
        ) or []

    def cost_totals_by_type(self, vehicle_ids: list) -> list:
        """Rows {vehicle_id, cost_type, total_eur} for the given vehicles."""
        if not vehicle_ids:
            return []
        return self.query_all(
            f"""
            SELECT vehicle_id, cost_type, SUM({COST_EUR_SQL}) AS total_eur
            FROM carpark_vehicle_costs
            WHERE vehicle_id = ANY(%s)
            GROUP BY vehicle_id, cost_type
            """,
            (list(vehicle_ids),),
        ) or []

    def revenue_totals_by_type(self, vehicle_ids: list) -> list:
        """Rows {vehicle_id, revenue_type, total_eur} for the given vehicles."""
        if not vehicle_ids:
            return []
        return self.query_all(
            f"""
            SELECT vehicle_id, revenue_type, SUM({REVENUE_EUR_SQL}) AS total_eur
            FROM carpark_vehicle_revenues
            WHERE vehicle_id = ANY(%s)
            GROUP BY vehicle_id, revenue_type
            """,
            (list(vehicle_ids),),
        ) or []
