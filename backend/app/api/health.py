from fastapi import APIRouter

router = APIRouter(
    prefix="/api/v1",
    tags=["系统状态"],
)


@router.get("/health")
async def health_check() -> dict:
    """
    只检查应用存活状态，不探测外部 GIS 服务。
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
