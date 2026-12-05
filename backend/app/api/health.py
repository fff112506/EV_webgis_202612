from fastapi import APIRouter

from app.gateways.supermap_client import supermap_client

router = APIRouter(
    prefix="/api/v1",
    tags=["系统状态"],
)


@router.get("/health")
async def health_check() -> dict:
    """
    检查 FastAPI 和 SuperMap 服务状态。
    """
    supermap_status = await supermap_client.check_all_services()

    all_supermap_up = all(
        item.get("status") == "up" for item in supermap_status.values()
    )

    return {
        "code": 0,
        "message": "success",
        "data": {
            "application": {
                "status": "up",
            },
            "supermap": {
                "status": "up" if all_supermap_up else "partial",
                "services": supermap_status,
            },
        },
    }
