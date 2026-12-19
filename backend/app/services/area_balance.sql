-- Wuhan administrative source, street/town scale. Rerun to publish a new source snapshot.
CREATE TABLE IF NOT EXISTS public.sd_area_versions (
    version text PRIMARY KEY,
    published_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    city_area_m2 double precision NOT NULL,
    covered_area_m2 double precision NOT NULL
);
CREATE TABLE IF NOT EXISTS public.sd_areas (
    version text NOT NULL REFERENCES public.sd_area_versions,
    area_id integer NOT NULL,
    name text NOT NULL CHECK (btrim(name) <> ''),
    geom geometry(MultiPolygon,32650) NOT NULL,
    PRIMARY KEY (version, area_id),
    CHECK (NOT ST_IsEmpty(geom) AND ST_IsValid(geom))
);
CREATE INDEX IF NOT EXISTS sd_areas_geom_idx ON public.sd_areas USING gist (geom);

CREATE TABLE IF NOT EXISTS public.sd_grid_versions (
    version text PRIMARY KEY,
    grid_size integer NOT NULL CHECK (grid_size > 0)
);
CREATE TABLE IF NOT EXISTS public.sd_grids (
    version text NOT NULL REFERENCES public.sd_grid_versions,
    grid_id text NOT NULL,
    geom geometry(MultiPolygon,32650) NOT NULL,
    PRIMARY KEY (version, grid_id)
);
CREATE INDEX IF NOT EXISTS sd_grids_geom_idx ON public.sd_grids USING gist (geom);

CREATE TABLE IF NOT EXISTS public.sd_area_grid_versions (
    area_version text NOT NULL REFERENCES public.sd_area_versions,
    grid_version text NOT NULL REFERENCES public.sd_grid_versions,
    PRIMARY KEY (area_version, grid_version)
);
CREATE TABLE IF NOT EXISTS public.sd_area_grids (
    area_version text NOT NULL,
    grid_version text NOT NULL,
    area_id integer NOT NULL,
    grid_id text NOT NULL,
    intersection_m2 double precision NOT NULL CHECK (intersection_m2 > 0),
    weight double precision NOT NULL CHECK (weight > 0 AND weight <= 1),
    PRIMARY KEY (area_version, grid_version, area_id, grid_id),
    FOREIGN KEY (area_version, grid_version) REFERENCES public.sd_area_grid_versions,
    FOREIGN KEY (area_version, area_id) REFERENCES public.sd_areas,
    FOREIGN KEY (grid_version, grid_id) REFERENCES public.sd_grids
);
CREATE INDEX IF NOT EXISTS sd_area_grids_grid_idx ON public.sd_area_grids (grid_version, grid_id);

CREATE TABLE IF NOT EXISTS public.sd_area_results (
    task_id text NOT NULL,
    area_version text NOT NULL REFERENCES public.sd_area_versions,
    district_scope integer NOT NULL DEFAULT 0,
    source_version text NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY (task_id, area_version, district_scope)
);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public'
                   AND table_name='sd_area_results' AND column_name='district_scope') THEN
        ALTER TABLE public.sd_area_results ADD COLUMN district_scope integer NOT NULL DEFAULT 0;
        ALTER TABLE public.sd_area_results DROP CONSTRAINT sd_area_results_pkey,
            ADD PRIMARY KEY (task_id, area_version, district_scope);
    END IF;
END $$;

CREATE TEMP TABLE sd_area_import ON COMMIT DROP AS
WITH city AS (
    SELECT ST_Union(ST_Transform(ST_MakeValid(geom),32650)) AS geom FROM public.wh_district
)
SELECT a.id AS area_id, btrim(a.name) AS name,
       ST_Multi(ST_CollectionExtract(ST_Intersection(
           ST_Transform(ST_MakeValid(a.geom),32650), city.geom),3)) AS geom
FROM public."cWH_administration" a CROSS JOIN city
WHERE a.fclass IN ('admin_level8', 'admin_level9') AND a.id NOT IN (63,94);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM sd_area_import) OR EXISTS (
        SELECT 1 FROM sd_area_import WHERE geom IS NULL OR ST_IsEmpty(geom)
            OR NOT ST_IsValid(geom) OR name IS NULL OR name = ''
    ) OR EXISTS (
        SELECT 1 FROM sd_area_import a JOIN sd_area_import b ON a.area_id < b.area_id
          AND a.geom && b.geom
        WHERE ST_Area(ST_Intersection(a.geom,b.geom)) > 0.01
    ) THEN
        RAISE EXCEPTION 'Missing, invalid or overlapping Wuhan analysis areas';
    END IF;
END $$;

WITH snapshot AS (
    SELECT md5(string_agg(jsonb_build_array(area_id,name,encode(ST_AsEWKB(geom),'hex'))::text,
                           ',' ORDER BY area_id)) AS version,
           ST_Area(ST_Union(geom)) AS covered_area_m2
    FROM sd_area_import
), published AS (
    INSERT INTO public.sd_area_versions (version, city_area_m2, covered_area_m2)
    SELECT version,
           (SELECT ST_Area(ST_Union(ST_Transform(ST_MakeValid(geom),32650))) FROM public.wh_district),
           covered_area_m2 FROM snapshot
    ON CONFLICT (version) DO UPDATE SET published_at = clock_timestamp()
    RETURNING version
)
INSERT INTO public.sd_areas (version,area_id,name,geom)
SELECT version,area_id,name,geom FROM published CROSS JOIN sd_area_import
ON CONFLICT (version,area_id) DO NOTHING;
