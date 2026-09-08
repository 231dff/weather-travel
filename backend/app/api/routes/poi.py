"""POI相关API路由"""

from fastapi import APIRouter, HTTPException, Query
from loguru import logger
from ...services.amap_service import get_amap_service
from ...services.unsplash_service import get_unsplash_service

router = APIRouter(prefix="/poi", tags=["POI"])


@router.get(
    "/detail/{poi_id}",
    summary="获取POI详情",
    description="根据POI ID获取详细信息,包括图片",
)
async def get_poi_detail(poi_id: str):
    """获取POI详情"""
    try:
        amap_service = get_amap_service()
        result = amap_service.get_poi_detail(poi_id)

        return {
            "success": True,
            "message": "获取POI详情成功",
            "data": result,
        }

    except Exception:
        logger.exception(f"获取POI详情失败: id={poi_id}")
        raise HTTPException(status_code=500, detail="获取POI详情失败")


@router.get(
    "/search",
    summary="搜索POI",
    description="根据关键词搜索POI",
)
async def search_poi(
    keywords: str = Query(..., description="搜索关键词"),
    city: str = Query("北京", description="城市名称"),
):
    """搜索POI"""
    try:
        amap_service = get_amap_service()
        result = amap_service.search_poi(keywords, city)

        return {
            "success": True,
            "message": "搜索成功",
            "data": result,
        }

    except Exception:
        logger.exception(f"搜索POI失败: keywords={keywords}")
        raise HTTPException(status_code=500, detail="搜索POI失败")


@router.get(
    "/photo",
    summary="获取景点图片",
    description="根据景点名称从Unsplash获取图片",
)
async def get_attraction_photo(name: str):
    """获取景点图片"""
    try:
        unsplash_service = get_unsplash_service()

        photo_url = await unsplash_service.get_photo_url(f"{name} China landmark")
        if not photo_url:
            photo_url = await unsplash_service.get_photo_url(name)

        return {
            "success": True,
            "message": "获取图片成功",
            "data": {
                "name": name,
                "photo_url": photo_url,
            },
        }

    except Exception:
        logger.exception(f"获取景点图片失败: name={name}")
        raise HTTPException(status_code=500, detail="获取景点图片失败")
