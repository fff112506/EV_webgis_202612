import json
from typing import Any, Dict, List
from urllib.parse import quote

import httpx
from fastapi import HTTPException, status

from app.core.config import get_settings

settings = get_settings()


class SpatialClient:
    """SuperMap iServer 空间分析客户端。"""

    def __init__(self) -> None:
        self.base_url = settings.supermap_spatial_url.rstrip("/")
        self.transportation_base_url = settings.supermap_transportation_url.rstrip("/")
        self.dataset_name = settings.supermap_charging_station_dataset_name
        self.transportation_network_dataset = (
            settings.supermap_transportation_network_dataset
        )

    def _build_buffer_url(self) -> str:
        """
        构造数据集缓冲区分析地址。

        示例：
        .../spatialanalyst/datasets/
        cWH_POI_EV_1%40PostGIS_EV/buffer.rjson
        """
        encoded_dataset = quote(
            self.dataset_name,
            safe="",
        )

        return f"{self.base_url}/spatialanalyst/datasets/{encoded_dataset}/buffer.rjson"

    def _build_service_area_url(self) -> str:
        encoded_dataset = quote(
            self.transportation_network_dataset,
            safe="",
        )

        return (
            f"{self.transportation_base_url}"
            f"/networkanalyst/{encoded_dataset}/servicearea.json"
        )

    def _build_kernel_density_url(
        self,
        dataset_name: str,
    ) -> str:
        encoded_dataset = quote(
            dataset_name,
            safe="",
        )

        return (
            f"{self.base_url}"
            f"/spatialanalyst/datasets/"
            f"{encoded_dataset}/densityanalyst/kernel.json"
        )

    def build_dataset_info_url(
        self,
        datasource_name: str,
        dataset_name: str,
    ) -> str:
        return (
            f"{settings.supermap_data_url.rstrip('/')}"
            f"/data"
            f"/datasources/{quote(datasource_name, safe='')}"
            f"/datasets/{quote(dataset_name, safe='')}.json"
        )

    def build_dataset_image_url(
        self,
        datasource_name: str,
        dataset_name: str,
        width: int = 512,
        height: int = 512,
    ) -> str:
        return (
            f"{settings.supermap_data_url.rstrip('/')}"
            f"/data"
            f"/datasources/{quote(datasource_name, safe='')}"
            f"/datasets/{quote(dataset_name, safe='')}"
            f"/image.png?width={width}&height={height}"
        )

    async def create_dataset_buffer(
        self,
        attribute_filter: str,
        distance_meter: float,
        result_dataset_name: str,
        is_union: bool = True,
    ) -> Dict[str, Any]:
        """
        调用 SuperMap Dataset Buffer。

        参数：
        - attribute_filter：SuperMap 属性过滤条件
        - distance_meter：缓冲距离，单位为米
        - result_dataset_name：结果数据集名称
        - is_union：是否融合多个缓冲面
        """

        url = self._build_buffer_url()

        payload = {
            "isAttributeRetained": False,
            "isUnion": is_union,
            "bufferAnalystParameter": {
                "endType": "ROUND",
                "semicircleLineSegment": 20,
                "leftDistance": {
                    "value": distance_meter,
                },
                "rightDistance": {
                    "value": distance_meter,
                },
                "radiusUnit": "METER",
            },
            "filterQueryParameter": {
                "attributeFilter": attribute_filter,
            },
            "dataReturnOption": {
                "dataset": result_dataset_name,
                "dataReturnMode": "DATASET_ONLY",
                "expectCount": 1000,
                "deleteExistResultDataset": True,
            },
        }

        try:
            async with httpx.AsyncClient(
                timeout=settings.request_timeout_seconds,
                trust_env=False,
            ) as client:
                response = await client.post(
                    url,
                    params={
                        "returnContent": "true",
                        "asynchronousReturn": "false",
                    },
                    json=payload,
                    headers={
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                )

        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={
                    "message": "无法连接 SuperMap 空间分析服务",
                    "error": str(exc),
                },
            ) from exc

        if response.status_code not in (200, 201):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={
                    "message": "SuperMap Buffer 分析请求失败",
                    "supermap_status": response.status_code,
                    "supermap_response": response.text[:1000],
                    "request_url": str(response.request.url),
                },
            )

        try:
            result = response.json()
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={
                    "message": "SuperMap 返回结果不是有效 JSON",
                    "supermap_response": response.text[:1000],
                },
            ) from exc

        return {
            "request_url": str(response.request.url),
            "request_payload": payload,
            "supermap_result": result,
        }

    async def create_service_area(
        self,
        centers: List[Dict[str, float]],
        weights: List[float],
        weight_field_name: str,
        service_buffer_radius: float = 100.0,
    ) -> Dict[str, Any]:
        url = self._build_service_area_url()
        params = {
            "centers": json.dumps(
                centers,
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            "weights": json.dumps(
                weights,
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            "isFromCenter": "true",
            "isCenterMutuallyExclusive": "false",
            "isReturnComplexArea": "true",
            "serviceBufferRadius": str(service_buffer_radius),
            "parameter": json.dumps(
                {
                    "weightFieldName": weight_field_name,
                    "resultSetting": {
                        "returnEdgeFeatures": False,
                        "returnNodeFeatures": False,
                        "returnPathGuides": False,
                        "returnRoutes": False,
                    },
                },
                ensure_ascii=False,
                separators=(",", ":"),
            ),
        }

        try:
            async with httpx.AsyncClient(
                timeout=settings.request_timeout_seconds,
                trust_env=False,
            ) as client:
                response = await client.get(
                    url,
                    params=params,
                    headers={
                        "Accept": "application/json",
                    },
                )
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={
                    "message": "无法连接 SuperMap 路网分析服务",
                    "error": str(exc),
                },
            ) from exc

        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={
                    "message": "SuperMap Service Area 分析请求失败",
                    "supermap_status": response.status_code,
                    "supermap_response": response.text[:1000],
                    "request_url": str(response.request.url),
                },
            )

        try:
            result = response.json()
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={
                    "message": "SuperMap 路网分析返回结果不是有效 JSON",
                    "supermap_response": response.text[:1000],
                },
            ) from exc

        return {
            "request_url": str(response.request.url),
            "request_params": params,
            "supermap_result": result,
        }

    async def create_kernel_density(
        self,
        dataset_name: str,
        field_name: str,
        result_grid_name: str,
        target_datasource: str,
        search_radius: float = None,
        grid_resolution: float = None,
        bounds: Dict[str, Any] = None,
    ) -> Dict[str, Any]:
        url = self._build_kernel_density_url(dataset_name)

        payload: Dict[str, Any] = {
            "fieldName": field_name,
            "resultGridName": result_grid_name,
            "targetDatasource": target_datasource,
            "deleteExistResultDataset": True,
        }

        if search_radius is not None:
            payload["searchRadius"] = search_radius

        if grid_resolution is not None:
            payload["resultGridDatasetResolution"] = grid_resolution

        if bounds is not None:
            payload["bounds"] = bounds

        try:
            async with httpx.AsyncClient(
                timeout=settings.request_timeout_seconds,
                trust_env=False,
            ) as client:
                response = await client.post(
                    url,
                    params={
                        "returnContent": "true",
                        "asynchronousReturn": "false",
                    },
                    json=payload,
                    headers={
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                )
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={
                    "message": "无法连接 SuperMap 核密度分析服务",
                    "error": str(exc),
                },
            ) from exc

        try:
            result = response.json()
        except ValueError:
            result = {
                "raw_response": response.text[:1000],
            }

        return {
            "request_url": str(response.request.url),
            "request_payload": payload,
            "supermap_status": response.status_code,
            "supermap_result": result,
        }

    async def get_dataset_info(
        self,
        datasource_name: str,
        dataset_name: str,
    ) -> Dict[str, Any]:
        url = self.build_dataset_info_url(
            datasource_name=datasource_name,
            dataset_name=dataset_name,
        )

        try:
            async with httpx.AsyncClient(
                timeout=settings.request_timeout_seconds,
                trust_env=False,
            ) as client:
                response = await client.get(
                    url,
                    headers={"Accept": "application/json"},
                )
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={
                    "message": "无法连接 SuperMap Data 服务",
                    "error": str(exc),
                },
            ) from exc

        try:
            result = response.json()
        except ValueError:
            result = {
                "raw_response": response.text[:1000],
            }

        return {
            "request_url": str(response.request.url),
            "supermap_status": response.status_code,
            "supermap_result": result,
        }


spatial_client = SpatialClient()
