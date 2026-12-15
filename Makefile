SHELL := /bin/bash
VENV := .venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip

.PHONY: help install dev api worker frontend test lint contract frontend-build migrate up down logs clean e2e e2e-install

help:
	@echo "AIGEO 常用命令："
	@echo "  make install         安装后端(venv)与前端依赖"
	@echo "  make dev             本地一键启动 API + Worker + 前端(5173)"
	@echo "  make test            运行后端测试(含契约一致性)"
	@echo "  make lint            ruff 检查"
	@echo "  make contract        校验 contracts/openapi.yaml"
	@echo "  make migrate         迁移数据库到最新结构(Alembic)"
	@echo "  make frontend-build  前端类型检查与生产构建"
	@echo "  make e2e-install     安装 Playwright 与 Chromium"
	@echo "  make e2e             起 API+Worker+前端+样本站跑端到端测试"
	@echo "  make up              docker compose 一键起全栈(前端 8080)"
	@echo "  make down            停止并移除容器"

install:
	python3 -m venv $(VENV)
	$(PIP) install -U pip
	$(PIP) install -e "packages/backend[dev]"
	npm --prefix packages/frontend install

dev:
	bash scripts/dev.sh

api:
	cd packages/backend && ../../$(PY) -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

worker:
	cd packages/backend && ../../$(PY) -m app.worker

frontend:
	npm --prefix packages/frontend run dev

test:
	cd packages/backend && ../../$(PY) -m pytest -q

lint:
	cd packages/backend && ../../$(VENV)/bin/ruff check app tests

contract:
	$(PY) scripts/validate_contract.py

migrate:
	cd packages/backend && ../../$(PY) -m app.db.init

frontend-build:
	npm --prefix packages/frontend run build

e2e-install:
	npm install
	npx playwright install chromium

e2e:
	npm run e2e

up:
	@bash scripts/check-deploy-env.sh
	docker compose up --build -d
	@echo "前端: http://localhost:8080  后端健康: http://localhost:8000/api/v1/health"

down:
	docker compose down

logs:
	docker compose logs -f api worker

clean:
	rm -rf data packages/frontend/dist .pytest_cache packages/backend/.pytest_cache packages/backend/.ruff_cache
