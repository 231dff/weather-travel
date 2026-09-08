"""高德地图服务封装 — AutoGen 版：直接调用高德 Web 服务 REST API

原先通过旧框架的 MCPTool（uvx amap-mcp-server 子进程）获取数据；
迁移到 AutoGen 后改为直接调用高德开放平台 Web 服务 REST API（httpx），
彻底移除对旧框架的运行时依赖。

`search_poi_tool` / `get_weather_tool`（见文件末尾）暴露为纯 Python 函数，
供 AutoGen register_function 注册为 Agent 可调用的工具。
"""

import json
import threading
import time
from typing import Dict, Any, Optional
import httpx
from loguru import logger
from ..config import get_settings


_AMAP_BASE = "https://restapi.amap.com/v3"


class _TTLCache:
    """线程安全的简易 TTL 缓存，用于缓存高德 API 响应，减少重复外呼。

    高德调用发生在 AutoGen 工具执行线程（线程池）中，因此这里用 threading.Lock
    而非 asyncio；值只存不可变快照（list/dict 的拷贝由调用方负责）。
    """

    def __init__(self, max_size: int = 1024):
        self._store: dict[str, tuple[Any, float]] = {}
        self._max_size = max_size
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            value, expiry = entry
            if time.time() > expiry:
                del self._store[key]
                return None
            return value

    def set(self, key: str, value: Any, ttl: float):
        with self._lock:
            if len(self._store) >= self._max_size:
                oldest = min(self._store.keys(), key=lambda k: self._store[k][1])
                del self._store[oldest]
            self._store[key] = (value, time.time() + ttl)


