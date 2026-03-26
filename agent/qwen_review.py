"""
qwen_review.py
~~~~~~~~~~~~~~~~
使用阿里云通义千问对候选股票进行图表分析评分（OpenAI 兼容格式）。
继承自 BaseReviewer 基础架构。

用法：
    python agent/qwen_review.py
    python agent/qwen_review.py --config config/gemini_review.yaml

配置：
    默认读取 config/gemini_review.yaml。

环境变量：
    DASHSCOPE_API_KEY  —— 阿里云 DashScope API Key（必填）
    DASHSCOPE_BASE_URL —— 阿里云 DashScope 基础 URL（可选）

输出：
    ./data/review/{pick_date}/{code}.json   每支股票的评分 JSON
    ./data/review/{pick_date}/suggestion.json  汇总推荐建议
"""

import argparse
import base64
import os
import sys
import json
from pathlib import Path
from typing import Any

import yaml
from openai import OpenAI

from base_reviewer import BaseReviewer

# ────────────────────────────────────────────────
# 配置加载
# ────────────────────────────────────────────────
_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_CONFIG_PATH = _ROOT / "config" / "gemini_review.yaml"

DEFAULT_CONFIG: dict[str, Any] = {
    "candidates": "data/candidates/candidates_latest.json",
    "kline_dir": "data/kline",
    "output_dir": "data/review",
    "prompt_path": "agent/prompt.md",
    "model": "qwen-vl-max-latest",
    "request_delay": 5,
    "skip_existing": False,
    "suggest_min_score": 4.0,
}


def _resolve_cfg_path(path_like: str | Path, base_dir: Path = _ROOT) -> Path:
    p = Path(path_like)
    return p if p.is_absolute() else (base_dir / p)


def load_config(config_path: Path | None = None) -> dict[str, Any]:
    cfg_path = config_path or _DEFAULT_CONFIG_PATH
    if not cfg_path.exists():
        raise FileNotFoundError(f"找不到配置文件：{cfg_path}")

    with open(cfg_path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    cfg = {**DEFAULT_CONFIG, **raw}

    cfg["candidates"] = _resolve_cfg_path(cfg["candidates"])
    cfg["kline_dir"] = _resolve_cfg_path(cfg["kline_dir"])
    cfg["output_dir"] = _resolve_cfg_path(cfg["output_dir"])
    cfg["prompt_path"] = _resolve_cfg_path(cfg["prompt_path"])

    return cfg


class QwenReviewer(BaseReviewer):
    def __init__(self, config):
        super().__init__(config)
        
        api_key = os.environ.get("DASHSCOPE_API_KEY", "")
        if not api_key:
            print("[ERROR] 未找到环境变量 DASHSCOPE_API_KEY，请先设置后重试。", file=sys.stderr)
            sys.exit(1)
        
        base_url = os.environ.get("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
        
        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url,
        )

    def image_to_base64(self, path: Path) -> str:
        """将图片文件转为 base64 编码。"""
        data = path.read_bytes()
        return base64.b64encode(data).decode('utf-8')

    def review_stock(self, code: str, day_chart: Path, prompt: str) -> dict:
        """
        调用通义千问 API（OpenAI 兼容格式），对单支股票进行图表分析，返回解析后的 JSON 结果。
        """
        image_base64 = self.image_to_base64(day_chart)
        image_data_uri = f"data:image/jpeg;base64,{image_base64}"
        
        messages = [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": image_data_uri}},
                    {"type": "text", "text": f"股票代码：{code}\n\n请分析上述 K 线图，按照系统指令进行评分并输出 JSON。"}
                ]
            }
        ]

        response = self.client.chat.completions.create(
            model=self.config.get("model", "qwen-vl-max-latest"),
            messages=messages,
            temperature=0.2,
        )

        response_text = response.choices[0].message.content
        if not response_text:
            raise RuntimeError(f"千问返回空响应，无法解析 JSON（code={code}）")

        result = self.extract_json(response_text)
        result["code"] = code
        return result


def main():
    parser = argparse.ArgumentParser(description="通义千问图表复评")
    parser.add_argument(
        "--config",
        default=str(_DEFAULT_CONFIG_PATH),
        help="配置文件路径（默认 config/gemini_review.yaml）",
    )
    args = parser.parse_args()

    config = load_config(Path(args.config))
    reviewer = QwenReviewer(config)
    reviewer.run()


if __name__ == "__main__":
    main()
