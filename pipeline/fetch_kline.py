from __future__ import annotations

import datetime as dt
import logging
import random
import sys
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Optional, Tuple
import os

import pandas as pd
import tushare as ts
import yaml
from tqdm import tqdm

warnings.filterwarnings("ignore")

# --------------------------- pandas 兼容补丁 --------------------------- #
import pandas as _pd

_orig_fillna = _pd.DataFrame.fillna

def _patched_fillna(self, value=None, *, method=None, axis=None, inplace=False, limit=None, **kwargs):
    if method is not None:
        if method == "ffill":
            result = self.ffill(axis=axis, inplace=inplace, limit=limit)
        elif method == "bfill":
            result = self.bfill(axis=axis, inplace=inplace, limit=limit)
        else:
            raise ValueError(f"Unsupported fillna method: {method}")
        return result
    return _orig_fillna(self, value, axis=axis, inplace=inplace, limit=limit, **kwargs)

_pd.DataFrame.fillna = _patched_fillna

_orig_series_fillna = _pd.Series.fillna

def _patched_series_fillna(self, value=None, *, method=None, axis=None, inplace=False, limit=None, **kwargs):
    if method is not None:
        if method == "ffill":
            result = self.ffill(axis=axis, inplace=inplace, limit=limit)
        elif method == "bfill":
            result = self.bfill(axis=axis, inplace=inplace, limit=limit)
        else:
            raise ValueError(f"Unsupported fillna method: {method}")
        return result
    return _orig_series_fillna(self, value, axis=axis, inplace=inplace, limit=limit, **kwargs)

_pd.Series.fillna = _patched_series_fillna

# --------------------------- 全局日志配置 --------------------------- #
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_LOG_DIR = _PROJECT_ROOT / "data" / "logs"

def _resolve_cfg_path(path_like: str | Path, base_dir: Path = _PROJECT_ROOT) -> Path:
    p = Path(path_like)
    return p if p.is_absolute() else (base_dir / p)

def _default_log_path() -> Path:
    today = dt.date.today().strftime("%Y-%m-%d")
    return _DEFAULT_LOG_DIR / f"fetch_{today}.log"

def setup_logging(log_path: Optional[Path] = None) -> None:
    if log_path is None:
        log_path = _default_log_path()
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(filename)s:%(lineno)d %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(log_path, mode="a", encoding="utf-8"),
        ],
    )

logger = logging.getLogger("fetch_from_stocklist")

# --------------------------- 限流/封禁处理配置 --------------------------- #
COOLDOWN_SECS = 600
BAN_PATTERNS = ("访问频繁", "请稍后", "超过频率", "频繁访问", "too many requests", "429", "forbidden", "403")

def _looks_like_ip_ban(exc: Exception) -> bool:
    msg = (str(exc) or "").lower()
    return any(pat in msg for pat in BAN_PATTERNS)

class RateLimitError(RuntimeError):
    pass

def _cool_sleep(base_seconds: int) -> None:
    jitter = random.uniform(0.9, 1.2)
    sleep_s = max(1, int(base_seconds * jitter))
    logger.warning("疑似被限流/封禁，进入冷却期 %d 秒...", sleep_s)
    time.sleep(sleep_s)

# --------------------------- K 线数据抓取 --------------------------- #
pro: Optional[ts.pro_api] = None

def set_api(session) -> None:
    global pro
    pro = session

def _to_ts_code(code: str) -> str:
    code = str(code).zfill(6)
    if code.startswith(("60", "68", "9")):
        return f"{code}.SH"
    elif code.startswith(("4", "8")):
        return f"{code}.BJ"
    else:
        return f"{code}.SZ"

