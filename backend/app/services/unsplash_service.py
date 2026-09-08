"""Unsplash图片服务"""

import httpx
from typing import List, Optional
from loguru import logger
from ..config import get_settings


class UnsplashService:
    """Unsplash图片服务类"""

    def __init__(self):
        settings = get_settings()
        self.access_key = settings.unsplash_access_key
        self.base_url = "https://api.unsplash.com"

    async def search_photos(self, query: str, per_page: int = 5) -> list[dict]:
        """搜索图片"""
        if not self.access_key:
            logger.debug("Unsplash Access Key 未配置，跳过图片搜索")
            return []

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(
                    f"{self.base_url}/search/photos",
                    params={
                        "query": query,
                        "per_page": per_page,
                        "client_id": self.access_key,
                    },
                )
                response.raise_for_status()
                data = response.json()

            results = data.get("results", [])
            photos = []
            for photo in results:
                photos.append({
                    "id": photo.get("id"),
                    "url": photo.get("urls", {}).get("regular"),
                    "thumb": photo.get("urls", {}).get("thumb"),
                    "description": photo.get("description") or photo.get("alt_description"),
                    "photographer": photo.get("user", {}).get("name"),
                })

            logger.debug(f"Unsplash 搜索成功: query={query}, results={len(photos)}")
            return photos

        except Exception:
            logger.exception(f"Unsplash 搜索失败: query={query}")
            return []

    async def get_photo_url(self, query: str) -> Optional[str]:
        """获取单张图片URL"""
        photos = await self.search_photos(query, per_page=1)
        if photos:
            return photos[0].get("url")
        return None


# 全局服务实例
_unsplash_service: Optional[UnsplashService] = None


def get_unsplash_service() -> UnsplashService:
    """获取Unsplash服务实例(单例模式)"""
    global _unsplash_service
    if _unsplash_service is None:
        _unsplash_service = UnsplashService()
    return _unsplash_service
