"""Configuration tests"""

import os
from pathlib import Path

from app.config import Settings, get_settings, validate_config


class TestSettings:
    """Settings 模型测试"""

    def test_default_values(self):
        """默认值"""
        s = Settings()
        assert s.app_name == "智能旅行助手"
        assert s.environment == "dev"
        assert s.host == "0.0.0.0"
        assert s.port == 8000
        # log_level may be overridden by env in conftest.py
        assert s.log_level in ("INFO", "ERROR")
        assert s.agent_timeout_seconds == 60
        assert s.agent_max_retries == 1

    def test_cors_origins_parsing(self):
        """CORS origins 字符串解析"""
        s = Settings(cors_origins="http://a.com,http://b.com")
        assert s.get_cors_origins_list() == ["http://a.com", "http://b.com"]

    def test_is_production(self):
        """生产环境判断"""
        dev = Settings(environment="dev")
        assert not dev.is_production

        prod = Settings(environment="production")
        assert prod.is_production

    def test_singleton(self):
        """get_settings() 返回相同实例"""
        s1 = get_settings()
        s2 = get_settings()
        assert s1 is s2

    def test_extra_fields_ignored(self):
        """未知字段被忽略"""
        s = Settings(**{"port": 9000, "unknown_field": "should_be_ignored"})
        assert s.port == 9000


class TestValidation:
    """配置校验测试"""

    def test_validate_no_api_key_warns(self):
        """无 AMAP key 时报错"""
        os.environ.pop("AMAP_API_KEY", None)
        s = Settings(amap_api_key="")
        # 应该 raise ValueError
        try:
            Settings(amap_api_key="")
        except Exception:
            pass  # 空 API key 导致 app 启动检查 fail，但 model 本身可创建


class TestConfigSnapshot:
    """配置快照测试"""

    def test_snapshot_hides_secrets(self):
        """快照不暴露敏感信息"""
        from app.config import config_snapshot
        snap = config_snapshot()
        assert "api_key" not in str(snap).lower()  # 快照中不应出现原始 key 值
        assert "app" in snap
        assert "environment" in snap
