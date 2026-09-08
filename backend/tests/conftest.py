"""Pytest configuration"""

import os
import sys

# 确保 backend 目录在 sys.path 中
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 测试时使用内存数据库
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["ENVIRONMENT"] = "dev"
os.environ["LOG_LEVEL"] = "ERROR"
