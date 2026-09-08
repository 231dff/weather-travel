# 智能旅行助手 (Smart Travel Planner)

.PHONY: help dev install test lint clean docker-build docker-up docker-down

help: ## 显示帮助信息
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

# ---- 开发 ----

dev: ## 启动开发服务器（后端 + 前端）
	@echo "Starting backend..."
	cd backend && uvicorn app.api.main:app --reload --host 0.0.0.0 --port 8000 &
	@echo "Starting frontend..."
	cd frontend && npm run dev

backend-dev: ## 只启动后端
	cd backend && uvicorn app.api.main:app --reload --host 0.0.0.0 --port 8000

frontend-dev: ## 只启动前端
	cd frontend && npm run dev

# ---- 依赖 ----

install: ## 安装所有依赖
	cd backend && pip install -r requirements.txt
	cd frontend && npm install

install-backend: ## 只安装后端依赖
	cd backend && pip install -r requirements.txt

install-frontend: ## 只安装前端依赖
	cd frontend && npm install

# ---- 测试 ----

test: ## 运行后端测试
	cd backend && python -m pytest -v

test-coverage: ## 运行测试 + 覆盖率
	cd backend && python -m pytest --cov=app --cov-report=term-missing

# ---- 代码质量 ----

lint: ## 运行 lint 检查
	cd backend && ruff check app/

format: ## 自动格式化
	cd backend && ruff format app/

check: lint format ## 运行所有质量检查

# ---- Docker ----

docker-build: ## 构建 Docker 镜像
	docker build -f backend/Dockerfile -t trip-planner-backend .
	docker build -f frontend/Dockerfile -t trip-planner-frontend .

docker-up: ## 启动 Docker 服务
	docker-compose up -d

docker-down: ## 停止 Docker 服务
	docker-compose down

docker-logs: ## 查看 Docker 日志
	docker-compose logs -f

# ---- 数据库 ----

db-init: ## 初始化数据库表
	cd backend && python -c "import asyncio; from app.core.database import init_db; asyncio.run(init_db()); print('DB initialized')"

db-shell: ## 打开数据库 shell (SQLite)
	sqlite3 backend/data/trip_planner.db

# ---- 清理 ----

clean: ## 清理构建产物
	find backend -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find backend -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
	rm -rf frontend/dist 2>/dev/null || true
	rm -rf backend/logs 2>/dev/null || true
