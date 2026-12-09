from fastapi import APIRouter

router = APIRouter(
    prefix="/api/v1",
    tags=["系统状态"],
)


@router.get("/health")
async def health_check() -> dict:
    """
    检查应用存活状态，不探测已退役的 SuperMap 服务。
    """
    return {
        "code": 0,
        "message": "success",
        "data": {
            "application": {
                "status": "up",
            },
        },
    }