def _get_kline_tushare(code: str, start: str, end: str) -> pd.DataFrame:
    ts_code = _to_ts_code(code)
    try:
        df = ts.pro_bar(ts_code=ts_code, adj="qfq", start_date=start, end_date=end, freq="D", api=pro)
    except Exception as e:
        if _looks_like_ip_ban(e):
            raise RateLimitError(str(e)) from e
        raise
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.rename(columns={"trade_date": "date", "vol": "volume"})[["date", "open", "close", "high", "low", "volume"]].copy()
    df["date"] = pd.to_datetime(df["date"])
    for c in ["open", "close", "high", "low", "volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.sort_values("date").reset_index(drop=True)

def validate(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return df
    df = df.drop_duplicates(subset="date").sort_values("date").reset_index(drop=True)
    if df["date"].isna().any():
        raise ValueError("存在缺失日期！")
    if (df["date"] > pd.Timestamp.today()).any():
        raise ValueError("数据包含未来日期，可能抓取错误！")
    return df

# --------------------------- 读取 stocklist & 过滤板块 --------------------------- #
def _filter_by_boards_stocklist(df: pd.DataFrame, exclude_boards: set[str]) -> pd.DataFrame:
    ts = df["ts_code"].astype(str).str.upper()
    num = ts.str.extract(r"(\d{6})", expand=False).str.zfill(6)
    mask = pd.Series(True, index=df.index)
    if "gem" in exclude_boards:
        mask &= ~((ts.str.endswith(".SZ")) & num.str.startswith(("300", "301")))
    if "star" in exclude_boards:
        mask &= ~((ts.str.endswith(".SH")) & num.str.startswith(("688",)))
    if "bj" in exclude_boards:
        mask &= ~((ts.str.endswith(".BJ")) | num.str.startswith(("4", "8")))
    return df[mask].copy()

def load_codes_from_stocklist(stocklist_csv: Path, exclude_boards: set[str]) -> List[str]:
    df = pd.read_csv(stocklist_csv)
    df = _filter_by_boards_stocklist(df, exclude_boards)
    codes = df["symbol"].astype(str).str.zfill(6).tolist()
    codes = list(dict.fromkeys(codes))
    logger.info("从 %s 读取到 %d 只股票（排除板块：%s）", stocklist_csv, len(codes), ",".join(sorted(exclude_boards)) or "无")
    return codes

# --------------------------- 增量更新：读取已有数据的最后日期 --------------------------- #
def _get_existing_last_date(csv_path: Path) -> Optional[str]:
    if not csv_path.exists():
        return None
    try:
        df_full = pd.read_csv(csv_path)
        if df_full.empty or "date" not in df_full.columns:
            return None
        last_date = pd.to_datetime(df_full["date"]).max()
        if pd.isna(last_date):
            return None
        return last_date.strftime("%Y%m%d")
    except Exception as e:
        logger.debug("%s 读取失败：%s", csv_path, e)
        return None

def _calc_fetch_range(code: str, out_dir: Path, cfg_start: str, cfg_end: str, incremental: bool, max_fetch_days: Optional[int]) -> Tuple[str, str, bool]:
    csv_path = out_dir / f"{code}.csv"
    if cfg_end.lower() == "today":
        end_date = dt.date.today().strftime("%Y%m%d")
    else:
        end_date = cfg_end
    if not incremental:
        return cfg_start, end_date, False
    existing_last = _get_existing_last_date(csv_path)
    if existing_last is None:
        logger.info("%s 无现有数据，执行全量抓取 (%s → %s)", code, cfg_start, end_date)
        return cfg_start, end_date, False
    if existing_last >= end_date:
        logger.debug("%s 数据已是最新 (最后日期：%s)，跳过", code, existing_last)
        return "", end_date, True
    existing_dt = dt.datetime.strptime(existing_last, "%Y%m%d")
    end_dt = dt.datetime.strptime(end_date, "%Y%m%d")
    days_to_fetch = (end_dt - existing_dt).days
    if max_fetch_days is not None and days_to_fetch > max_fetch_days:
        limited_start = (end_dt - dt.timedelta(days=max_fetch_days)).strftime("%Y%m%d")
        logger.warning("%s 缺失 %d 天数据，超过上限 %d 天，限制抓取范围：%s → %s", code, days_to_fetch, max_fetch_days, limited_start, end_date)
        return limited_start, end_date, True
    fetch_start = (existing_dt + dt.timedelta(days=1)).strftime("%Y%m%d")
    logger.info("%s 增量更新：%s → %s (缺失 %d 天)", code, fetch_start, end_date, days_to_fetch)
    return fetch_start, end_date, True

def _merge_kline(existing_df: pd.DataFrame, new_df: pd.DataFrame) -> pd.DataFrame:
    if existing_df is None or existing_df.empty:
        return new_df
    if new_df is None or new_df.empty:
        return existing_df
    combined = pd.concat([existing_df, new_df], ignore_index=True)
    combined = combined.drop_duplicates(subset="date").sort_values("date").reset_index(drop=True)
    return combined

# --------------------------- 单只抓取（增量合并保存） --------------------------- #
def fetch_one(code: str, cfg_start: str, cfg_end: str, out_dir: Path, incremental: bool, max_fetch_days: Optional[int]):
    csv_path = out_dir / f"{code}.csv"
    fetch_start, fetch_end, is_skip = _calc_fetch_range(code, out_dir, cfg_start, cfg_end, incremental, max_fetch_days)
    if is_skip and fetch_start == "":
        return
    existing_df = None
    if incremental and csv_path.exists():
        try:
            existing_df = pd.read_csv(csv_path)
            existing_df["date"] = pd.to_datetime(existing_df["date"])
        except Exception as e:
            logger.warning("%s 读取已有数据失败，将覆盖写入：%s", code, e)
            existing_df = None
    for attempt in range(1, 4):
        try:
            new_df = _get_kline_tushare(code, fetch_start, fetch_end)
            if new_df.empty:
                logger.debug("%s 无新数据。", code)
                if incremental and existing_df is not None:
                    return
                new_df = pd.DataFrame(columns=["date", "open", "close", "high", "low", "volume"])
            new_df = validate(new_df)
            if incremental and existing_df is not None and not existing_df.empty:
                final_df = _merge_kline(existing_df, new_df)
            else:
                final_df = new_df
            final_df.to_csv(csv_path, index=False)
            break
        except Exception as e:
            if _looks_like_ip_ban(e):
                logger.error(f"{code} 第 {attempt} 次抓取疑似被封禁，沉睡 {COOLDOWN_SECS} 秒")
                _cool_sleep(COOLDOWN_SECS)
            else:
                silent_seconds = 30 * attempt
                logger.info(f"{code} 第 {attempt} 次抓取失败，{silent_seconds} 秒后重试：{e}")
                time.sleep(silent_seconds)
    else:
        logger.error("%s 三次抓取均失败，已跳过！", code)

# --------------------------- 配置加载 --------------------------- #
_CONFIG_PATH = Path(__file__).parent.parent / "config" / "fetch_kline.yaml"

def _load_config(config_path: Path = _CONFIG_PATH) -> dict:
    if not config_path.exists():
        raise FileNotFoundError(f"找不到配置文件：{config_path}")
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    logger.info("已加载配置文件：%s", config_path.resolve())
    return cfg

# --------------------------- 主入口 --------------------------- #
def main(log_path: Optional[Path] = None):
    cfg = _load_config()
    if log_path is None:
        cfg_log = cfg.get("log")
        log_path = _resolve_cfg_path(cfg_log) if cfg_log else _default_log_path()
    setup_logging(log_path)
    logger.info("日志文件：%s", Path(log_path).resolve())
    os.environ["NO_PROXY"] = "api.waditu.com,.waditu.com,waditu.com"
    os.environ["no_proxy"] = os.environ["NO_PROXY"]
    ts_token = os.environ.get("TUSHARE_TOKEN")
    if not ts_token:
        raise ValueError("请先设置环境变量 TUSHARE_TOKEN，例如：export TUSHARE_TOKEN=你的 token")
    ts.set_token(ts_token)
    global pro
    pro = ts.pro_api()
    raw_start = str(cfg.get("start", "20190101"))
    raw_end = str(cfg.get("end", "today"))
    start = dt.date.today().strftime("%Y%m%d") if raw_start.lower() == "today" else raw_start
    end = dt.date.today().strftime("%Y%m%d") if raw_end.lower() == "today" else raw_end
    incremental = cfg.get("incremental", True)
    max_fetch_days_raw = cfg.get("max_fetch_days", 120)
    max_fetch_days = None if max_fetch_days_raw is None else int(max_fetch_days_raw)
    mode_str = "增量更新" if incremental else "全量覆盖"
    logger.info("更新模式：%s (最大补数据天数：%s)", mode_str, max_fetch_days if max_fetch_days else "无限制")
    out_dir = _resolve_cfg_path(cfg.get("out", "./data"))
    out_dir.mkdir(parents=True, exist_ok=True)
    stocklist_path = _resolve_cfg_path(cfg.get("stocklist", "./pipeline/stocklist_no_st.csv"))
    exclude_boards = set(cfg.get("exclude_boards") or [])
    codes = load_codes_from_stocklist(stocklist_path, exclude_boards)
    if not codes:
        logger.error("stocklist 为空或被过滤后无代码，请检查。")
        sys.exit(1)
    logger.info("开始抓取 %d 支股票 | 数据源:Tushare(日线,qfq) | 日期:%s → %s | 排除:%s | 模式:%s", len(codes), start, end, ",".join(sorted(exclude_boards)) or "无", mode_str)
    workers = int(cfg.get("workers", 8))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(fetch_one, code, start, end, out_dir, incremental, max_fetch_days) for code in codes]
        for _ in tqdm(as_completed(futures), total=len(futures), desc="下载进度"):
            pass
    logger.info("全部任务完成，数据已保存至 %s", out_dir.resolve())

if __name__ == "__main__":
    main()
