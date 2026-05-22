# MuseGent Makefile
# 提供常用命令的快捷方式

.PHONY: help install dev test run clean lint format

# 默认目标
help:
	@echo "MuseGent 开发命令"
	@echo ""
	@echo "可用命令："
	@echo "  make install    安装依赖"
	@echo "  make dev        开发模式运行 CLI"
	@echo "  make test       运行测试"
	@echo "  make run        运行 CLI"
	@echo "  make clean      清理缓存和临时文件"
	@echo "  make lint       代码检查"
	@echo "  make format     代码格式化"
	@echo "  make db         初始化数据库"
	@echo ""

# ===================
# 安装
# ===================

install:
	@echo "📦 安装依赖..."
	pip install -r requirements.txt
	@echo "✅ 安装完成"

# ===================
# 运行
# ===================

# 开发模式运行（带热重载）
dev:
	@echo "🚀 启动开发模式..."
	python -m musegent

# 生产模式运行
run:
	@echo "🚀 运行 MuseGent..."
	python -m musegent

# 交互式 REPL
repl:
	@echo "🎯 启动 MuseGent REPL..."
	python -m musegent repl

# ===================
# 数据库
# ===================

db:
	@echo "🗄️ 初始化数据库..."
	python -m musegent.storage.init
	@echo "✅ 数据库初始化完成"

db-reset:
	@echo "⚠️ 重置数据库..."
	python -c "from pathlib import Path; [p.unlink() for p in (Path('data/musegent.db'), Path('data/musegent.db-journal')) if p.exists()]"
	python -m musegent.storage.init
	@echo "✅ 数据库已重置"

# ===================
# 测试
# ===================

test:
	@echo "🧪 运行测试..."
	pytest tests/ -v

test-watch:
	@echo "🧪 运行测试（监视模式）..."
	pytest tests/ -v --watch

test-coverage:
	@echo "🧪 运行测试覆盖率..."
	pytest tests/ -v --cov=musegent --cov-report=html

# ===================
# 代码质量
# ===================

lint:
	@echo "🔍 代码检查..."
	ruff check musegent/
	@echo "✅ 检查完成"

format:
	@echo "🎨 代码格式化..."
	ruff format musegent/
	black musegent/
	@echo "✅ 格式化完成"

# ===================
# 清理
# ===================

clean:
	@echo "🧹 清理缓存..."
	@rm -rf __pycache__
	@rm -rf */__pycache__
	@rm -rf */*/__pycache__
	@rm -rf .pytest_cache
	@rm -rf .coverage
	@rm -rf htmlcov/
	@rm -rf *.egg-info
	@find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	@echo "✅ 清理完成"

# ===================
# 开发辅助
# ===================

# 创建测试数据
seed:
	@echo "🌱 创建测试数据..."
	python -m musegent.cli.seed
	@echo "✅ 测试数据创建完成"

# 查看日志
logs:
	@echo "📋 查看日志..."
	@tail -f logs/musegent.log

# 重启服务（杀死进程后启动）
restart:
	@pkill -f "python -m musegent" 2>/dev/null || true
	@sleep 1
	@make run

# ===================
# 构建
# ===================

build:
	@echo "📦 构建项目..."
	pyinstaller musegent.spec
	@echo "✅ 构建完成"

# ===================
# 演示
# ===================

# CLI 演示模式（带示例数据）
demo:
	@echo "🎬 启动演示模式..."
	@MUSEGENT_SEED_DATA=true python -m musegent
