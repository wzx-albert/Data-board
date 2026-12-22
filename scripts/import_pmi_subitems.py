# -*- coding: utf-8 -*-
"""制造业 PMI 分项入库：13 个分项指标（Wind EDB，国家统计局口径，月度，点）。

数据源：用户提供的 Wind EDB 代码清单（制造业 PMI 各项分项）。
取数范围：2026-01-01 起（今年以来）；幂等 upsert，重复运行只覆盖同日值。

metric 前缀 pmi.sub.*，注册时带完整取数规格（fetch_channel/source_code/...），
使 scripts/etl.py 后续可按 --metric 'pmi.sub.*' 自动增量更新。

数据流：Wind EDB → DuckDB pmi.sub.* → create_views.py「PMI分项」视图 → build_data.py → 前端

用法：python scripts/import_pmi_subitems.py
前置：Wind 终端已打开；DBeaver 已断开 board.duckdb。
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db

sys.path.insert(0, r"D:\Wind\Wind.NET.Client\WindNET\x64")
from WindPy import w

# (metric, 代码, 名称, 说明)
SUBITEMS = [
    ("pmi.sub.production",     "M0017127", "生产",          "制造业PMI:生产"),
    ("pmi.sub.new_orders",     "M0017128", "新订单",        "制造业PMI:新订单"),
    ("pmi.sub.new_export",     "M0017129", "新出口订单",    "制造业PMI:新出口订单"),
    ("pmi.sub.backlog",        "M0017130", "在手订单",      "制造业PMI:在手订单"),
    ("pmi.sub.fg_inventory",   "M0017131", "产成品库存",    "制造业PMI:产成品库存"),
    ("pmi.sub.rm_inventory",   "M0017135", "原材料库存",    "制造业PMI:原材料库存"),
    ("pmi.sub.purchase",       "M0017132", "采购量",        "制造业PMI:采购量"),
    ("pmi.sub.import",         "M0017133", "进口",          "制造业PMI:进口"),
    ("pmi.sub.ex_factory",     "M5766711", "出厂价格",      "制造业PMI:出厂价格"),
    ("pmi.sub.rm_purchase_px", "M0017134", "原材料购进价格", "制造业PMI:主要原材料购进价格"),
    ("pmi.sub.employment",     "M0017136", "从业人员",      "制造业PMI:从业人员"),
    ("pmi.sub.delivery",       "M0017137", "供应商配送时间", "制造业PMI:供应商配送时间"),
    ("pmi.sub.expectation",    "M5207790", "生产经营预期",  "制造业PMI:生产经营活动预期"),
]

BEGIN = "2026-01-01"


def main():
    w.start()
    if not w.isconnected():
        sys.exit("WindPy 未连接，请先打开 Wind 终端")

    # 1) 注册 metric（基础元数据走 register_metric；取数规格字段需额外 UPDATE，
    #    因为 db.META_COLS 只含基础 11 列，register_metric 会忽略规格字段）
    con = db.connect()
    try:
        for metric, code, name, desc in SUBITEMS:
            db.register_metric(
                con, metric, overwrite=True,
                name=name + "PMI", domain="PMI", frequency="monthly", unit="点",
                source="WindPy EDB", channel="w.edb", code=code, description=desc,
                sort_order=0, is_active=True,
            )
            con.execute("""UPDATE metrics SET fetch_channel=?, source_code=?, source_field=?,
                           wind_options=?, scale=?, full_start=?, overlap=?, val_offset=?
                           WHERE metric=?""",
                        ["w.edb", code, None, "", 1.0, BEGIN, "1m", 0.0, metric])
    finally:
        con.close()
    print("[注册] %d 个 pmi.sub.* metric 已写入元数据（含取数规格）" % len(SUBITEMS))

    # 2) WindPy 批量取数 + 入库
    records = []
    for metric, code, name, desc in SUBITEMS:
        r = w.edb(code, BEGIN, None)
        if r.ErrorCode != 0 or not r.Times:
            print("[取数] %s %s 失败/无数据 err=%d" % (name, code, r.ErrorCode))
            continue
        vals = [(t.strftime("%Y-%m-%d"), v) for t, v in zip(r.Times, r.Data[0]) if v is not None]
        records += [(metric, d, float(v)) for d, v in vals]
        print("[取数] %-8s %-10s %2d点  %s~%s  末值 %.1f" % (
            name, code, len(vals), vals[0][0][:7], vals[-1][0][:7], vals[-1][1]))

    con = db.connect()
    try:
        n = db.upsert_many(con, records)
    finally:
        con.close()
    print("[写入] DuckDB pmi.sub.* 共 %d 行" % n)
    print("下一步：python scripts/create_views.py；python scripts/build_data.py")


if __name__ == "__main__":
    main()
