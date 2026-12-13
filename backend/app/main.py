from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from legacy.main import router as legacy_router

from app.api.administrative_regions import (
    router as administrative_regions_router,
)
from app.api.charging_stations import (
    router as charging_stations_router,
)
from app.api.community import router as community_router
from app.api.coverage import router as coverage_router
from app.api.demand import router as demand_router
from app.api.health import router as health_router
from app.api.operations import router as operations_router
from app.api.siting import router as siting_router
from app.api.spatiotemporal import router as spatiotemporal_router
from app.api.station_input import router as station_input_router
from app.api.supply_demand import router as supply_demand_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="城市智慧充电桩",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5500",
        "http://127.0.0.1:5500",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(legacy_router)
app.include_router(health_router)
app.include_router(operations_router)
app.include_router(administrative_regions_router)
app.include_router(charging_stations_router)
app.include_router(community_router)
app.include_router(coverage_router)
app.include_router(demand_router)
app.include_router(siting_router)
app.include_router(spatiotemporal_router)
app.include_router(station_input_router)
app.include_router(supply_demand_router)


@app.get("/api/health", tags=["系统状态"])
def application_health() -> dict:
    return {"status": "up"}


frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if frontend_dist.is_dir():
    @app.get("/", include_in_schema=False)
    def main_page() -> FileResponse:
        return FileResponse(frontend_dist / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/analysis/", include_in_schema=False)
    @app.get("/analysis/index.html", include_in_schema=False)
    def analysis_page() -> FileResponse:
        return FileResponse(
            frontend_dist / "analysis" / "index.html",
            headers={"Cache-Control": "no-store"},
        )

    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
else:

    @app.get("/")
    def root() -> dict:
        return {
            "name": settings.app_name,
            "docs": "/docs",
            "frontend": "Run npm run build in frontend",
        }
