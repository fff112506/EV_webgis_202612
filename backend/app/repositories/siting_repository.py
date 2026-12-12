import json
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

DEMAND_TABLE = "demand_hotspot_points"
EXISTING_STATION_TABLE = "cWH_POI_EV"
POI_TABLE = "cWH_POI_EV_relate"
DEFAULT_GRID_SPACING_DEGREE = 0.01


class SitingRepository:
    def __init__(self, db: Session):
        self.db = db

    def _column_exists(self, table_name: str, column_name: str) -> bool:
        return bool(
            self.db.execute(
                text(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM information_schema.columns
                        WHERE table_schema = 'public'
                          AND table_name = :table_name
                          AND column_name = :column_name
                    )
                    """
                ),
                {
                    "table_name": table_name,
                    "column_name": column_name,
                },
            ).scalar()
        )

    def ensure_tables(self) -> None:
        self.db.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS public.candidate_areas (
                    id BIGSERIAL PRIMARY KEY,
                    area_name VARCHAR(150) NOT NULL,
                    administrative_region VARCHAR(100) NOT NULL,
                    source_type VARCHAR(50) NOT NULL DEFAULT 'compatibility',
                    bounds_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                    area_geom geometry(MULTIPOLYGON, 4547) NULL,
                    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (administrative_region, source_type)
                )
                """
            )
        )
        area_geom_exists = self._column_exists("candidate_areas", "area_geom")
        if not area_geom_exists:
            self.db.execute(
                text(
                    """
                    ALTER TABLE public.candidate_areas
                    ADD COLUMN area_geom geometry(MULTIPOLYGON, 4547)
                    """
                )
            )
        self.db.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS public.candidate_site_sets (
                    id BIGSERIAL PRIMARY KEY,
                    candidate_set_name VARCHAR(150) NOT NULL,
                    candidate_area_id BIGINT NULL REFERENCES public.candidate_areas(id),
                    generation_method VARCHAR(50) NOT NULL,
                    administrative_region VARCHAR(100) NOT NULL,
                    source_type VARCHAR(50) NOT NULL DEFAULT 'compatibility',
                    parameters_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                    bounds_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                    total_count INTEGER NOT NULL DEFAULT 0,
                    valid_count INTEGER NOT NULL DEFAULT 0,
                    invalid_count INTEGER NOT NULL DEFAULT 0,
                    enabled_count INTEGER NOT NULL DEFAULT 0,
                    disabled_count INTEGER NOT NULL DEFAULT 0,
                    manual_count INTEGER NOT NULL DEFAULT 0,
                    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (candidate_area_id, generation_method, administrative_region, source_type)
                )
                """
            )
        )
        self.db.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS public.candidate_sites (
                    id BIGSERIAL PRIMARY KEY,
                    candidate_set_id BIGINT NOT NULL REFERENCES public.candidate_site_sets(id) ON DELETE CASCADE,
                    source_demand_id BIGINT NULL,
                    name VARCHAR(255) NULL,
                    source_type VARCHAR(50) NOT NULL,
                    longitude DOUBLE PRECISION NOT NULL,
                    latitude DOUBLE PRECISION NOT NULL,
                    administrative_region VARCHAR(100) NULL,
                    is_valid BOOLEAN NOT NULL DEFAULT TRUE,
                    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
                    is_manual BOOLEAN NOT NULL DEFAULT FALSE,
                    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
                    geometry JSONB NOT NULL DEFAULT '{}'::jsonb,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (candidate_set_id, source_demand_id)
                )
                """
            )
        )
        candidate_site_set_columns = {
            "total_count": "ALTER TABLE public.candidate_site_sets ADD COLUMN total_count INTEGER NOT NULL DEFAULT 0",
            "valid_count": "ALTER TABLE public.candidate_site_sets ADD COLUMN valid_count INTEGER NOT NULL DEFAULT 0",
            "invalid_count": "ALTER TABLE public.candidate_site_sets ADD COLUMN invalid_count INTEGER NOT NULL DEFAULT 0",
            "enabled_count": "ALTER TABLE public.candidate_site_sets ADD COLUMN enabled_count INTEGER NOT NULL DEFAULT 0",
            "disabled_count": "ALTER TABLE public.candidate_site_sets ADD COLUMN disabled_count INTEGER NOT NULL DEFAULT 0",
            "manual_count": "ALTER TABLE public.candidate_site_sets ADD COLUMN manual_count INTEGER NOT NULL DEFAULT 0",
        }
        for column_name, ddl in candidate_site_set_columns.items():
            if not self._column_exists("candidate_site_sets", column_name):
                self.db.execute(text(ddl))
        for ddl in [
            "CREATE INDEX IF NOT EXISTS idx_candidate_site_sets_list ON public.candidate_site_sets (is_deleted, generation_method, administrative_region, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_candidate_sites_set_status ON public.candidate_sites (candidate_set_id, is_deleted, is_valid, is_enabled, is_manual)",
        ]:
            self.db.execute(text(ddl))
        self.db.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS public.siting_schemes (
                    id BIGSERIAL PRIMARY KEY,
                    scheme_name VARCHAR(100) NOT NULL,
                    model_type VARCHAR(50) NOT NULL,
                    model_status VARCHAR(50) NOT NULL,
                    site_count INTEGER NOT NULL,
                    objective_value DOUBLE PRECISION NOT NULL DEFAULT 0,
                    runtime_seconds DOUBLE PRECISION NOT NULL DEFAULT 0,
                    parameters_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                    coverage_rate DOUBLE PRECISION NOT NULL DEFAULT 0,
                    average_distance DOUBLE PRECISION NOT NULL DEFAULT 0,
                    maximum_distance DOUBLE PRECISION NOT NULL DEFAULT 0,
                    total_cost DOUBLE PRECISION NOT NULL DEFAULT 0,
                    fairness_index DOUBLE PRECISION NULL,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
        )
        self.db.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS public.siting_scheme_sites (
                    id BIGSERIAL PRIMARY KEY,
                    scheme_id BIGINT NOT NULL REFERENCES public.siting_schemes(id) ON DELETE CASCADE,
                    site_id BIGINT NOT NULL,
                    site_name VARCHAR(255) NULL,
                    longitude DOUBLE PRECISION NOT NULL,
                    latitude DOUBLE PRECISION NOT NULL,
                    x DOUBLE PRECISION NULL,
                    y DOUBLE PRECISION NULL,
                    demand_score DOUBLE PRECISION NULL,
                    assigned_demand DOUBLE PRECISION NOT NULL DEFAULT 0,
                    service_count INTEGER NOT NULL DEFAULT 0,
                    estimated_cost DOUBLE PRECISION NOT NULL DEFAULT 0,
                    district VARCHAR(100) NULL,
                    is_new_site BOOLEAN NOT NULL DEFAULT TRUE,
                    recommendation_level VARCHAR(50) NULL,
                    geometry JSONB NOT NULL DEFAULT '{}'::jsonb
                )
                """
            )
        )
        self.db.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS public.siting_assignments (
                    id BIGSERIAL PRIMARY KEY,
                    scheme_id BIGINT NOT NULL REFERENCES public.siting_schemes(id) ON DELETE CASCADE,
                    demand_id BIGINT NOT NULL,
                    site_id BIGINT NOT NULL,
                    distance DOUBLE PRECISION NOT NULL DEFAULT 0,
                    travel_time DOUBLE PRECISION NULL,
                    demand_weight DOUBLE PRECISION NOT NULL DEFAULT 0,
                    geometry JSONB NOT NULL DEFAULT '{}'::jsonb
                )
                """
            )
        )
        self.db.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS public.siting_scheme_analysis (
                    id BIGSERIAL PRIMARY KEY,
                    scheme_id BIGINT NOT NULL UNIQUE REFERENCES public.siting_schemes(id) ON DELETE CASCADE,
                    analysis_type VARCHAR(50) NOT NULL,
                    summary_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                    map_result_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
        )
        self.db.commit()

    def initialize_candidate_generation(self) -> None:
        self._sync_compatibility_candidate_sets()
        self._sync_poi_candidate_sets()
        self._sync_buildable_candidate_areas()
        self._sync_grid_candidate_sets()
        self.refresh_all_candidate_site_set_statistics()
        self.db.commit()

    def refresh_candidate_generation(
        self,
        generation_method: str,
        administrative_region: Optional[str] = None,
    ) -> None:
        if generation_method == "demand_points":
            self._sync_compatibility_candidate_sets(
                administrative_region=administrative_region
            )
        elif generation_method == "poi":
            self._sync_poi_candidate_sets(administrative_region=administrative_region)
        elif generation_method == "grid":
            self._sync_buildable_candidate_areas(
                administrative_region=administrative_region
            )
            self._sync_grid_candidate_sets(administrative_region=administrative_region)
        else:
            raise ValueError("unsupported generation_method")
        self.refresh_all_candidate_site_set_statistics()
        self.db.commit()

    def get_demand_points(
        self,
        weight_field: str,
        district: Optional[str],
        limit: Optional[int],
    ) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {}
        if district:
            sql = f"""
                SELECT
                    smid AS demand_id,
                    "poi名称" AS name,
                    "poi类型" AS poi_type,
                    "所属区" AS district,
                    lng_wgs84 AS longitude,
                    lat_wgs84 AS latitude,
                    demand_score,
                    demand_weight
                FROM public."{DEMAND_TABLE}"
                WHERE lng_wgs84 IS NOT NULL
                  AND lat_wgs84 IS NOT NULL
                  AND {weight_field} IS NOT NULL
            """
            sql += ' AND "所属区" = :district'
            params["district"] = district
            sql += f" ORDER BY {weight_field} DESC, smid"
            if limit is not None:
                sql += " LIMIT :limit"
                params["limit"] = limit
        elif limit is not None:
            sql = f"""
                WITH ranked_demands AS (
                    SELECT
                        smid AS demand_id,
                        "poi名称" AS name,
                        "poi类型" AS poi_type,
                        "所属区" AS district,
                        lng_wgs84 AS longitude,
                        lat_wgs84 AS latitude,
                        demand_score,
                        demand_weight,
                        row_number() OVER (
                            PARTITION BY COALESCE(NULLIF("所属区", ''), '武汉市')
                            ORDER BY {weight_field} DESC, smid
                        ) AS region_rank
                    FROM public."{DEMAND_TABLE}"
                    WHERE lng_wgs84 IS NOT NULL
                      AND lat_wgs84 IS NOT NULL
                      AND {weight_field} IS NOT NULL
                )
                SELECT
                        demand_id,
                        name,
                        poi_type,
                        district,
                    longitude,
                    latitude,
                    demand_score,
                    demand_weight
                FROM ranked_demands
                ORDER BY region_rank, district, {weight_field} DESC, demand_id
                LIMIT :limit
            """
            params["limit"] = limit
        else:
            sql = f"""
                SELECT
                    smid AS demand_id,
                    "poi名称" AS name,
                    "poi类型" AS poi_type,
                    "所属区" AS district,
                    lng_wgs84 AS longitude,
                    lat_wgs84 AS latitude,
                    demand_score,
                    demand_weight
                FROM public."{DEMAND_TABLE}"
                WHERE lng_wgs84 IS NOT NULL
                  AND lat_wgs84 IS NOT NULL
                  AND {weight_field} IS NOT NULL
                ORDER BY {weight_field} DESC, smid
            """
        rows = self.db.execute(text(sql), params).mappings().all()
        return [dict(row) for row in rows]

    def get_evaluation_demand_points(
        self, weight_field: str, district: Optional[str] = None
    ) -> tuple[List[Dict[str, Any]], str]:
        if self.db.execute(text("SELECT to_regclass(:relation)"), {"relation": f"public.{DEMAND_TABLE}"}).scalar():
            return self.get_demand_points(weight_field, district, None), DEMAND_TABLE

        # The current POI table has no demand weights. Count one unit per POI
        # and exclude parking, charging facilities and entrances.
        rows = self.db.execute(
            text("""
                SELECT DISTINCT ON (lng_wgs84, lat_wgs84, COALESCE(poi_name, ''))
                    id AS demand_id,
                    poi_name AS name,
                    poi_type,
                    district,
                    lng_wgs84 AS longitude,
                    lat_wgs84 AS latitude,
                    1.0::double precision AS demand_score,
                    1.0::double precision AS demand_weight
                FROM public.charging_demand
                WHERE lng_wgs84 BETWEEN -180 AND 180
                  AND lat_wgs84 BETWEEN -90 AND 90
                  AND COALESCE(poi_type, '') !~ '停车|充电|出入口'
                  AND (:district IS NULL OR district = :district)
                ORDER BY lng_wgs84, lat_wgs84, COALESCE(poi_name, ''), id
            """),
            {"district": district},
        ).mappings().all()
        return [dict(row) for row in rows], "charging_demand"

    def count_demand_points(
        self,
        weight_field: str,
        district: Optional[str],
    ) -> int:
        sql = f'''
            SELECT COUNT(*)
            FROM public."{DEMAND_TABLE}"
            WHERE lng_wgs84 IS NOT NULL
              AND lat_wgs84 IS NOT NULL
              AND {weight_field} IS NOT NULL
        '''
        params: Dict[str, Any] = {}
        if district:
            sql += ' AND "所属区" = :district'
            params["district"] = district
        return int(self.db.execute(text(sql), params).scalar() or 0)

    def list_candidate_site_sets(
        self,
        candidate_area_id: Optional[int],
        generation_method: Optional[str],
        administrative_region: Optional[str],
        keyword: Optional[str],
        page: int,
        page_size: int,
    ) -> Dict[str, Any]:
        filters = " WHERE css.is_deleted = FALSE "
        params: Dict[str, Any] = {}
        if candidate_area_id is not None:
            filters += " AND css.candidate_area_id = :candidate_area_id"
            params["candidate_area_id"] = candidate_area_id
        if generation_method:
            filters += " AND css.generation_method = :generation_method"
            params["generation_method"] = generation_method
        if administrative_region:
            filters += " AND css.administrative_region = :administrative_region"
            params["administrative_region"] = administrative_region
        if keyword:
            filters += " AND css.candidate_set_name ILIKE :keyword"
            params["keyword"] = f"%{keyword}%"

        count_sql = (
            """
            SELECT COUNT(*) AS total
            FROM public.candidate_site_sets css
            LEFT JOIN public.candidate_areas ca ON ca.id = css.candidate_area_id
        """
            + filters
        )
        total = int(self.db.execute(text(count_sql), params).mappings().one()["total"])

        list_sql = (
            """
            SELECT
                css.id AS candidate_set_id,
                css.candidate_set_name,
                css.candidate_area_id,
                css.generation_method,
                css.administrative_region,
                css.parameters_json,
                css.bounds_json,
                css.created_at,
                css.updated_at,
                css.total_count,
                css.valid_count,
                css.invalid_count,
                css.enabled_count,
                css.manual_count
            FROM public.candidate_site_sets css
            LEFT JOIN public.candidate_areas ca ON ca.id = css.candidate_area_id
        """
            + filters
            + """
            ORDER BY css.created_at DESC, css.id DESC
            OFFSET :offset LIMIT :limit
        """
        )
        params.update(
            {
                "offset": (page - 1) * page_size,
                "limit": page_size,
            }
        )
        rows = self.db.execute(text(list_sql), params).mappings().all()
        return {
            "total": total,
            "items": [self._normalize_candidate_set_row(dict(row)) for row in rows],
        }

    def get_candidate_site_set(self, candidate_set_id: int) -> Optional[Dict[str, Any]]:
        sql = text(
            """
            SELECT
                css.id AS candidate_set_id,
                css.candidate_set_name,
                css.candidate_area_id,
                css.generation_method,
                css.administrative_region,
                css.parameters_json,
                css.bounds_json,
                css.created_at,
                css.updated_at,
                ca.area_name,
                ca.is_deleted AS area_deleted,
                css.total_count,
                css.valid_count,
                css.invalid_count,
                css.enabled_count,
                css.disabled_count,
                css.manual_count,
                LEAST(css.valid_count, css.enabled_count) AS available_count
            FROM public.candidate_site_sets css
            LEFT JOIN public.candidate_areas ca ON ca.id = css.candidate_area_id
            WHERE css.id = :candidate_set_id
              AND css.is_deleted = FALSE
            """
        )
        row = (
            self.db.execute(sql, {"candidate_set_id": candidate_set_id})
            .mappings()
            .first()
        )
        return self._normalize_candidate_set_row(dict(row)) if row else None

    def get_candidate_sites(
        self,
        candidate_set_id: int,
        only_available: bool,
        include_disabled: bool,
        include_invalid: bool,
    ) -> List[Dict[str, Any]]:
        sql = """
            SELECT
                id AS candidate_id,
                name,
                source_type,
                longitude,
                latitude,
                administrative_region,
                is_valid,
                is_enabled,
                is_manual,
                geometry
            FROM public.candidate_sites
            WHERE candidate_set_id = :candidate_set_id
              AND is_deleted = FALSE
        """
        if only_available:
            sql += " AND is_valid = TRUE AND is_enabled = TRUE"
        else:
            if not include_disabled:
                sql += " AND is_enabled = TRUE"
            if not include_invalid:
                sql += " AND is_valid = TRUE"
        sql += " ORDER BY is_manual DESC, id"
        rows = (
            self.db.execute(text(sql), {"candidate_set_id": candidate_set_id})
            .mappings()
            .all()
        )
        return [self._normalize_candidate_site_row(dict(row)) for row in rows]

    def get_available_candidate_points(
        self, candidate_set_id: int
    ) -> List[Dict[str, Any]]:
        sql = text(
            """
            SELECT
                id AS candidate_id,
                name,
                administrative_region AS district,
                longitude,
                latitude,
                NULL::DOUBLE PRECISION AS demand_score
            FROM public.candidate_sites
            WHERE candidate_set_id = :candidate_set_id
              AND is_deleted = FALSE
              AND is_valid = TRUE
              AND is_enabled = TRUE
              AND longitude IS NOT NULL
              AND latitude IS NOT NULL
            ORDER BY is_manual DESC, id
            """
        )
        rows = (
            self.db.execute(sql, {"candidate_set_id": candidate_set_id})
            .mappings()
            .all()
        )
        return [dict(row) for row in rows]

    def get_available_candidate_points_by_scope(
        self,
        generation_method: str,
        administrative_region: Optional[str],
        limit: Optional[int],
    ) -> List[Dict[str, Any]]:
        sql = """
            SELECT
                cs.id AS candidate_id,
                cs.name,
                cs.administrative_region AS district,
                cs.longitude,
                cs.latitude,
                NULL::DOUBLE PRECISION AS demand_score
            FROM public.candidate_sites cs
            INNER JOIN public.candidate_site_sets css ON css.id = cs.candidate_set_id
            WHERE css.is_deleted = FALSE
              AND cs.is_deleted = FALSE
              AND cs.is_valid = TRUE
              AND cs.is_enabled = TRUE
              AND cs.longitude IS NOT NULL
              AND cs.latitude IS NOT NULL
              AND css.generation_method = :generation_method
        """
        params: Dict[str, Any] = {"generation_method": generation_method}
        if administrative_region and administrative_region != "武汉市":
            sql += " AND css.administrative_region = :administrative_region"
            params["administrative_region"] = administrative_region
        if limit is not None and not administrative_region:
            sql = """
                WITH ranked_candidates AS (
                    SELECT
                        cs.id AS candidate_id,
                        cs.name,
                        cs.administrative_region AS district,
                        cs.longitude,
                        cs.latitude,
                        NULL::DOUBLE PRECISION AS demand_score,
                        row_number() OVER (
                            PARTITION BY COALESCE(NULLIF(cs.administrative_region, ''), '武汉市')
                            ORDER BY cs.is_manual DESC, cs.id
                        ) AS region_rank
                    FROM public.candidate_sites cs
                    INNER JOIN public.candidate_site_sets css ON css.id = cs.candidate_set_id
                    WHERE css.is_deleted = FALSE
                      AND cs.is_deleted = FALSE
                      AND cs.is_valid = TRUE
                      AND cs.is_enabled = TRUE
                      AND cs.longitude IS NOT NULL
                      AND cs.latitude IS NOT NULL
                      AND css.generation_method = :generation_method
                )
                SELECT
                    candidate_id,
                    name,
                    district,
                    longitude,
                    latitude,
                    demand_score
                FROM ranked_candidates
                ORDER BY region_rank, district, candidate_id
                LIMIT :limit
            """
            params["limit"] = limit
        else:
            sql += " ORDER BY css.administrative_region, cs.is_manual DESC, cs.id"
            if limit is not None:
                sql += " LIMIT :limit"
                params["limit"] = limit
        rows = self.db.execute(text(sql), params).mappings().all()
        return [dict(row) for row in rows]

    def get_existing_charging_stations(
        self,
        district: Optional[str] = None,
        limit: Optional[int] = None,
        bounds: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        sql = f"""
            SELECT
                smid AS station_id,
                "poi名称" AS name,
                COALESCE(NULLIF("所属区", ''), '武汉市') AS district,
                lng_wgs84 AS longitude,
                lat_wgs84 AS latitude
            FROM public."{EXISTING_STATION_TABLE}"
            WHERE lng_wgs84 IS NOT NULL
              AND lat_wgs84 IS NOT NULL
        """
        params: Dict[str, Any] = {}
        if district:
            sql += " AND COALESCE(NULLIF(\"所属区\", ''), '武汉市') = :district"
            params["district"] = district
        if bounds:
            sql += """
              AND lng_wgs84 BETWEEN :left AND :right
              AND lat_wgs84 BETWEEN :bottom AND :top
            """
            params.update(
                {
                    "left": float(bounds["left"]),
                    "right": float(bounds["right"]),
                    "bottom": float(bounds["bottom"]),
                    "top": float(bounds["top"]),
                }
            )
        sql += " ORDER BY COALESCE(NULLIF(\"poi名称\", ''), ''), smid"
        if limit is not None:
            sql += " LIMIT :limit"
            params["limit"] = limit
        rows = self.db.execute(text(sql), params).mappings().all()
        return [dict(row) for row in rows]

    def refresh_candidate_site_set_statistics(self, candidate_set_id: int) -> None:
        self.db.execute(
            text(
                """
                UPDATE public.candidate_site_sets css
                SET
                    total_count = COALESCE(stats.total_count, 0),
                    valid_count = COALESCE(stats.valid_count, 0),
                    invalid_count = COALESCE(stats.invalid_count, 0),
                    enabled_count = COALESCE(stats.enabled_count, 0),
                    disabled_count = COALESCE(stats.disabled_count, 0),
                    manual_count = COALESCE(stats.manual_count, 0),
                    updated_at = CURRENT_TIMESTAMP
                FROM (
                    SELECT
                        candidate_set_id,
                        COUNT(*) FILTER (WHERE is_deleted = FALSE) AS total_count,
                        COUNT(*) FILTER (WHERE is_deleted = FALSE AND is_valid = TRUE) AS valid_count,
                        COUNT(*) FILTER (WHERE is_deleted = FALSE AND is_valid = FALSE) AS invalid_count,
                        COUNT(*) FILTER (WHERE is_deleted = FALSE AND is_enabled = TRUE) AS enabled_count,
                        COUNT(*) FILTER (WHERE is_deleted = FALSE AND is_enabled = FALSE) AS disabled_count,
                        COUNT(*) FILTER (WHERE is_deleted = FALSE AND is_manual = TRUE) AS manual_count
                    FROM public.candidate_sites
                    WHERE candidate_set_id = :candidate_set_id
                    GROUP BY candidate_set_id
                ) stats
                WHERE css.id = :candidate_set_id
                """
            ),
            {"candidate_set_id": candidate_set_id},
        )

    def refresh_all_candidate_site_set_statistics(self) -> None:
        self.db.execute(
            text(
                """
                UPDATE public.candidate_site_sets css
                SET
                    total_count = COALESCE(stats.total_count, 0),
                    valid_count = COALESCE(stats.valid_count, 0),
                    invalid_count = COALESCE(stats.invalid_count, 0),
                    enabled_count = COALESCE(stats.enabled_count, 0),
                    disabled_count = COALESCE(stats.disabled_count, 0),
                    manual_count = COALESCE(stats.manual_count, 0),
                    updated_at = CURRENT_TIMESTAMP
                FROM (
                    SELECT
                        candidate_set_id,
                        COUNT(*) FILTER (WHERE is_deleted = FALSE) AS total_count,
                        COUNT(*) FILTER (WHERE is_deleted = FALSE AND is_valid = TRUE) AS valid_count,
                        COUNT(*) FILTER (WHERE is_deleted = FALSE AND is_valid = FALSE) AS invalid_count,
                        COUNT(*) FILTER (WHERE is_deleted = FALSE AND is_enabled = TRUE) AS enabled_count,
                        COUNT(*) FILTER (WHERE is_deleted = FALSE AND is_enabled = FALSE) AS disabled_count,
                        COUNT(*) FILTER (WHERE is_deleted = FALSE AND is_manual = TRUE) AS manual_count
                    FROM public.candidate_sites
                    GROUP BY candidate_set_id
                ) stats
                WHERE css.id = stats.candidate_set_id
                """
            )
        )
        self.db.execute(
            text(
                """
                UPDATE public.candidate_site_sets
                SET
                    total_count = 0,
                    valid_count = 0,
                    invalid_count = 0,
                    enabled_count = 0,
                    disabled_count = 0,
                    manual_count = 0
                WHERE id NOT IN (
                    SELECT DISTINCT candidate_set_id
                    FROM public.candidate_sites
                )
                """
            )
        )

    def list_candidate_areas(
        self, administrative_region: Optional[str]
    ) -> List[Dict[str, Any]]:
        sql = """
            SELECT
                id AS candidate_area_id,
                area_name,
                administrative_region,
                source_type,
                bounds_json,
                created_at,
                updated_at
            FROM public.candidate_areas
            WHERE is_deleted = FALSE
        """
        params: Dict[str, Any] = {}
        if administrative_region:
            sql += " AND administrative_region = :administrative_region"
            params["administrative_region"] = administrative_region
        sql += " ORDER BY updated_at DESC, id DESC"
        rows = self.db.execute(text(sql), params).mappings().all()
        return [self._normalize_candidate_area_row(dict(row)) for row in rows]

    def create_manual_candidate_site(
        self,
        candidate_set_id: int,
        name: Optional[str],
        longitude: float,
        latitude: float,
        administrative_region: Optional[str],
    ) -> Dict[str, Any]:
        self.db.execute(
            text(
                """
                INSERT INTO public.candidate_sites (
                    candidate_set_id, source_demand_id, name, source_type,
                    longitude, latitude, administrative_region, is_valid,
                    is_enabled, is_manual, geometry
                ) VALUES (
                    :candidate_set_id, NULL, :name, 'manual',
                    :longitude, :latitude, :administrative_region, TRUE,
                    TRUE, TRUE, CAST(:geometry AS JSONB)
                )
                RETURNING id
                """
            ),
            {
                "candidate_set_id": candidate_set_id,
                "name": name,
                "longitude": longitude,
                "latitude": latitude,
                "administrative_region": administrative_region,
                "geometry": json.dumps(
                    {"type": "Point", "coordinates": [longitude, latitude]},
                    ensure_ascii=False,
                ),
            },
        ).mappings().one()
        self.refresh_candidate_site_set_statistics(candidate_set_id)
        self.db.commit()
        return self.get_candidate_sites(
            candidate_set_id,
            only_available=False,
            include_disabled=True,
            include_invalid=True,
        )[-1]

    def batch_update_candidate_sites(
        self,
        candidate_set_id: int,
        updates: List[Dict[str, Any]],
    ) -> int:
        updated = 0
        for item in updates:
            candidate_id = int(item["candidate_id"])
            fields: List[str] = []
            params: Dict[str, Any] = {
                "candidate_set_id": candidate_set_id,
                "candidate_id": candidate_id,
            }
            for field in ("name", "is_valid", "is_enabled", "is_deleted"):
                if field in item and item[field] is not None:
                    fields.append(f"{field} = :{field}")
                    params[field] = item[field]
            if (
                "longitude" in item
                and "latitude" in item
                and item["longitude"] is not None
                and item["latitude"] is not None
            ):
                fields.extend(
                    [
                        "longitude = :longitude",
                        "latitude = :latitude",
                        "geometry = CAST(:geometry AS JSONB)",
                    ]
                )
                params["longitude"] = float(item["longitude"])
                params["latitude"] = float(item["latitude"])
                params["geometry"] = json.dumps(
                    {
                        "type": "Point",
                        "coordinates": [
                            float(item["longitude"]),
                            float(item["latitude"]),
                        ],
                    },
                    ensure_ascii=False,
                )
            if not fields:
                continue
            fields.append("updated_at = CURRENT_TIMESTAMP")
            result = self.db.execute(
                text(
                    f"""
                    UPDATE public.candidate_sites
                    SET {", ".join(fields)}
                    WHERE candidate_set_id = :candidate_set_id
                      AND id = :candidate_id
                    """
                ),
                params,
            )
            updated += int(result.rowcount or 0)
        self.refresh_candidate_site_set_statistics(candidate_set_id)
        self.db.commit()
        return updated

    def soft_delete_candidate_site_set(self, candidate_set_id: int) -> bool:
        result = self.db.execute(
            text(
                """
                UPDATE public.candidate_site_sets
                SET is_deleted = TRUE, updated_at = CURRENT_TIMESTAMP
                WHERE id = :candidate_set_id AND is_deleted = FALSE
                """
            ),
            {"candidate_set_id": candidate_set_id},
        )
        self.db.commit()
        return bool(result.rowcount)

    def save_scheme(
        self,
        scheme: Dict[str, Any],
        selected_sites: List[Dict[str, Any]],
        assignments: List[Dict[str, Any]],
    ) -> int:
        row = (
            self.db.execute(
                text(
                    """
                INSERT INTO public.siting_schemes (
                    scheme_name, model_type, model_status, site_count,
                    objective_value, runtime_seconds, parameters_json,
                    coverage_rate, average_distance, maximum_distance,
                    total_cost, fairness_index
                ) VALUES (
                    :scheme_name, :model_type, :model_status, :site_count,
                    :objective_value, :runtime_seconds, CAST(:parameters_json AS JSONB),
                    :coverage_rate, :average_distance, :maximum_distance,
                    :total_cost, :fairness_index
                )
                RETURNING id
                """
                ),
                {
                    **scheme,
                    "parameters_json": json.dumps(
                        scheme["parameters_json"], ensure_ascii=False
                    ),
                },
            )
            .mappings()
            .one()
        )
        scheme_id = int(row["id"])

        for site in selected_sites:
            self.db.execute(
                text(
                    """
                    INSERT INTO public.siting_scheme_sites (
                        scheme_id, site_id, site_name, longitude, latitude, x, y,
                        demand_score, assigned_demand, service_count, estimated_cost,
                        district, is_new_site, recommendation_level, geometry
                    ) VALUES (
                        :scheme_id, :site_id, :site_name, :longitude, :latitude, :x, :y,
                        :demand_score, :assigned_demand, :service_count, :estimated_cost,
                        :district, :is_new_site, :recommendation_level, CAST(:geometry AS JSONB)
                    )
                    """
                ),
                {
                    **site,
                    "scheme_id": scheme_id,
                    "site_name": site.get("name"),
                    "geometry": json.dumps(site["geometry"], ensure_ascii=False),
                },
            )

        for assignment in assignments:
            self.db.execute(
                text(
                    """
                    INSERT INTO public.siting_assignments (
                        scheme_id, demand_id, site_id, distance,
                        travel_time, demand_weight, geometry
                    ) VALUES (
                        :scheme_id, :demand_id, :site_id, :distance,
                        :travel_time, :demand_weight, CAST(:geometry AS JSONB)
                    )
                    """
                ),
                {
                    **assignment,
                    "scheme_id": scheme_id,
                    "geometry": json.dumps(assignment["geometry"], ensure_ascii=False),
                },
            )

        self.db.commit()
        return scheme_id

    def list_schemes(
        self,
        model_type: Optional[str],
        scheme_name: Optional[str],
        created_at: Optional[str],
    ) -> List[Dict[str, Any]]:
        sql = """
            SELECT
                id AS scheme_id,
                scheme_name,
                model_type,
                model_status,
                site_count,
                objective_value,
                coverage_rate,
                average_distance,
                maximum_distance,
                total_cost,
                fairness_index,
                created_at
            FROM public.siting_schemes
            WHERE 1 = 1
        """
        params: Dict[str, Any] = {}
        if model_type:
            sql += " AND model_type = :model_type"
            params["model_type"] = model_type
        if scheme_name:
            sql += " AND scheme_name ILIKE :scheme_name"
            params["scheme_name"] = f"%{scheme_name}%"
        if created_at:
            sql += " AND CAST(created_at AS DATE) = :created_at"
            params["created_at"] = created_at
        sql += " ORDER BY created_at DESC, id DESC"
        rows = self.db.execute(text(sql), params).mappings().all()
        return [dict(row) for row in rows]

    def get_scheme(self, scheme_id: int) -> Optional[Dict[str, Any]]:
        scheme = (
            self.db.execute(
                text(
                    """
                SELECT
                    id AS scheme_id,
                    scheme_name,
                    model_type,
                    model_status,
                    site_count,
                    objective_value,
                    runtime_seconds,
                    parameters_json,
                    coverage_rate,
                    average_distance,
                    maximum_distance,
                    total_cost,
                    fairness_index,
                    created_at
                FROM public.siting_schemes
                WHERE id = :scheme_id
                """
                ),
                {"scheme_id": scheme_id},
            )
            .mappings()
            .first()
        )
        if not scheme:
            return None

        sites = (
            self.db.execute(
                text(
                    """
                SELECT
                    site_id, site_name, longitude, latitude, x, y, demand_score,
                    assigned_demand, service_count, estimated_cost, district,
                    is_new_site, recommendation_level, geometry
                FROM public.siting_scheme_sites
                WHERE scheme_id = :scheme_id
                ORDER BY id
                """
                ),
                {"scheme_id": scheme_id},
            )
            .mappings()
            .all()
        )

        assignments = (
            self.db.execute(
                text(
                    """
                SELECT
                    demand_id, site_id, distance, travel_time, demand_weight, geometry
                FROM public.siting_assignments
                WHERE scheme_id = :scheme_id
                ORDER BY id
                """
                ),
                {"scheme_id": scheme_id},
            )
            .mappings()
            .all()
        )

        return {
            "scheme": dict(scheme),
            "sites": [dict(row) for row in sites],
            "assignments": [dict(row) for row in assignments],
        }

    def delete_scheme(self, scheme_id: int) -> bool:
        result = self.db.execute(
            text("DELETE FROM public.siting_schemes WHERE id = :scheme_id"),
            {"scheme_id": scheme_id},
        )
        self.db.commit()
        return result.rowcount > 0

    def rename_scheme(self, scheme_id: int, scheme_name: str) -> bool:
        result = self.db.execute(
            text(
                """
                UPDATE public.siting_schemes
                SET scheme_name = :scheme_name
                WHERE id = :scheme_id
                """
            ),
            {"scheme_id": scheme_id, "scheme_name": scheme_name},
        )
        self.db.commit()
        return result.rowcount > 0

    def get_scheme_metrics(self, scheme_ids: List[int]) -> List[Dict[str, Any]]:
        rows = (
            self.db.execute(
                text(
                    """
                SELECT
                    id AS scheme_id,
                    scheme_name,
                    model_type,
                    coverage_rate,
                    average_distance,
                    maximum_distance,
                    total_cost,
                    fairness_index,
                    objective_value,
                    runtime_seconds
                FROM public.siting_schemes
                WHERE id = ANY(:scheme_ids)
                ORDER BY created_at DESC, id DESC
                """
                ),
                {"scheme_ids": scheme_ids},
            )
            .mappings()
            .all()
        )
        return [dict(row) for row in rows]

    def update_scheme_metrics(self, scheme_id: int, metrics: Dict[str, Any]) -> None:
        self.db.execute(
            text(
                """
                UPDATE public.siting_schemes
                SET
                    coverage_rate = :coverage_rate,
                    average_distance = :average_distance,
                    maximum_distance = :maximum_distance,
                    total_cost = :total_cost,
                    fairness_index = :fairness_index,
                    parameters_json = jsonb_set(
                        COALESCE(parameters_json, '{}'::jsonb),
                        '{metrics}',
                        CAST(:metrics_json AS JSONB),
                        TRUE
                    )
                WHERE id = :scheme_id
                """
            ),
            {
                "scheme_id": scheme_id,
                "coverage_rate": float(metrics.get("coverage_rate") or 0),
                "average_distance": float(metrics.get("average_distance") or 0),
                "maximum_distance": float(metrics.get("maximum_distance") or 0),
                "total_cost": float(metrics.get("total_cost") or 0),
                "fairness_index": metrics.get("fairness_index"),
                "metrics_json": json.dumps(metrics, ensure_ascii=False),
            },
        )
        self.db.commit()

    def save_scheme_analysis(
        self,
        scheme_id: int,
        analysis_type: str,
        summary: Dict[str, Any],
        map_result: Dict[str, Any],
    ) -> None:
        self.db.execute(
            text(
                """
                INSERT INTO public.siting_scheme_analysis (
                    scheme_id, analysis_type, summary_json, map_result_json
                ) VALUES (
                    :scheme_id, :analysis_type, CAST(:summary_json AS JSONB), CAST(:map_result_json AS JSONB)
                )
                ON CONFLICT (scheme_id)
                DO UPDATE SET
                    analysis_type = EXCLUDED.analysis_type,
                    summary_json = EXCLUDED.summary_json,
                    map_result_json = EXCLUDED.map_result_json,
                    updated_at = CURRENT_TIMESTAMP
                """
            ),
            {
                "scheme_id": scheme_id,
                "analysis_type": analysis_type,
                "summary_json": json.dumps(summary, ensure_ascii=False),
                "map_result_json": json.dumps(map_result, ensure_ascii=False),
            },
        )
        self.db.commit()

    def get_scheme_analysis(self, scheme_id: int) -> Optional[Dict[str, Any]]:
        row = (
            self.db.execute(
                text(
                    """
                SELECT
                    scheme_id,
                    analysis_type,
                    summary_json,
                    map_result_json,
                    created_at,
                    updated_at
                FROM public.siting_scheme_analysis
                WHERE scheme_id = :scheme_id
                """
                ),
                {"scheme_id": scheme_id},
            )
            .mappings()
            .first()
        )
        if not row:
            return None

        result = dict(row)
        if result.get("summary_json") and not isinstance(result["summary_json"], dict):
            result["summary_json"] = json.loads(result["summary_json"])
        if result.get("map_result_json") and not isinstance(
            result["map_result_json"], dict
        ):
            result["map_result_json"] = json.loads(result["map_result_json"])
        return result

    def _sync_compatibility_candidate_sets(
        self, administrative_region: Optional[str] = None
    ) -> None:
        sql = f"""
                SELECT
                    COALESCE(NULLIF("所属区", ''), '武汉市') AS district,
                    COUNT(*) AS total_count,
                    MIN(lng_wgs84) AS min_lng,
                    MIN(lat_wgs84) AS min_lat,
                    MAX(lng_wgs84) AS max_lng,
                    MAX(lat_wgs84) AS max_lat
                FROM public."{DEMAND_TABLE}"
                WHERE lng_wgs84 IS NOT NULL
                  AND lat_wgs84 IS NOT NULL
        """
        params: Dict[str, Any] = {}
        if administrative_region and administrative_region != "武汉市":
            sql += " AND COALESCE(NULLIF(\"所属区\", ''), '武汉市') = :administrative_region"
            params["administrative_region"] = administrative_region
        sql += """
                GROUP BY COALESCE(NULLIF("所属区", ''), '武汉市')
        """
        districts = self.db.execute(text(sql), params).mappings().all()

        city_bounds = (
            self.db.execute(
                text(
                    f"""
                SELECT
                    MIN(lng_wgs84) AS min_lng,
                    MIN(lat_wgs84) AS min_lat,
                    MAX(lng_wgs84) AS max_lng,
                    MAX(lat_wgs84) AS max_lat
                FROM public."{DEMAND_TABLE}"
                WHERE lng_wgs84 IS NOT NULL
                  AND lat_wgs84 IS NOT NULL
                """
                )
            )
            .mappings()
            .first()
        )
        if city_bounds and city_bounds["min_lng"] is not None:
            district_rows = [dict(row) for row in districts]
            district_rows.append(
                {
                    "district": "武汉市",
                    "total_count": sum(int(row["total_count"]) for row in districts),
                    "min_lng": city_bounds["min_lng"],
                    "min_lat": city_bounds["min_lat"],
                    "max_lng": city_bounds["max_lng"],
                    "max_lat": city_bounds["max_lat"],
                }
            )
        else:
            district_rows = [dict(row) for row in districts]

        for row in district_rows:
            area_name = f"{row['district']}候选区域"
            bounds = {
                "left": float(row["min_lng"]),
                "bottom": float(row["min_lat"]),
                "right": float(row["max_lng"]),
                "top": float(row["max_lat"]),
            }
            area_result = (
                self.db.execute(
                    text(
                        """
                    INSERT INTO public.candidate_areas (
                        area_name, administrative_region, source_type, bounds_json
                    ) VALUES (
                        :area_name, :administrative_region, 'compatibility', CAST(:bounds_json AS JSONB)
                    )
                    ON CONFLICT (administrative_region, source_type)
                    DO UPDATE SET
                        area_name = EXCLUDED.area_name,
                        bounds_json = EXCLUDED.bounds_json,
                        updated_at = CURRENT_TIMESTAMP
                    RETURNING id
                    """
                    ),
                    {
                        "area_name": area_name,
                        "administrative_region": row["district"],
                        "bounds_json": json.dumps(bounds, ensure_ascii=False),
                    },
                )
                .mappings()
                .one()
            )
            area_id = int(area_result["id"])

            set_name = f"{row['district']}需求点兼容候选点集"
            set_result = (
                self.db.execute(
                    text(
                        """
                    INSERT INTO public.candidate_site_sets (
                        candidate_set_name, candidate_area_id, generation_method,
                        administrative_region, source_type, parameters_json, bounds_json
                    ) VALUES (
                        :candidate_set_name, :candidate_area_id, 'demand_points',
                        :administrative_region, 'compatibility', CAST(:parameters_json AS JSONB), CAST(:bounds_json AS JSONB)
                    )
                    ON CONFLICT (candidate_area_id, generation_method, administrative_region, source_type)
                    DO UPDATE SET
                        candidate_set_name = EXCLUDED.candidate_set_name,
                        bounds_json = EXCLUDED.bounds_json,
                        updated_at = CURRENT_TIMESTAMP
                    RETURNING id
                    """
                    ),
                    {
                        "candidate_set_name": set_name,
                        "candidate_area_id": area_id,
                        "administrative_region": row["district"],
                        "parameters_json": json.dumps(
                            {"mode": "compatibility", "source_table": DEMAND_TABLE},
                            ensure_ascii=False,
                        ),
                        "bounds_json": json.dumps(bounds, ensure_ascii=False),
                    },
                )
                .mappings()
                .one()
            )
            candidate_set_id = int(set_result["id"])

            self.db.execute(
                text(
                    "DELETE FROM public.candidate_sites WHERE candidate_set_id = :candidate_set_id"
                ),
                {"candidate_set_id": candidate_set_id},
            )

            condition = ""
            params: Dict[str, Any] = {"candidate_set_id": candidate_set_id}
            if row["district"] != "武汉市":
                condition = (
                    " AND COALESCE(NULLIF(\"所属区\", ''), '武汉市') = :district"
                )
                params["district"] = row["district"]

            self.db.execute(
                text(
                    f"""
                    INSERT INTO public.candidate_sites (
                        candidate_set_id, source_demand_id, name, source_type,
                        longitude, latitude, administrative_region, is_valid,
                        is_enabled, is_manual, geometry
                    )
                    SELECT
                        :candidate_set_id,
                        smid,
                        COALESCE(NULLIF("poi名称", ''), CONCAT('候选点', smid)),
                        'demand_points',
                        lng_wgs84,
                        lat_wgs84,
                        COALESCE(NULLIF("所属区", ''), '武汉市'),
                        TRUE,
                        TRUE,
                        FALSE,
                        jsonb_build_object(
                            'type', 'Point',
                            'coordinates', jsonb_build_array(lng_wgs84, lat_wgs84)
                        )
                    FROM public."{DEMAND_TABLE}"
                    WHERE lng_wgs84 IS NOT NULL
                      AND lat_wgs84 IS NOT NULL
                      {condition}
                    ON CONFLICT (candidate_set_id, source_demand_id)
                    DO UPDATE SET
                        name = EXCLUDED.name,
                        longitude = EXCLUDED.longitude,
                        latitude = EXCLUDED.latitude,
                        administrative_region = EXCLUDED.administrative_region,
                        geometry = EXCLUDED.geometry,
                        updated_at = CURRENT_TIMESTAMP
                    """
                ),
                params,
            )

    def _sync_poi_candidate_sets(
        self, administrative_region: Optional[str] = None
    ) -> None:
        sql = f"""
                SELECT
                    COALESCE(NULLIF("所属区", ''), '武汉市') AS district,
                    COUNT(*) AS total_count,
                    MIN(lng_wgs84) AS min_lng,
                    MIN(lat_wgs84) AS min_lat,
                    MAX(lng_wgs84) AS max_lng,
                    MAX(lat_wgs84) AS max_lat
                FROM public."{POI_TABLE}"
                WHERE lng_wgs84 IS NOT NULL
                  AND lat_wgs84 IS NOT NULL
        """
        params: Dict[str, Any] = {}
        if administrative_region and administrative_region != "武汉市":
            sql += " AND COALESCE(NULLIF(\"所属区\", ''), '武汉市') = :administrative_region"
            params["administrative_region"] = administrative_region
        sql += """
                GROUP BY COALESCE(NULLIF("所属区", ''), '武汉市')
        """
        districts = self.db.execute(text(sql), params).mappings().all()

        city_bounds = (
            self.db.execute(
                text(
                    f"""
                SELECT
                    MIN(lng_wgs84) AS min_lng,
                    MIN(lat_wgs84) AS min_lat,
                    MAX(lng_wgs84) AS max_lng,
                    MAX(lat_wgs84) AS max_lat
                FROM public."{POI_TABLE}"
                WHERE lng_wgs84 IS NOT NULL
                  AND lat_wgs84 IS NOT NULL
                """
                )
            )
            .mappings()
            .first()
        )

        district_rows = [dict(row) for row in districts]
        if city_bounds and city_bounds["min_lng"] is not None:
            district_rows.append(
                {
                    "district": "武汉市",
                    "total_count": sum(int(row["total_count"]) for row in districts),
                    "min_lng": city_bounds["min_lng"],
                    "min_lat": city_bounds["min_lat"],
                    "max_lng": city_bounds["max_lng"],
                    "max_lat": city_bounds["max_lat"],
                }
            )

        for row in district_rows:
            area_name = f"{row['district']}POI候选区域"
            bounds = {
                "left": float(row["min_lng"]),
                "bottom": float(row["min_lat"]),
                "right": float(row["max_lng"]),
                "top": float(row["max_lat"]),
            }
            area_result = (
                self.db.execute(
                    text(
                        """
                    INSERT INTO public.candidate_areas (
                        area_name, administrative_region, source_type, bounds_json
                    ) VALUES (
                        :area_name, :administrative_region, 'poi', CAST(:bounds_json AS JSONB)
                    )
                    ON CONFLICT (administrative_region, source_type)
                    DO UPDATE SET
                        area_name = EXCLUDED.area_name,
                        bounds_json = EXCLUDED.bounds_json,
                        updated_at = CURRENT_TIMESTAMP
                    RETURNING id
                    """
                    ),
                    {
                        "area_name": area_name,
                        "administrative_region": row["district"],
                        "bounds_json": json.dumps(bounds, ensure_ascii=False),
                    },
                )
                .mappings()
                .one()
            )
            area_id = int(area_result["id"])

            set_name = f"{row['district']}POI候选点集"
            set_result = (
                self.db.execute(
                    text(
                        """
                    INSERT INTO public.candidate_site_sets (
                        candidate_set_name, candidate_area_id, generation_method,
                        administrative_region, source_type, parameters_json, bounds_json
                    ) VALUES (
                        :candidate_set_name, :candidate_area_id, 'poi',
                        :administrative_region, 'poi', CAST(:parameters_json AS JSONB), CAST(:bounds_json AS JSONB)
                    )
                    ON CONFLICT (candidate_area_id, generation_method, administrative_region, source_type)
                    DO UPDATE SET
                        candidate_set_name = EXCLUDED.candidate_set_name,
                        bounds_json = EXCLUDED.bounds_json,
                        updated_at = CURRENT_TIMESTAMP
                    RETURNING id
                    """
                    ),
                    {
                        "candidate_set_name": set_name,
                        "candidate_area_id": area_id,
                        "administrative_region": row["district"],
                        "parameters_json": json.dumps(
                            {"mode": "poi", "source_table": POI_TABLE},
                            ensure_ascii=False,
                        ),
                        "bounds_json": json.dumps(bounds, ensure_ascii=False),
                    },
                )
                .mappings()
                .one()
            )
            candidate_set_id = int(set_result["id"])

            condition = ""
            params: Dict[str, Any] = {"candidate_set_id": candidate_set_id}
            if row["district"] != "武汉市":
                condition = (
                    " AND COALESCE(NULLIF(\"所属区\", ''), '武汉市') = :district"
                )
                params["district"] = row["district"]

            self.db.execute(
                text(
                    f"""
                    INSERT INTO public.candidate_sites (
                        candidate_set_id, source_demand_id, name, source_type,
                        longitude, latitude, administrative_region, is_valid,
                        is_enabled, is_manual, geometry
                    )
                    SELECT
                        :candidate_set_id,
                        smid,
                        COALESCE(NULLIF("poi名称", ''), CONCAT('POI候选点', smid)),
                        'poi',
                        lng_wgs84,
                        lat_wgs84,
                        COALESCE(NULLIF("所属区", ''), '武汉市'),
                        TRUE,
                        TRUE,
                        FALSE,
                        jsonb_build_object(
                            'type', 'Point',
                            'coordinates', jsonb_build_array(lng_wgs84, lat_wgs84)
                        )
                    FROM public."{POI_TABLE}"
                    WHERE lng_wgs84 IS NOT NULL
                      AND lat_wgs84 IS NOT NULL
                      {condition}
                    ON CONFLICT (candidate_set_id, source_demand_id)
                    DO UPDATE SET
                        name = EXCLUDED.name,
                        longitude = EXCLUDED.longitude,
                        latitude = EXCLUDED.latitude,
                        administrative_region = EXCLUDED.administrative_region,
                        source_type = EXCLUDED.source_type,
                        geometry = EXCLUDED.geometry,
                        updated_at = CURRENT_TIMESTAMP
                    """
                ),
                params,
            )

    def _sync_grid_candidate_sets(
        self, administrative_region: Optional[str] = None
    ) -> None:
        sql = """
                SELECT
                    id,
                    area_name,
                    administrative_region,
                    bounds_json,
                    source_type,
                    ST_AsText(area_geom) AS area_geom_wkt
                FROM public.candidate_areas
                WHERE is_deleted = FALSE
        """
        params: Dict[str, Any] = {}
        if administrative_region:
            sql += " AND administrative_region = :administrative_region"
            params["administrative_region"] = administrative_region
        sql += " ORDER BY id"
        area_rows = self.db.execute(text(sql), params).mappings().all()

        for row in area_rows:
            bounds = row["bounds_json"]
            if bounds and not isinstance(bounds, dict):
                bounds = json.loads(bounds)
            if not bounds:
                continue

            left = float(bounds["left"])
            bottom = float(bounds["bottom"])
            right = float(bounds["right"])
            top = float(bounds["top"])
            if right <= left or top <= bottom:
                continue

            candidate_set_name = f"{row['administrative_region']}规则网格候选点集"
            parameters = {
                "mode": "grid",
                "grid_spacing_degree": DEFAULT_GRID_SPACING_DEGREE,
                "source_area_type": row["source_type"],
            }
            set_result = (
                self.db.execute(
                    text(
                        """
                    INSERT INTO public.candidate_site_sets (
                        candidate_set_name, candidate_area_id, generation_method,
                        administrative_region, source_type, parameters_json, bounds_json
                    ) VALUES (
                        :candidate_set_name, :candidate_area_id, 'grid',
                        :administrative_region, 'grid', CAST(:parameters_json AS JSONB), CAST(:bounds_json AS JSONB)
                    )
                    ON CONFLICT (candidate_area_id, generation_method, administrative_region, source_type)
                    DO UPDATE SET
                        candidate_set_name = EXCLUDED.candidate_set_name,
                        parameters_json = EXCLUDED.parameters_json,
                        bounds_json = EXCLUDED.bounds_json,
                        updated_at = CURRENT_TIMESTAMP
                    RETURNING id
                    """
                    ),
                    {
                        "candidate_set_name": candidate_set_name,
                        "candidate_area_id": int(row["id"]),
                        "administrative_region": row["administrative_region"],
                        "parameters_json": json.dumps(parameters, ensure_ascii=False),
                        "bounds_json": json.dumps(bounds, ensure_ascii=False),
                    },
                )
                .mappings()
                .one()
            )
            candidate_set_id = int(set_result["id"])

            self.db.execute(
                text(
                    "DELETE FROM public.candidate_sites WHERE candidate_set_id = :candidate_set_id"
                ),
                {"candidate_set_id": candidate_set_id},
            )
            if row.get("area_geom_wkt"):
                self._insert_grid_points_from_geometry(
                    candidate_set_id=candidate_set_id,
                    administrative_region=row["administrative_region"],
                    area_geom_wkt=row["area_geom_wkt"],
                    spacing_meter=1000.0,
                )
            else:
                grid_points = self._build_grid_points(
                    left, bottom, right, top, DEFAULT_GRID_SPACING_DEGREE
                )
                for index, (longitude, latitude) in enumerate(grid_points, start=1):
                    self.db.execute(
                        text(
                            """
                            INSERT INTO public.candidate_sites (
                                candidate_set_id, source_demand_id, name, source_type,
                                longitude, latitude, administrative_region, is_valid,
                                is_enabled, is_manual, geometry
                            ) VALUES (
                                :candidate_set_id, :source_demand_id, :name, 'grid',
                                :longitude, :latitude, :administrative_region, TRUE,
                                TRUE, FALSE, CAST(:geometry AS JSONB)
                            )
                            """
                        ),
                        {
                            "candidate_set_id": candidate_set_id,
                            "source_demand_id": index,
                            "name": f"网格候选点{index}",
                            "longitude": longitude,
                            "latitude": latitude,
                            "administrative_region": row["administrative_region"],
                            "geometry": json.dumps(
                                {
                                    "type": "Point",
                                    "coordinates": [longitude, latitude],
                                },
                                ensure_ascii=False,
                            ),
                        },
                    )

    def _sync_buildable_candidate_areas(
        self, administrative_region: Optional[str] = None
    ) -> None:
        sql = """
                SELECT
                    smid,
                    name
                FROM public."cWH_administration_1"
                WHERE smgeometry IS NOT NULL
        """
        params: Dict[str, Any] = {}
        if administrative_region:
            sql += " AND name = :administrative_region"
            params["administrative_region"] = administrative_region
        sql += " ORDER BY smid"
        district_rows = self.db.execute(text(sql), params).mappings().all()

        for row in district_rows:
            buildable = (
                self.db.execute(
                    text(
                        """
                    WITH admin_area AS (
                        SELECT ST_Multi(smgeometry) AS geom
                        FROM public."cWH_administration_1"
                        WHERE smid = :smid
                    ),
                    water_union AS (
                        SELECT ST_UnaryUnion(ST_Collect(w.smgeometry)) AS geom
                        FROM public."cWH_water_1" w, admin_area a
                        WHERE w.smgeometry IS NOT NULL
                          AND ST_Intersects(w.smgeometry, a.geom)
                    ),
                    road_union AS (
                        SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(r.smgeometry, 30.0))) AS geom
                        FROM public."cWH_road_1" r, admin_area a
                        WHERE r.smgeometry IS NOT NULL
                          AND ST_Intersects(r.smgeometry, a.geom)
                    ),
                    forbidden AS (
                        SELECT ST_UnaryUnion(
                            ST_Collect(
                                ARRAY[
                                    COALESCE((SELECT geom FROM water_union), ST_GeomFromText('GEOMETRYCOLLECTION EMPTY', 4547)),
                                    COALESCE((SELECT geom FROM road_union), ST_GeomFromText('GEOMETRYCOLLECTION EMPTY', 4547))
                                ]
                            )
                        ) AS geom
                    )
                    SELECT
                        ST_AsText(
                            ST_Multi(
                                ST_CollectionExtract(
                                    ST_MakeValid(
                                        ST_Difference(
                                            (SELECT geom FROM admin_area),
                                            COALESCE((SELECT geom FROM forbidden), ST_GeomFromText('GEOMETRYCOLLECTION EMPTY', 4547))
                                        )
                                    ),
                                    3
                                )
                            )
                        ) AS geom_wkt,
                        ST_XMin(ST_Envelope((SELECT geom FROM admin_area))) AS min_x,
                        ST_YMin(ST_Envelope((SELECT geom FROM admin_area))) AS min_y,
                        ST_XMax(ST_Envelope((SELECT geom FROM admin_area))) AS max_x,
                        ST_YMax(ST_Envelope((SELECT geom FROM admin_area))) AS max_y
                    """
                    ),
                    {"smid": int(row["smid"])},
                )
                .mappings()
                .first()
            )
            if not buildable or not buildable["geom_wkt"]:
                continue

            area_name = f"{row['name']}可建范围"
            bounds = (
                self.db.execute(
                    text(
                        """
                    SELECT
                        ST_XMin(ST_Transform(ST_Envelope(ST_GeomFromText(:geom_wkt, 4547)), 4326)) AS min_lng,
                        ST_YMin(ST_Transform(ST_Envelope(ST_GeomFromText(:geom_wkt, 4547)), 4326)) AS min_lat,
                        ST_XMax(ST_Transform(ST_Envelope(ST_GeomFromText(:geom_wkt, 4547)), 4326)) AS max_lng,
                        ST_YMax(ST_Transform(ST_Envelope(ST_GeomFromText(:geom_wkt, 4547)), 4326)) AS max_lat
                    """
                    ),
                    {"geom_wkt": buildable["geom_wkt"]},
                )
                .mappings()
                .one()
            )

            self.db.execute(
                text(
                    """
                    INSERT INTO public.candidate_areas (
                        area_name, administrative_region, source_type, bounds_json, area_geom
                    ) VALUES (
                        :area_name, :administrative_region, 'buildable',
                        CAST(:bounds_json AS JSONB),
                        ST_GeomFromText(:geom_wkt, 4547)
                    )
                    ON CONFLICT (administrative_region, source_type)
                    DO UPDATE SET
                        area_name = EXCLUDED.area_name,
                        bounds_json = EXCLUDED.bounds_json,
                        area_geom = EXCLUDED.area_geom,
                        updated_at = CURRENT_TIMESTAMP
                    """
                ),
                {
                    "area_name": area_name,
                    "administrative_region": row["name"],
                    "bounds_json": json.dumps(
                        {
                            "left": float(bounds["min_lng"]),
                            "bottom": float(bounds["min_lat"]),
                            "right": float(bounds["max_lng"]),
                            "top": float(bounds["max_lat"]),
                        },
                        ensure_ascii=False,
                    ),
                    "geom_wkt": buildable["geom_wkt"],
                },
            )

    def _insert_grid_points_from_geometry(
        self,
        candidate_set_id: int,
        administrative_region: str,
        area_geom_wkt: str,
        spacing_meter: float,
    ) -> None:
        rows = (
            self.db.execute(
                text(
                    """
                WITH area AS (
                    SELECT ST_GeomFromText(:area_geom_wkt, 4547) AS geom
                ),
                extent AS (
                    SELECT
                        floor(ST_XMin(ST_Envelope(geom)) / :spacing_meter)::integer AS min_x_idx,
                        floor(ST_YMin(ST_Envelope(geom)) / :spacing_meter)::integer AS min_y_idx,
                        ceil(ST_XMax(ST_Envelope(geom)) / :spacing_meter)::integer AS max_x_idx,
                        ceil(ST_YMax(ST_Envelope(geom)) / :spacing_meter)::integer AS max_y_idx,
                        geom
                    FROM area
                ),
                grid_points AS (
                    SELECT
                        gx AS x_idx,
                        gy AS y_idx,
                        ST_SetSRID(
                            ST_MakePoint(
                                (gx + 0.5) * :spacing_meter,
                                (gy + 0.5) * :spacing_meter
                            ),
                            4547
                        ) AS geom
                    FROM extent,
                    generate_series(min_x_idx, max_x_idx) AS gx,
                    generate_series(min_y_idx, max_y_idx) AS gy
                )
                SELECT
                    row_number() OVER (ORDER BY x_idx, y_idx) AS source_id,
                    ST_X(ST_Transform(geom, 4326)) AS longitude,
                    ST_Y(ST_Transform(geom, 4326)) AS latitude
                FROM grid_points, extent
                WHERE ST_Intersects(geom, extent.geom)
                """
                ),
                {
                    "area_geom_wkt": area_geom_wkt,
                    "spacing_meter": spacing_meter,
                },
            )
            .mappings()
            .all()
        )

        for row in rows:
            longitude = float(row["longitude"])
            latitude = float(row["latitude"])
            self.db.execute(
                text(
                    """
                    INSERT INTO public.candidate_sites (
                        candidate_set_id, source_demand_id, name, source_type,
                        longitude, latitude, administrative_region, is_valid,
                        is_enabled, is_manual, geometry
                    ) VALUES (
                        :candidate_set_id, :source_demand_id, :name, 'grid',
                        :longitude, :latitude, :administrative_region, TRUE,
                        TRUE, FALSE, CAST(:geometry AS JSONB)
                    )
                    """
                ),
                {
                    "candidate_set_id": candidate_set_id,
                    "source_demand_id": int(row["source_id"]),
                    "name": f"网格候选点{int(row['source_id'])}",
                    "longitude": longitude,
                    "latitude": latitude,
                    "administrative_region": administrative_region,
                    "geometry": json.dumps(
                        {"type": "Point", "coordinates": [longitude, latitude]},
                        ensure_ascii=False,
                    ),
                },
            )

    def _build_grid_points(
        self,
        left: float,
        bottom: float,
        right: float,
        top: float,
        spacing: float,
    ) -> List[tuple[float, float]]:
        points: List[tuple[float, float]] = []
        longitude = left + spacing / 2
        while longitude < right:
            latitude = bottom + spacing / 2
            while latitude < top:
                points.append((round(longitude, 6), round(latitude, 6)))
                latitude += spacing
            longitude += spacing
        return points

    def _normalize_candidate_set_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        if row.get("parameters_json") and not isinstance(row["parameters_json"], dict):
            row["parameters_json"] = json.loads(row["parameters_json"])
        if row.get("bounds_json") and not isinstance(row["bounds_json"], dict):
            row["bounds_json"] = json.loads(row["bounds_json"])
        return row

    def _normalize_candidate_area_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        if row.get("bounds_json") and not isinstance(row["bounds_json"], dict):
            row["bounds_json"] = json.loads(row["bounds_json"])
        return row

    def _normalize_candidate_site_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        if row.get("geometry") and not isinstance(row["geometry"], dict):
            row["geometry"] = json.loads(row["geometry"])
        return row
