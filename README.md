<p align="center">
  <img src="https://img.shields.io/badge/AutoGen-多智能体-4E5D94?logo=python" alt="AutoGen">
  <img src="https://img.shields.io/badge/FastAPI-异步后端-009688" alt="FastAPI">
  <img src="https://img.shields.io/badge/Vue_3-TypeScript-4FC08D?logo=vue.js" alt="Vue 3">
  <img src="https://img.shields.io/badge/高德地图-REST_API-2E8B57" alt="AMap">
  <img src="https://img.shields.io/badge/Docker-Ready-2496ED?logo=docker" alt="Docker">
  <img src="https://img.shields.io/badge/Tests-81_passed-success?logo=pytest" alt="Tests">
  <img src="https://img.shields.io/badge/SSE-流式生成-FF6B6B" alt="SSE">
</p>

# ✈️ 智能旅行助手

基于 **AutoGen 多智能体框架** 的智能旅行规划系统。四个专业 Agent 协同工作，自动搜索景点、查询天气、推荐酒店并整合生成结构化旅行计划，通过 **SSE 流式** 实时推送进度。

> 企业级可靠性工程实践：以「Agent = LLM + 上下文 + 工具 + 约束 + 验证 + 纠正」为核心，将多智能体系统从「能跑」做到「可信、可观测、可降级」。

## ✨ 核心特性

- 🤖 **四 Agent 协同规划** — 景点搜索 / 天气查询 / 酒店推荐 / 行程规划，独立 executor 并行执行
- 🗺️ **高德地图深度集成** — 直接调用高德 Web 服务 REST API（POI 搜索、天气、地理编码、路线规划）
- ⚡ **并行与限流** — `asyncio.gather` 并行三个无依赖步骤，Semaphore 控制 LLM 并发，防止触发限流
- 🔄 **SSE 流式进度** — 每步完成即推送，前端真实进度条替代假动画
- 🎨 **现代化前端** — Vue 3 + TypeScript + Vite + Ant Design Vue，支持中英双语、图片/PDF 导出
- 🛡️ **企业级可靠性** — 熔断器、指数退避重试、每步独立降级、PII 脱敏、确定性输出校验
- 📈 **可观测性** — Prometheus 指标、JSONL 轨迹审计、深度健康检查、熔断器状态端点

## 🏗️ 技术栈

| 层 | 技术 |
|------|------|
| **AI 框架** | AutoGen（AssistantAgent ×4 + UserProxyAgent function calling） |
| **后端** | FastAPI + Uvicorn + Pydantic v2 + SQLAlchemy 2.0（异步） |
| **前端** | Vue 3 + TypeScript + Vite 6 + Ant Design Vue + Pinia |
| **数据** | SQLite（开发）/ PostgreSQL（生产）+ Redis 缓存（内存降级） |
| **可观测** | Loguru 结构化日志 + Prometheus + JSONL 轨迹 |
| **工程化** | Docker 多阶段构建 + GitHub Actions CI + Makefile |

## 🧠 多智能体架构

```
                    用户请求
                       │
             ┌─────────┴─────────┐
             │   asyncio.gather  │  ← 并行执行（Semaphore 限流）
             ├────────┬──────────┤
       景点搜索专家  天气查询专家  酒店推荐专家
      search_poi_tool get_weather_tool search_poi_tool
             └────────┴──────────┘
                       │ 结构化交接（JSON，非裸文本）
                       ▼
               行程规划专家
                       │ 输出结构化校验
                       ▼
               TripPlan（JSON）
```

## 🛡️ 企业级亮点

按 **Harness 工程** 原则加固，让 LLM 输出「可信、可控、可追溯」：

| 层级 | 机制 |
|------|------|
| **上下文** | 流程驱动提示词 + Agent 间结构化交接（JSON）+ 运行状态栏 |
| **工具** | 原生 function calling，消除正则解析与提示注入面 |
| **约束** | 输入侧护栏（长度/控制字符）+ 输出侧 PII 脱敏 |
| **验证** | 确定性输出校验（天数/预算/三餐/坐标），不信任 LLM 文本 |
| **纠正** | 熔断器（连续失败断电）+ 指数退避重试 + 每步独立降级 |
| **可观测** | JSONL 轨迹持久化 + 熔断器/轨迹审计端点 + Prometheus |

**性能优化**（低延迟设计）：
- 三步独立搜索并行化，端到端耗时从 `3×` 降到 `≈1×` 单步
- 高德 POI/天气/adcode 三级 TTL 缓存 + 计划结果缓存（Redis + 内存降级）
- Redis 故障冷却机制，宕机时零等待降级内存，避免隐性超时

## 🚀 快速开始

### Docker 一键部署（推荐）

```bash
# 配置环境变量
cp backend/.env.example backend/.env   # 填入 LLM_API_KEY / AMAP_API_KEY

# 构建并启动
docker compose up -d --build
```

| 服务 | 地址 |
|------|------|
| 前端页面 | http://localhost:80 |
| 后端 API | http://localhost:8000 |
| API 文档 | http://localhost:8000/docs |
| Prometheus | http://localhost:8000/metrics |

### 本地开发

```bash
# 后端
cd backend && pip install -r requirements.txt && python run.py

# 前端
cd frontend && npm install && npm run dev   # http://localhost:5173
```

## 📝 环境变量

| 变量 | 必填 | 说明 |
|------|------|------|
| `LLM_API_KEY` | ✅ | LLM API 密钥（OpenAI 兼容协议） |
| `LLM_BASE_URL` | ✅ | LLM 服务地址（如 DashScope） |
| `LLM_MODEL_ID` | ✅ | 模型名称 |
| `AMAP_API_KEY` | ✅ | 高德 Web 服务密钥 |
| `DATABASE_URL` | ⬜ | 留空默认 SQLite；生产填 PostgreSQL |
| `REDIS_URL` | ⬜ | 留空使用内存缓存 |

完整配置见 [`backend/.env.example`](backend/.env.example)。

## 📄 API 概览

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/trip/plan` | 生成旅行计划（非流式） |
| POST | `/api/trip/plan/stream` | 生成旅行计划（SSE 流式） |
| GET | `/api/trip/history` | 历史计划列表 |
| GET | `/api/map/poi` · `/api/map/weather` | 地图/天气服务 |
| POST | `/api/map/route` | 路线规划 |
| GET | `/api/trip/circuit-breaker` | 熔断器状态审计 |
| GET | `/api/trip/trajectory/{run_id}` | 运行轨迹回放 |

完整接口见 Swagger：`http://localhost:8000/docs`。

## 🧪 测试

```bash
cd backend && pytest tests/ -v    # 81 passed
```

## 📜 许可

CC BY-NC-SA 4.0

---

**智能旅行助手** — 让旅行计划简单而智能 🌈
