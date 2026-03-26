#!/bin/bash

# StockTradeZ 启动脚本
# 作者: Cline
# 日期: 2026-03-26

set -e  # 遇到错误时退出

echo "🚀 启动 StockTradeZ 量化交易系统"
echo "====================================="

# 检查是否在正确的目录
if [ ! -f "run_all.py" ]; then
    echo "❌ 错误: 请在 StockTradeZ 项目根目录下运行此脚本"
    exit 1
fi

# 检查 Python 3 是否可用
if ! command -v python3 &> /dev/null; then
    echo "❌ 错误: 未找到 Python 3，请先安装 Python 3.8+"
    exit 1
fi

# 加载环境变量
if [ -f ".env" ]; then
    echo "📁 加载环境配置文件 .env"
    export $(grep -v '^#' .env | xargs)
else
    echo "⚠️  警告: 未找到 .env 配置文件"
    echo "   请确保已设置以下环境变量:"
    echo "   - TUSHARE_TOKEN (Tushare API token)"
    echo "   - QWEN_API_KEY (Qwen API key)"
    echo "   - QWEN_API_URL (Qwen API URL)"
fi

# 检查必要的环境变量
if [ -z "$TUSHARE_TOKEN" ]; then
    echo "❌ 错误: 未设置 TUSHARE_TOKEN 环境变量"
    echo "   请在 .env 文件中添加您的 Tushare API token"
    exit 1
fi

echo "✅ 环境变量检查通过"
echo "   - Tushare Token: 已配置"
if [ -n "$QWEN_API_KEY" ]; then
    echo "   - Qwen API Key: 已配置"
else
    echo "   - Qwen API Key: 未配置 (可选)"
fi

# 安装依赖（如果需要）
if [ ! -d "venv" ]; then
    echo "📦 安装项目依赖..."
    python3 -m pip install -r requirements.txt --user
fi

echo "====================================="
echo "🔧 运行选项:"
echo "1. 完整运行 (默认): ./start.sh"
echo "2. 仅拉取数据: ./start.sh --fetch-only"
echo "3. 跳过数据拉取: ./start.sh --skip-fetch"
echo "4. 从指定步骤开始: ./start.sh --start-from N"
echo "====================================="

# 解析命令行参数
FETCH_ONLY=false
SKIP_FETCH=false
START_FROM=1

while [[ $# -gt 0 ]]; do
    case $1 in
        --fetch-only)
            FETCH_ONLY=true
            shift
            ;;
        --skip-fetch)
            SKIP_FETCH=true
            START_FROM=2
            shift
            ;;
        --start-from)
            START_FROM="$2"
            shift 2
            ;;
        *)
            echo "未知参数: $1"
            exit 1
            ;;
    esac
done

# 运行相应的命令
if [ "$FETCH_ONLY" = true ]; then
    echo "📈 仅拉取最新股票数据..."
    python3 -m pipeline.fetch_kline
elif [ "$SKIP_FETCH" = true ]; then
    echo "⚡ 跳过数据拉取，从步骤 $START_FROM 开始..."
    python3 run_all.py --start-from $START_FROM
else
    echo "🎯 运行完整流程..."
    python3 run_all.py
fi

echo "====================================="
echo "✅ StockTradeZ 执行完成！"
