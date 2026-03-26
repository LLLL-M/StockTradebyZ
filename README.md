# AgentTrader

一个面向 A 股的半自动选股项目：

- 使用 Tushare 拉取股票日线数据
- 用量化规则做初选（目前只实现了B1选股）
- 导出候选股票 K 线图
- 调用 Gemini 对图表进行 AI 复评打分

---

## 更新说明

- 推翻了旧版选股模式（各式各样的B1太麻烦了）
- 新加入了AI看图打分精选功能（是的，不用再自己看图了）
- 目前只支持B1选股，后续Z哥讲了砖型图10张图后，会更新砖型图精选

---

## 1. 项目流程

完整流程对应 [run_all.py](run_all.py)：

1. 下载 K 线数据（pipeline.fetch_kline）
2. 量化初选（pipeline.cli preselect）
3. 导出候选图表（dashboard/export_kline_charts.py）
4. Gemini 复评（agent/gemini_review.py）
5. 打印推荐结果（读取 suggestion.json）

输出主链路：

- data/raw：原始日线 CSV
- data/candidates：初选候选列表
- data/kline/日期：候选图表
- data/review/日期：AI 单股评分与汇总建议

---

## 2. 目录说明

- [pipeline](pipeline)：数据抓取与量化初选
- [dashboard](dashboard)：看盘界面与图表导出
- [agent](agent)：LLM 评审逻辑（Gemini）
- [config](config)：抓取、初选、Gemini 复评配置
- [data](data)：运行数据与结果
- [run_all.py](run_all.py)：全流程一键入口

---

## 3. 快速开始（一键跑通）

### 3.1 Clone 项目

~~~bash
git clone https://github.com/SebastienZh/StockTradebyZ
cd StockTradebyZ
~~~

### 3.2 安装依赖

~~~bash
pip install -r requirements.txt
~~~

### 3.3 设置环境变量

#### 方法一：使用 .env 配置文件（推荐）

复制 `.env.example` 文件并填写您的 API 密钥：

```bash
cp .env.example .env
# 编辑 .env 文件，填入您的 API 密钥
```

.env 文件内容示例：
```env
# Tushare API Token for stock data
TUSHARE_TOKEN=your_tushare_token_here

# Qwen API Configuration for AI analysis  
QWEN_API_KEY=your_qwen_api_key_here
QWEN_API_URL=https://coding.dashscope.aliyuncs.com/v1
```

#### 方法二：直接设置环境变量

**Linux/macOS:**
```bash
export TUSHARE_TOKEN="your_tushare_token"
export QWEN_API_KEY="your_qwen_api_key"
export QWEN_API_URL="https://coding.dashscope.aliyuncs.com/v1"
```

**Windows PowerShell:**
```powershell
[Environment]::SetEnvironmentVariable("TUSHARE_TOKEN", "your_tushare_token", "User")
[Environment]::SetEnvironmentVariable("QWEN_API_KEY", "your_qwen_api_key", "User")
[Environment]::SetEnvironmentVariable("QWEN_API_URL", "https://coding.dashscope.aliyuncs.com/v1", "User")
```

写入后请重开终端，环境变量才会在新会话中生效。

### 3.4 运行项目

#### 方法一：使用启动脚本（推荐）

项目提供了便捷的启动脚本 `start.sh`：

```bash
# 完整运行（默认）
./start.sh

# 仅拉取数据
./start.sh --fetch-only

# 跳过数据拉取，直接进行分析
./start.sh --skip-fetch

# 从指定步骤开始（1-4）
./start.sh --start-from 3
```

#### 方法二：直接运行 Python 脚本

在项目根目录执行：

```bash
python3 run_all.py
```

常用参数：

```bash
python3 run_all.py --skip-fetch
python3 run_all.py --start-from 3
```

参数说明：

- --skip-fetch：跳过数据下载，直接进入初选
- --start-from N：从第 N 步开始执行（1 到 4）

---

## 4. 分步运行攻略

### 步骤 1：拉取 K 线

~~~bash
python -m pipeline.fetch_kline
~~~

配置见 [config/fetch_kline.yaml](config/fetch_kline.yaml)：

- start、end：抓取区间
- stocklist：股票池文件
- exclude_boards：排除板块（gem、star、bj）
- out：输出目录（默认 data/raw）
- workers：并发线程数

### 步骤 2：量化初选

~~~bash
python -m pipeline.cli preselect
~~~

可选参数示例：

~~~bash
python -m pipeline.cli preselect --date 2026-03-13
python -m pipeline.cli preselect --config config/rules_preselect.yaml --data data/raw
~~~

规则配置见 [config/rules_preselect.yaml](config/rules_preselect.yaml)。

### 步骤 3：导出候选图表

~~~bash
python dashboard/export_kline_charts.py
~~~

输出到 data/kline/选股日期，图像命名为 代码_day.jpg。

### 步骤 4：Qwen 图表复评

~~~bash
python agent/qwen_review.py
~~~

可选参数示例：

~~~bash
python agent/gemini_review.py --config config/gemini_review.yaml
~~~

配置见 [config/gemini_review.yaml](config/gemini_review.yaml)。

读取候选与图表后，输出：

- data/review/日期/代码.json
- data/review/日期/suggestion.json

---

## 5. 关键配置建议

### 6.1 抓取层

- 首次全量抓取建议 workers 设小一些（如 4 到 8）
- 若遇到频率限制，降低并发并重试

### 6.2 初选层

- top_m 决定流动性股票池大小
- b1.enabled、brick.enabled 控制策略开关
- 可先只开一个策略做回放验证

### 6.3 复评层

在 [config/gemini_review.yaml](config/gemini_review.yaml) 中可调整：

- model：模型名称（当前配置为 qwen3.5-plus）
- request_delay：调用间隔（防限流）
- skip_existing：是否断点续跑
- suggest_min_score：推荐分数门槛

**注意：** 项目已从 Gemini 迁移到 Qwen 模型，请确保配置了正确的 Qwen API 密钥。

---

## 6. 输出结果解读

### 候选文件

[data/candidates/candidates_latest.json](data/candidates/candidates_latest.json)

- pick_date：选股日期
- candidates：候选列表（含 code、strategy、close 等）

### 复评汇总

data/review/日期/suggestion.json

- recommendations：最终推荐（按分数排序）
- excluded：未达门槛代码
- min_score_threshold：推荐门槛

---

## 7. 常见问题

### Q1：fetch_kline 报 token 错误

- 检查 TUSHARE_TOKEN 是否已设置
- 确认 token 有效且账号权限正常

### Q2：导出图表时报 write_image 错误

- 确认已安装 kaleido
- 重新安装：pip install -U kaleido

### Q3：Qwen 运行失败

- 检查 QWEN_API_KEY 和 QWEN_API_URL 是否正确设置
- 观察是否命中限流，可提高 request_delay
- 确认 API 密钥是否有足够的配额

### Q4：没有候选股票

- 检查 data/raw 是否有最新数据
- 放宽初选阈值（如 B1 或 Brick 参数）
- 检查 pick_date 是否在有效交易日

---

## License

本项目采用 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) 协议发布。

- 允许：学习、研究、非商业用途的使用与分发
- 禁止：任何形式的商业使用、出售或以盈利为目的的部署
- 要求：转载或引用须注明原作者与来源

Copyright © 2026 SebastienZh. All rights reserved.
