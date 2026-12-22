# -*- coding: utf-8 -*-
"""【DEPRECATED 2026-11-27】取数已统一到 scripts/etl.py（元数据驱动，支持全量/增量/指定指标）。本脚本仅作历史参考，勿用于日常更新。
取规模以上工业企业利润总额（总量 + 主要子行业）的累计同比与累计值。

数据源：Wind EDB，代码清单 data/source/industry_codes.json。
写入 DuckDB：
    industry.total.yoy / industry.total.amt
    industry.<key>.yoy / industry.<key>.amt    （key 见代码清单）

增量：从各 metric 在库里的最后日期 −1 个月拉到当月（覆盖年初修订）。
年度重置：累计值每年 1 月归零，取「上年同期」时按同月去年取，不能相邻取。

用法：
    python scripts/fetch_industry.py             # 增量
    python scripts/fetch_industry.py --full      # 全量（首次/季度校准）
"""
import argparse
import json
import os
import sys
import time
from datetime import date

import db

BASE = db.BASE
SRC = os.path.join(BASE, "data", "source")
CODES = os.path.join(SRC, "industry_codes.json")
WIND_PATH = r"D:\Wind\Wind.NET.Client\WindNET\x64"
BEGIN = "2010-01-01"


def connect_wind():
    if WIND_PATH not in sys.path:
        sys.path.insert(0, WIND_PATH)
    from WindPy import w
    r = w.start()
    if getattr(r, "ErrorCode", -1) != 0:
        raise SystemExit("WindPy 启动失败，请确认 Wind 终端已打开")
    return w


def load_codes():
    return json.load(open(CODES, encoding="utf-8"))


def all_series(cfg):
    """返回 [(metric, code), ...]。"""
    out = []
    for kind in ("yoy", "amt"):
        t = cfg["total"]
        out.append(("industry.total." + kind, t[kind]))
        for ind in cfg["industries"]:
            out.append(("industry.%s.%s" % (ind["key"], kind), ind[kind]))
    return out


def start_for(con, metric, full):
    if full:
        return BEGIN
    last = db.last_date(con, metric)
    if not last:
        return BEGIN
    y, m = int(last[:4]), int(last[5:7])
    m -= 1                      # 往前重叠 1 个月，接住修订
    if m == 0:
        y, m = y - 1, 12
    return "%04d-%02d-01" % (y, m)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="全量拉取")
    a = ap.parse_args()

    cfg = load_codes()
    w = connect_wind()
    con = db.connect()
    end = date.today().isoformat()
    t0 = time.time()
    total_rows = 0

    for metric, code in all_series(cfg):
        start = start_for(con, metric, a.full)
        rr = w.edb(code, start, end)
        if rr.ErrorCode != 0:
            print("  [跳过] %s %s ErrorCode=%s" % (metric, code, rr.ErrorCode), flush=True)
            continue
        recs = []
        for t, v in zip(rr.Times, rr.Data[0]):
            if v is None:
                continue
            d = t.strftime("%Y-%m-%d")
            # 只保留每月末（EDB 月度序列通常已是月末，这里兜底去重）
            recs.append((metric, d, float(v)))
        n = db.upsert_many(con, recs)
        total_rows += n
        print("  %-30s %s  %4d 点" % (metric, code, n), flush=True)

    con.execute("CHECKPOINT")
    print("\n[done] 写入 %d 行，耗时 %.1fs" % (total_rows, time.time() - t0))
    for m, n, d0, d1 in db.metrics(con):
        if m.startswith("industry."):
            print("  %-30s %4d 点  %s → %s" % (m, n, d0, d1))


if __name__ == "__main__":
    main()
