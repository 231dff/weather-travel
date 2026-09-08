"""数据模型定义"""

from typing import List, Optional, Union
from pydantic import BaseModel, Field, field_validator, model_validator
from datetime import date, datetime


# ============ 请求模型 ============

# 合法的旅行偏好标签
VALID_PREFERENCES = frozenset({
    "历史文化", "美食", "自然风光", "购物", "亲子游",
    "夜生活", "艺术", "户外运动", "休闲度假", "摄影",
})


class TripRequest(BaseModel):
    """旅行规划请求"""

    city: str = Field(
        ..., description="目的地城市", min_length=1, max_length=50, example="北京"
    )
    start_date: str = Field(..., description="开始日期 YYYY-MM-DD", example="2025-06-01")
    end_date: str = Field(..., description="结束日期 YYYY-MM-DD", example="2025-06-03")
    travel_days: int = Field(..., description="旅行天数", ge=1, le=30, example=3)
    transportation: str = Field(
        ..., description="交通方式",
        min_length=1, max_length=50,
        example="公共交通",
    )
    accommodation: str = Field(
        ..., description="住宿偏好",
        min_length=1, max_length=50,
        example="经济型酒店",
    )
    preferences: List[str] = Field(
        default=[], description="旅行偏好标签",
        max_length=10,
        example=["历史文化", "美食"],
    )
    free_text_input: Optional[str] = Field(
        default="", description="额外要求", max_length=2000,
        example="希望多安排一些博物馆",
    )

    @field_validator("start_date", "end_date")
    @classmethod
    def validate_date_format(cls, v: str) -> str:
        """校验日期格式为 YYYY-MM-DD"""
        try:
            datetime.strptime(v, "%Y-%m-%d")
        except ValueError:
            raise ValueError(f"日期格式错误: '{v}'，正确格式为 YYYY-MM-DD")
        return v

    @field_validator("preferences")
    @classmethod
    def validate_preferences(cls, v: list[str]) -> list[str]:
        """校验偏好标签，未知标签仅警告不报错"""
        for tag in v:
            if tag not in VALID_PREFERENCES:
                # 宽松处理：只记录警告，不拒绝请求
                import warnings
                warnings.warn(
                    f"未知偏好标签: '{tag}'，合法值: {sorted(VALID_PREFERENCES)}"
                )
        return v

    @model_validator(mode="after")
    def validate_dates_and_days(self):
        """校验日期范围与天数的逻辑一致性"""
        try:
            start = datetime.strptime(self.start_date, "%Y-%m-%d")
            end = datetime.strptime(self.end_date, "%Y-%m-%d")
        except ValueError:
            return self  # 格式错误已在 field_validator 中处理

        if end < start:
            raise ValueError(
                f"结束日期 ({self.end_date}) 不能早于开始日期 ({self.start_date})"
            )

        # 计算实际天数差
        actual_days = (end - start).days + 1  # 包含首尾两天
        if self.travel_days != actual_days:
            raise ValueError(
                f"旅行天数 ({self.travel_days}) 与日期范围 ({self.start_date} ~ {self.end_date}) "
                f"不一致，实际为 {actual_days} 天"
            )

        # 检查不超过 30 天
        if actual_days > 30:
            raise ValueError(f"单次旅行最多支持 30 天，当前为 {actual_days} 天")

        return self

    class Config:
        json_schema_extra = {
            "example": {
                "city": "北京",
                "start_date": "2025-06-01",
                "end_date": "2025-06-03",
                "travel_days": 3,
                "transportation": "公共交通",
                "accommodation": "经济型酒店",
                "preferences": ["历史文化", "美食"],
                "free_text_input": "希望多安排一些博物馆",
            }
        }


class POISearchRequest(BaseModel):
    """POI搜索请求"""
    keywords: str = Field(..., min_length=1, max_length=100, description="搜索关键词", example="故宫")
    city: str = Field(..., min_length=1, max_length=50, description="城市", example="北京")
    citylimit: bool = Field(default=True, description="是否限制在城市范围内")


class RouteRequest(BaseModel):
    """路线规划请求"""
    origin_address: str = Field(..., min_length=1, max_length=200, description="起点地址")
    destination_address: str = Field(..., min_length=1, max_length=200, description="终点地址")
    origin_city: Optional[str] = Field(default=None, max_length=50, description="起点城市")
    destination_city: Optional[str] = Field(default=None, max_length=50, description="终点城市")
    route_type: str = Field(
        default="walking",
        description="路线类型",
        pattern="^(walking|driving|transit)$",
    )


# ============ 响应模型 ============

class Location(BaseModel):
    """地理位置"""
    longitude: float = Field(..., ge=-180, le=180, description="经度")
    latitude: float = Field(..., ge=-90, le=90, description="纬度")


class Attraction(BaseModel):
    """景点信息"""
    name: str = Field(..., min_length=1, description="景点名称")
    address: str = Field(default="", description="地址")
    location: Location = Field(..., description="经纬度坐标")
    visit_duration: int = Field(..., ge=0, description="建议游览时间(分钟)")
    description: str = Field(default="", description="景点描述")
    category: Optional[str] = Field(default="景点", description="景点类别")
    rating: Optional[float] = Field(default=None, ge=0, le=5, description="评分")
    photos: Optional[List[str]] = Field(default_factory=list, description="景点图片URL列表")
    poi_id: Optional[str] = Field(default="", description="POI ID")
    image_url: Optional[str] = Field(default=None, description="图片URL")
    ticket_price: int = Field(default=0, ge=0, description="门票价格(元)")