class AmapService:
    """高德地图服务封装类 — 所有方法返回结构化的 dict"""

    def __init__(self):
        self.api_key = get_settings().amap_api_key
        self._client = httpx.Client(timeout=15.0)
        # POI / 天气数据变化很慢，缓存命中即可跳过整个 HTTP 往返
        self._poi_cache = _TTLCache()
        self._weather_cache = _TTLCache()
        self._adcode_cache = _TTLCache()

    # ==================== 底层 HTTP 调用 ====================

    def _call(self, path: str, params: dict) -> dict:
        """调用高德 Web 服务 API，返回解析后的 JSON 对象。"""
        params = {**params, "key": self.api_key}
        url = f"{_AMAP_BASE}/{path}"
        resp = self._client.get(url, params=params)
        resp.raise_for_status()
        return resp.json()

    # ==================== POI 搜索 ====================

    def search_poi(
        self,
        keywords: str,
        city: str,
        citylimit: bool = True,
        offset: int = 10,
    ) -> list[dict]:
        """
        搜索 POI（兴趣点）

        Returns:
            [
              {
                "id": "B0FFF...",
                "name": "故宫",
                "type": "风景名胜",
                "address": "北京市东城区...",
                "location": {"longitude": 116.397, "latitude": 39.916},
                "tel": "010-..."
              },
              ...
            ]
        """
        try:
            cache_key = f"{keywords}|{city}|{citylimit}|{offset}"
            cached = self._poi_cache.get(cache_key)
            if cached is not None:
                return cached

            data = self._call("place/text", {
                "keywords": keywords,
                "city": city,
                "citylimit": "true" if citylimit else "false",
                "offset": str(offset),
            })
            logger.debug(f"POI 搜索: keywords={keywords}, city={city}")
            result = self._extract_poi_list(data)
            self._poi_cache.set(cache_key, result, ttl=1800)  # 30 分钟
            return result

        except Exception:
            logger.exception(f"POI 搜索失败: keywords={keywords}, city={city}")
            return []

    # ==================== 天气查询 ====================

    def get_weather(self, city: str) -> list[dict]:
        """
        查询城市天气

        Returns:
            [
              {
                "date": "2025-06-01",
                "day_weather": "晴",
                "night_weather": "多云",
                "day_temp": 25,
                "night_temp": 15,
                "wind_direction": "南风",
                "wind_power": "1-3级"
              },
              ...
            ]
        """
        try:
            cached = self._weather_cache.get(city)
            if cached is not None:
                return cached

            adcode = self._city_to_adcode(city)
            data = self._call("weather/weatherInfo", {
                "city": adcode or city,
                "extensions": "all",
            })
            logger.debug(f"天气查询: city={city}")
            result = self._extract_weather_list(data)
            self._weather_cache.set(city, result, ttl=1800)  # 30 分钟
            return result

        except Exception:
            logger.exception(f"天气查询失败: city={city}")
            return []

    def _city_to_adcode(self, city: str) -> Optional[str]:
        """城市名 → adcode（天气 API 需要行政区划编码）。"""
        cached = self._adcode_cache.get(city)
        if cached is not None:
            return cached

        geo = self._call("geocode/geo", {"address": city})
        codes = geo.get("geocodes") or []
        result: Optional[str] = None
        if isinstance(codes, list) and codes and isinstance(codes[0], dict):
            result = codes[0].get("adcode")
        # adcode 基本不变，缓存 24 小时
        self._adcode_cache.set(city, result, ttl=86400)
        return result

    # ==================== 路线规划 ====================

    def plan_route(
        self,
        origin_address: str,
        destination_address: str,
        origin_city: Optional[str] = None,
        destination_city: Optional[str] = None,
        route_type: str = "walking",
    ) -> Dict[str, Any]:
        """
        规划路线

        Returns:
            {"distance": 1200.5, "duration": 900, "route_type": "walking", "description": "..."}
        """
        try:
            origin = self._address_to_lnglat(origin_address, origin_city)
            destination = self._address_to_lnglat(destination_address, destination_city)
            if not origin or not destination:
                logger.warning("路线规划：地址地理编码失败")
                return {}

            route_map = {
                "walking": ("direction/walking", {}),
                "driving": ("direction/driving", {"extensions": "base"}),
                "transit": ("direction/transit/integrated", {}),
            }
            path, extra = route_map.get(route_type, route_map["walking"])
            params = {
                "origin": origin,
                "destination": destination,
                **extra,
            }
            if route_type == "transit":
                # 公交路径规划需要城市编码
                params["city"] = self._city_to_adcode(origin_city or "") or ""
                params["cityd"] = self._city_to_adcode(destination_city or "") or ""

            data = self._call(path, params)
            logger.debug(f"路线规划: {origin_address} → {destination_address}, type={route_type}")
            return self._extract_route_info(data, route_type)

        except Exception:
            logger.exception(f"路线规划失败: {origin_address} → {destination_address}")
            return {}

    def _address_to_lnglat(self, address: str, city: Optional[str] = None) -> Optional[str]:
        """地址 → "lng,lat" 字符串（方向 API 需要）。"""
        params: dict = {"address": address}
        if city:
            params["city"] = city
        geo = self._call("geocode/geo", params)
        codes = geo.get("geocodes") or []
        if isinstance(codes, list) and codes and isinstance(codes[0], dict):
            return codes[0].get("location")
        return None

    # ==================== 地理编码 ====================

    def geocode(self, address: str, city: Optional[str] = None) -> Optional[dict]:
        """
        地理编码（地址 → 坐标）

        Returns:
            {"longitude": 116.397, "latitude": 39.916}
        """
        try:
            params: dict = {"address": address}
            if city:
                params["city"] = city

            data = self._call("geocode/geo", params)
            return self._extract_location(data)

        except Exception:
            logger.exception(f"地理编码失败: address={address}")
            return None

    # ==================== POI 详情 ====================

    def get_poi_detail(self, poi_id: str) -> Dict[str, Any]:
        """获取 POI 详情"""
        try:
            data = self._call("place/detail", {"id": poi_id})
            return data if isinstance(data, dict) else {}

        except Exception:
            logger.exception(f"POI 详情获取失败: id={poi_id}")
            return {}

    # ==================== 结果 → Schema 映射 ====================

    @staticmethod
    def _extract_poi_list(data: dict | list) -> list[dict]:
        """从高德响应中提取 POI 列表"""
        items = []

        # 高德 API: {"status": "1", "pois": [...]}
        if isinstance(data, dict):
            pois = data.get("pois") or data.get("results") or data.get("data") or []
            if isinstance(pois, list):
                items = pois
            elif isinstance(data.get("poi"), dict):
                items = [data["poi"]]
            else:
                # 可能整个 dict 就是一个 POI
                if "name" in data and "location" in data:
                    items = [data]

        if isinstance(data, list):
            items = data

        return [
            {
                "id": str(p.get("id", "")),
                "name": str(p.get("name", "未知")),
                "type": str(p.get("type", "")),
                "address": str(p.get("address", "")),
                "location": {
                    "longitude": float(p.get("location", "0,0").split(",")[0])
                    if isinstance(p.get("location"), str)
                    else float(p.get("location", {}).get("longitude", p.get("location", {}).get("lng", 0))),
                    "latitude": float(p.get("location", "0,0").split(",")[1])
                    if isinstance(p.get("location"), str)
                    else float(p.get("location", {}).get("latitude", p.get("location", {}).get("lat", 0))),
                },
                "tel": p.get("tel") or p.get("phone") or "",
            }
            for p in items
            if isinstance(p, dict) and "name" in p
        ]

    @staticmethod
    def _extract_weather_list(data: dict | list) -> list[dict]:
        """从高德响应中提取天气列表"""
        items = []

        if isinstance(data, dict):
            # 高德天气 API: {"forecasts": [{"casts": [...]}]}
            forecasts = data.get("forecasts") or data.get("forecast") or []
            if isinstance(forecasts, list):
                for f in forecasts:
                    if isinstance(f, dict):
                        casts = f.get("casts") or []
                        if isinstance(casts, list):
                            items.extend(casts)
            # 另一个可能的结构: {"lives": [...]}
            lives = data.get("lives") or []
            if isinstance(lives, list):
                items.extend(lives)

        if isinstance(data, list):
            items = data

        return [
            {
                "date": str(w.get("date", "")),
                "day_weather": str(w.get("dayweather", w.get("day_weather", ""))),
                "night_weather": str(w.get("nightweather", w.get("night_weather", ""))),
                "day_temp": _parse_int(w.get("daytemp", w.get("day_temp", 0))),
                "night_temp": _parse_int(w.get("nighttemp", w.get("night_temp", 0))),
                "wind_direction": str(w.get("daywind", w.get("wind_direction", ""))),
                "wind_power": str(w.get("daypower", w.get("wind_power", ""))),
            }
            for w in items
            if isinstance(w, dict) and "date" in w
        ]

    @staticmethod
    def _extract_route_info(data: dict | list, route_type: str) -> dict:
        """从高德响应中提取路线信息"""
        route = data
        if isinstance(data, dict):
            # 高德路线 API: {"route": {"paths": [{"distance": ..., "duration": ...}]}}
            r = data.get("route") or data
            paths = r.get("paths") or []
            route = paths[0] if paths else r

        if isinstance(data, list):
            route = data[0] if data else {}

        if not isinstance(route, dict):
            return {}

        return {
            "distance": float(route.get("distance", 0)),
            "duration": int(route.get("duration", 0)),
            "route_type": route_type,
            "description": str(route.get("instruction", route.get("description", ""))),
        }

    @staticmethod
    def _extract_location(data: dict | list) -> Optional[dict]:
        """从高德响应中提取经纬度"""
        loc = data
        if isinstance(data, dict):
            # 高德地理编码: {"geocodes": [{"location": "116.397,39.916"}]}
            codes = data.get("geocodes") or []
            if isinstance(codes, list) and codes:
                loc = codes[0]
            else:
                loc = data

        if isinstance(data, list):
            loc = data[0] if data else {}

        if not isinstance(loc, dict):
            return None

        location_str = loc.get("location", "")
        if isinstance(location_str, str) and "," in location_str:
            parts = location_str.split(",")
            return {"longitude": float(parts[0]), "latitude": float(parts[1])}

        if isinstance(location_str, dict):
            return {
                "longitude": float(location_str.get("longitude", location_str.get("lng", 0))),
                "latitude": float(location_str.get("latitude", location_str.get("lat", 0))),
            }

        return None


