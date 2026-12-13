from typing import Any

import httpx

from app.core.config import get_settings


class SuperMapClient:
    """统一管理对 SuperMap iServer REST 服务的访问。"""

    def __init__(self) -> None:
        self.settings = get_settings()

    async def check_service(self, service_url: str) -> dict[str, Any]:
        """
        检查指定 SuperMap 服务是否可访问。
        """
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.request_timeout_seconds
            ) as client:
                response = await client.get(
                    service_url,
                    params={"f": "json"},
                )

            return {
                "status": "up" if response.is_success else "down",
                "httpStatus": response.status_code,
                "url": service_url,
            }

        except httpx.TimeoutException:
            return {
                "status": "down",
                "reason": "timeout",
                "url": service_url,
            }

        except httpx.RequestError as exc:
            return {
                "status": "down",
                "reason": str(exc),
                "url": service_url,
            }

    async def check_all_services(self) -> dict[str, Any]:
        return {
            "mapService": await self.check_service(self.settings.supermap_map_url),
            "dataService": await self.check_service(self.settings.supermap_data_url),
            "spatialService": await self.check_service(
                self.settings.supermap_spatial_url
            ),
        }


supermap_client = SuperMapClient()
