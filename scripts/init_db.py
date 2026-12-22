# -*- coding: utf-8 -*-
"""【DEPRECATED 2026-11-27】取数已统一到 scripts/etl.py（元数据驱动，支持全量/增量/指定指标）。本脚本仅作历史参考，勿用于日常更新。
把现有 data/source/*.json 全量导入 DuckDB（一次性迁移）

读取：
    wind_core.json   万得全A 核心 7 序列      → wind.*
    bond.json        中债曲线 3 序列          → bond.*
    margin.json      两融 4 字段              → margin.*
    active_buy.json  资金净主动买入额          → active.net_active_buy
    quarters.json    宏观季度 6 序列          → gdp.*
    sw2_codes.json   124 个申万二级行业代码    → 用于读取行业收盘价
    ma60_breadth.json 站上60日线占比           → ma60.pct/above/total

注意：
- 行业指数收盘价目前只在 ma60_breadth.json 里存了占比，原始收盘价在
  .ma60_cache 阶段未持久化。第一次运行 db_update.py --full 时会重新拉全量
  行业收盘价并写入 sw2.*，从而完成底座。
- 迁移是 INSERT OR REPLACE，重复运行安全；--fresh 会先清空表再导入。
"""
import argparse
import json
import os
import sys

import db

BASE = db.BASE
SRC = os.path.join(BASE, "data", "source")


def load(name):
    return json.load(open(os.path.join(SRC, name), encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true", help="清空后重建")
    a = ap.parse_args()

    con = db.connect()
    if a.fresh:
        con.execute("DELETE FROM series")
        print("[fresh] 已清空 series 表")

    total = 0

    # 1. wind_core：7 序列 [[date, value], ...]
    d = load("wind_core.json")
    recs = []
    for key, pairs in d["series"].items():
        recs += [("wind." + key, dt, v) for dt, v in pairs]
    total += db.upsert_many(con, recs)
    print("[wind_core] %d 行 / %d 序列" % (len(recs), len(d["series"])))

    # 2. bond：3 曲线
    d = load("bond.json")
    recs = []
    for key, pairs in d["series"].items():
        recs += [("bond." + key, dt, v) for dt, v in pairs]
    total += db.upsert_many(con, recs)
    print("[bond]      %d 行 / %d 序列" % (len(recs), len(d["series"])))

    # 3. margin：rows 里的 4 个数值字段
    d = load("margin.json")
    fields = ["rzye", "rzmre", "rzyezb", "ltsz"]
    recs = []
    for r in d["rows"]:
        dt = r["date"]
        for f in fields:
            if f in r and r[f] is not None:
                recs.append(("margin." + f, dt, float(r[f])))
    total += db.upsert_many(con, recs)
    print("[margin]    %d 行 / %d 字段" % (len(recs), len(fields)))

    # 4. active_buy：rows → net_active_buy
    d = load("active_buy.json")
    recs = [("active.net_active_buy", r["date"], r["net_active_buy"])
            for r in d["rows"] if r.get("net_active_buy") is not None]
    total += db.upsert_many(con, recs)
    print("[active]    %d 行" % len(recs))

    # 5. quarters：6 季度序列（dates + series[k]['values']）
    d = load("quarters.json")
    recs = []
    for key, obj in d["series"].items():
        vals = obj["values"] if isinstance(obj, dict) else obj
        for dt, v in zip(d["dates"], vals):
            if v is not None:
                recs.append(("gdp." + key, dt, float(v)))
    total += db.upsert_many(con, recs)
    print("[quarters]  %d 行 / %d 序列" % (len(recs), len(d["series"])))

    # 6. ma60 占比（衍生指标，便于构建脚本直接读）
    p = os.path.join(SRC, "ma60_breadth.json")
    if os.path.exists(p):
        d = load("ma60_breadth.json")
        recs = []
        for dt, pct, above, n in zip(d["dates"], d["values"], d["above"], d["total"]):
            recs.append(("ma60.pct", dt, pct))
            recs.append(("ma60.above", dt, above))
            recs.append(("ma60.total", dt, n))
        total += db.upsert_many(con, recs)
        print("[ma60]      %d 行" % len(recs))

    print()
    print("[total] 导入 %d 行" % total)
    print()
    print("=== 数据库中的指标 ===")
    for metric, n, d0, d1 in db.metrics(con):
        print("  %-32s %6d 点  %s → %s" % (metric, n, d0, d1))
    con.execute("CHECKPOINT")
    print()
    print("[db] %s  %.1f MB" % (db.DB_PATH, os.path.getsize(db.DB_PATH) / 1024 / 1024))


if __name__ == "__main__":
    main()