def _parse_int(value: Any) -> int:
    """安全地将值转为 int"""
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        cleaned = value.replace("°C", "").replace("℃", "").replace("°", "").strip()
        try:
            return int(float(cleaned))
        except ValueError:
            return 0
    return 0


# ---- 全局服务实例 ----

_amap_service: "Optional[AmapService]" = None


def get_amap_service() -> AmapService:
    """获取高德地图服务实例（单例）"""
    global _amap_service
    if _amap_service is None:
        _amap_service = AmapService()
    return _amap_service


# ==================== AutoGen 工具函数 ====================
#
# AutoGen 通过 register_function 把「返回 JSON 字符串」的普通函数注册为
# Agent 可调用的工具。这里暴露两个与旧 MCP 工具等价的模块级函数，
# 供 trip_planner_agent 的 UserProxyAgent 注册使用。

def search_poi_tool(keywords: str, city: str, offset: int = 10) -> str:
    """搜索城市内的 POI（景点/酒店等兴趣点）。

    Args:
        keywords: 搜索关键词，如「故宫」「经济型酒店」「美食」。
        city: 城市名，如「北京」。
        offset: 返回条数上限，默认 10。

    Returns:
        一个 JSON 数组字符串，每项含 name/address/type/location/tel 字段。
    """
    results = get_amap_service().search_poi(keywords, city, offset=offset)
    return json.dumps(results, ensure_ascii=False)


def get_weather_tool(city: str) -> str:
    """查询城市天气预报。

    Args:
        city: 城市名，如「北京」。

    Returns:
        一个 JSON 数组字符串，每项含 date/day_weather/night_weather/
        day_temp/night_temp/wind_direction/wind_power 字段。
    """
    results = get_amap_service().get_weather(city)
    return json.dumps(results, ensure_ascii=False)
