"""logistics_vehicle_photos CRUD — the Fișă photo gallery (logistics-own)."""
from typing import Any, Dict, List, Optional

from core.base_repository import BaseRepository

PHOTO_FIELDS = {'vehicle_id', 'company_id', 'url', 'caption', 'file_size', 'uploaded_by',
                # Flux 01: optional link to a damage record (CMR overview/detail photos)
                'damage_id'}


class PhotoRepository(BaseRepository):
    def create(self, data: Dict[str, Any]) -> Dict[str, Any]:
        safe = {k: v for k, v in data.items() if k in PHOTO_FIELDS}
        if not safe.get('url'):
            raise ValueError('url is required')
        if safe.get('vehicle_id') is None:
            raise ValueError('vehicle_id is required')
        columns = list(safe.keys())
        placeholders = ', '.join(['%s'] * len(columns))
        sql = (
            f"INSERT INTO logistics_vehicle_photos ({', '.join(columns)}) "
            f"VALUES ({placeholders}) RETURNING *"
        )
        return self.execute(sql, tuple(safe[c] for c in columns), returning=True)

    def list_by_vehicle(self, vehicle_id: int) -> List[Dict[str, Any]]:
        return self.query_all(
            'SELECT * FROM logistics_vehicle_photos WHERE vehicle_id = %s ORDER BY created_at DESC',
            (vehicle_id,),
        )

    def get_by_id(self, photo_id: int) -> Optional[Dict[str, Any]]:
        return self.query_one('SELECT * FROM logistics_vehicle_photos WHERE id = %s', (photo_id,))

    def delete(self, photo_id: int) -> int:
        return self.execute('DELETE FROM logistics_vehicle_photos WHERE id = %s', (photo_id,))

    def set_cover(self, photo_id: int, vehicle_id: int, company_id: int) -> int:
        """Mark one photo as the vehicle's cover and clear the rest, in a single
        statement so there is never more than one cover. Own-company scoped."""
        sql = (
            'UPDATE logistics_vehicle_photos SET is_cover = (id = %s) '
            'WHERE vehicle_id = %s AND company_id = %s'
        )
        return self.execute(sql, (photo_id, vehicle_id, company_id), returning=False)
