# -*- coding: utf-8 -*-
"""【DEPRECATED 2026-11-27】取数已统一到 scripts/etl.py（元数据驱动，支持全量/增量/指定指标）。本脚本仅作历史参考，勿用于日常更新。
申万二级行业「站上60日均线」行业占比（市场宽度指标）

用 WindPy 取全部申万二级行业指数（801xxx.SI，124个）的全历史收盘价，
逐日算 60 日均线，再按交易日统计：收盘价 > MA60 的行业数 ÷ 有效行业数 × 100。

为什么用行业指数而非全市场个股
--------------------------------
- 全A约5900只个股逐只拉日K会触发东财风控限流；二级行业指数仅124个，走 WindPy
  本地接口，批量取数（每批60个）几秒完成，彻底绕开网络限流。
- 行业指数是行业代表，站上60日线的行业占比同样能反映市场宽度，且比个股占比
  更平滑、更能反映"普涨/结构分化"。

口径说明
--------
- 样本：全部申万二级行业指数（代码清单 data/source/sw2_codes.json，由用户提供的
  Wind 导出 Excel 提取）。
- 分母：当日有有效收盘价、满 60 个历史点、且最近 60 日价格有变动的行业数
  （排除 Wind 停止更新的僵尸行业）。
- MA：60 个交易日简单移动平均，用滑动窗口 sum(window)/60 计算，避免累积误差。
- 起点：跟随行业指数可用历史（Wind 回溯至 1990），实际输出从首个满 60 日
  的交易日起。
- 行业指数本身是 Wind 回溯拟合的历史序列，早期数值仅供趋势参考。

输出 data/source/ma60_breadth.json：
  {"meta":{...}, "dates":[...], "values":[...占比%], "above":[...家数], "total":[...有效家数]}

用法
----
  python scripts/fetch_ma60_breadth.py            # 拉取并计算
"""
import argparse
import json
import math
import os
import sys
import time
from datetime import date

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(BASE, "data", "source")
CODES_FILE = os.path.join(SRC_DIR, "sw2_codes.json")
OUT = os.path.join(SRC_DIR, "ma60_breadth.json")
WIND_PATH = r"D:\Wind\Wind.NET.Client\WindNET\x64"
BEGIN = "1990-01-01"
MA = 60
BATCH = 60


def connect():
    if WIND_PATH not in sys.path:
        sys.path.insert(0, WIND_PATH)
    from WindPy import w
    r = w.start()
    if getattr(r, "ErrorCode", -1) != 0:
        raise SystemExit("WindPy 启动失败，请确认 Wind 终端已打开")
    return w


def load_codes():
    """从用户提供的 Wind 导出清单读取申万二级行业代码。"""
    if not os.path.exists(CODES_FILE):
        raise SystemExit("缺少 %s" % CODES_FILE)
    raw = json.load(open(CODES_FILE, encoding="utf-8"))
    codes = [r["code"] if isinstance(r, dict) else r for r in raw]
    print("[codes] 读取 %d 个二级行业指数（来自 %s）" % (len(codes), CODES_FILE), flush=True)
    return codes


def fetch_closes(w, codes):
    """批量取全历史收盘价：{code: [[date, close], ...]}。"""
    series = {}
    t0 = time.time()
    for k in range(0, len(codes), BATCH):
        chunk = codes[k:k + BATCH]
        x = w.wsd(",".join(chunk), "close", BEGIN, date.today().isoformat(), "")
        if x.ErrorCode != 0:
            print("  批次 %d 失败 ErrorCode=%s" % (k // BATCH, x.ErrorCode), flush=True)
            continue
        times = [t.strftime("%Y-%m-%d") for t in x.Times] if x.Times else []
        for i, c in enumerate(x.Codes):
            pairs = []
            for j, d in enumerate(times):
                v = x.Data[i][j]
                if v is not None and not (isinstance(v, float) and math.isnan(v)):
                    pairs.append([d, float(v)])
            if pairs:
                series[c] = pairs
        print("  批次 %d/%d 完成 | %d/%d | %.1fs" %
              (k // BATCH + 1, (len(codes) + BATCH - 1) // BATCH,
               len(series), len(codes), time.time() - t0), flush=True)
    return series


def accumulate(series):
    """逐行业滑动窗口累加 above/total（与 db_update.derive_ma60 口径一致）。"""
    above, total = {}, {}
    for code, pairs in series.items():
        pairs.sort(key=lambda x: x[0])
        window = []
        for d, v in pairs:
            window.append(v)
            if len(window) > MA:
                window.pop(0)
            if len(window) < MA:
                continue
            # 排除最近 MA 日价格完全不动的僵尸行业（Wind 停止更新）
            if len(set(window)) <= 1:
                continue
            total[d] = total.get(d, 0) + 1
            if v > sum(window) / MA:
                above[d] = above.get(d, 0) + 1
    return above, total


def main():
    w = connect()
    codes = load_codes()
    print("[fetch] 批量取 %d 个行业指数的全历史收盘价…" % len(codes), flush=True)
    series = fetch_closes(w, codes)
    print("[calc] 计算站上%d日线的行业占比…" % MA, flush=True)
    above, total = accumulate(series)

    dates = sorted(total)
    # 当天可能没有任何行业站上 MA60（0%），above 里没有该日期的键，用 get 兜底
    values = [round(above.get(d, 0) / total[d] * 100, 2) for d in dates]
    above_arr = [above.get(d, 0) for d in dates]
    total_arr = [total[d] for d in dates]

    payload = {
        "meta": {
            "generatedAt": date.today().isoformat(),
            "note": "申万二级行业站上60日均线占比；WindPy行业指数收盘价自算",
            "source": "Wind 申万二级行业指数（801xxx.SI，124个）自算",
            "ma": MA,
            "industryCount": len(series),
        },
        "dates": dates,
        "values": values,
        "above": above_arr,
        "total": total_arr,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    print("[out] %s  %d bytes" % (OUT, os.path.getsize(OUT)), flush=True)
    print("[result] %d 个交易日：%s → %s" % (len(dates), dates[0], dates[-1]), flush=True)
    print("  最新：站上 %d / 有效 %d = %s%%" %
          (above_arr[-1], total_arr[-1], values[-1]), flush=True)


if __name__ == "__main__":
    main()