class Meal(BaseModel):
    """餐饮信息"""
    type: str = Field(..., description="餐饮类型: breakfast/lunch/dinner/snack")
    name: str = Field(..., min_length=1, description="餐饮名称")
    address: Optional[str] = Field(default=None, description="地址")
    location: Optional[Location] = Field(default=None, description="经纬度坐标")
    description: Optional[str] = Field(default=None, description="描述")
    estimated_cost: int = Field(default=0, ge=0, description="预估费用(元)")


class Hotel(BaseModel):
    """酒店信息"""
    name: str = Field(..., min_length=1, description="酒店名称")
    address: str = Field(default="", description="酒店地址")
    location: Optional[Location] = Field(default=None, description="酒店位置")
    price_range: str = Field(default="", description="价格范围")
    rating: str = Field(default="", description="评分")
    distance: str = Field(default="", description="距离景点距离")
    type: str = Field(default="", description="酒店类型")
    estimated_cost: int = Field(default=0, ge=0, description="预估费用(元/晚)")


class DayPlan(BaseModel):
    """单日行程"""
    date: str = Field(..., description="日期 YYYY-MM-DD")
    day_index: int = Field(..., ge=0, description="第几天(从0开始)")
    description: str = Field(default="", description="当日行程描述")
    transportation: str = Field(default="", description="交通方式")
    accommodation: str = Field(default="", description="住宿")
    hotel: Optional[Hotel] = Field(default=None, description="推荐酒店")
    attractions: List[Attraction] = Field(default=[], description="景点列表")
    meals: List[Meal] = Field(default=[], description="餐饮列表")


class WeatherInfo(BaseModel):
    """天气信息"""
    date: str = Field(..., description="日期 YYYY-MM-DD")
    day_weather: str = Field(default="", description="白天天气")
    night_weather: str = Field(default="", description="夜间天气")
    day_temp: int = Field(default=0, description="白天温度(°C)")
    night_temp: int = Field(default=0, description="夜间温度(°C)")
    wind_direction: str = Field(default="", description="风向")
    wind_power: str = Field(default="", description="风力")

    @field_validator("day_temp", "night_temp", mode="before")
    @classmethod
    def parse_temperature(cls, v):
        """解析温度，移除 °C / ℃ 等单位"""
        if isinstance(v, str):
            v = v.replace("°C", "").replace("℃", "").replace("°", "").strip()
            try:
                return int(float(v))
            except ValueError:
                return 0
        if isinstance(v, float):
            return int(v)
        return v


class Budget(BaseModel):
    """预算信息"""
    total_attractions: int = Field(default=0, ge=0, description="景点门票总费用")
    total_hotels: int = Field(default=0, ge=0, description="酒店总费用")
    total_meals: int = Field(default=0, ge=0, description="餐饮总费用")
    total_transportation: int = Field(default=0, ge=0, description="交通总费用")
    total: int = Field(default=0, ge=0, description="总费用")


class TripPlan(BaseModel):
    """旅行计划"""
    city: str = Field(..., description="目的地城市")
    start_date: str = Field(..., description="开始日期")
    end_date: str = Field(..., description="结束日期")
    days: List[DayPlan] = Field(..., description="每日行程")
    weather_info: List[WeatherInfo] = Field(default=[], description="天气信息")
    overall_suggestions: str = Field(default="", description="总体建议")
    budget: Optional[Budget] = Field(default=None, description="预算信息")


class TripPlanResponse(BaseModel):
    """旅行计划响应"""
    success: bool = Field(..., description="是否成功")
    message: str = Field(default="", description="消息")
    data: Optional[TripPlan] = Field(default=None, description="旅行计划数据")


class POIInfo(BaseModel):
    """POI信息"""
    id: str = Field(..., description="POI ID")
    name: str = Field(..., description="名称")
    type: str = Field(..., description="类型")
    address: str = Field(..., description="地址")
    location: Location = Field(..., description="经纬度坐标")
    tel: Optional[str] = Field(default=None, description="电话")


class POISearchResponse(BaseModel):
    """POI搜索响应"""
    success: bool = Field(..., description="是否成功")
    message: str = Field(default="", description="消息")
    data: List[POIInfo] = Field(default=[], description="POI列表")


class RouteInfo(BaseModel):
    """路线信息"""
    distance: float = Field(..., ge=0, description="距离(米)")
    duration: int = Field(..., ge=0, description="时间(秒)")
    route_type: str = Field(..., description="路线类型")
    description: str = Field(..., description="路线描述")


class RouteResponse(BaseModel):
    """路线规划响应"""
    success: bool = Field(..., description="是否成功")
    message: str = Field(default="", description="消息")
    data: Optional[RouteInfo] = Field(default=None, description="路线信息")


class WeatherResponse(BaseModel):
    """天气查询响应"""
    success: bool = Field(..., description="是否成功")
    message: str = Field(default="", description="消息")
    data: List[WeatherInfo] = Field(default=[], description="天气信息")
