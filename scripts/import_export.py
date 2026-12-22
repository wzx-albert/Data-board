# -*- coding: utf-8 -*-
"""把出口基础数据（原始金额，非运算结果）导入 DuckDB 两表架构。

数据源：data/source/export_raw_basic.json（由 extract_export_basic.py 从
《出口-国家产品交叉数据库（2611）》提取，只含用户指定的原始金额列范围）。

映射为长表 series（metric × date × value），三维数据展开为独立序列：
- A 总出口-各类产品 L:AY → export.product.<产品>          （40 序列，万美元）
- B 总出口-各国     L:AX → export.country.<指标全称>       （38 序列，单位逐列）
- C 17 地区 GJ:HV        → export.geo.<地区>.<产品>        （17×38 序列，万美元）

幂等： INSERT OR REPLACE (metric,date)，重跑覆盖同日值；只写非 null 值。
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db

SRC = os.path.join(db.BASE, "data", "source", "export_raw_basic.json")
SRC_NAME = "海关总署 / 出口国家产品交叉数据库 2611"
CHANNEL = "Excel 原始基础数据"


def date_of(label):
    """从 rowLabels 提取 YYYY-MM-DD；兼容 '46356 (2026-11)' 形式。"""
    m = re.search(r"(\d{4}-\d{2}-\d{2})", label or "")
    if m:
        return m.group(1)
    m = re.search(r"\((\d{4}-\d{2})\)", label or "")
    return m.group(1) + "-01" if m else None


def main():
    p = json.load(open(SRC, encoding="utf-8"))
    con = db.connect()
    metas = {}
    records = []

    def add(metric, name, unit, desc, labels, values):
        if metric in metas:
            raise ValueError("重复 metric: " + metric)
        metas[metric] = dict(name=name, domain="出口基础数据", frequency="monthly",
                             unit=unit, source=SRC_NAME, channel=CHANNEL, description=desc)
        for lab, v in zip(labels, values):
            if v is not None:
                d = date_of(lab)
                if d:
                    records.append((metric, d, v))

    # A: 产品列 L:AY，日期列 K
    A = p["A"]
    for j, prod in enumerate(A["colHeaders"]):
        add("export.product." + str(prod), "出口金额·" + str(prod), "万美元",
            "总出口-各类产品 L:AY 原始金额·" + str(prod),
            A["rowLabels"], [row[j] for row in A["data"]])

    # B: 指标列 L:AX，第1列是日期；单位逐列
    B = p["B"]
    for j, ind in enumerate(B["colHeaders"][1:], start=1):
        add("export.country." + str(ind), str(ind), B["unitsByCol"][j] or "",
            "总出口-各国 L:AX 原始金额·" + str(ind),
            B["rowLabels"], [row[j] for row in B["data"]])

    # C: 17 地区 × 38 产品，GJ:HV，第1列是日期
    for country, blk in p["C"].items():
        for j, prod in enumerate(blk["colHeaders"][1:], start=1):
            add("export.geo." + country + "." + str(prod),
                country + "·" + str(prod), "万美元",
                country + " sheet GJ:HV 原始金额·" + str(prod),
                blk["rowLabels"], [row[j] for row in blk["data"]])

    for m, f in metas.items():
        db.register_metric(con, m, overwrite=True, **f)
    n = db.upsert_many(con, records)
    con.close()
    print("指标 %d 个，观测值 %d 行" % (len(metas), n))
    print("A=%d  B=%d  C=%d" % (
        len(A["colHeaders"]), len(B["colHeaders"]) - 1,
        sum(len(b["colHeaders"]) - 1 for b in p["C"].values())))


if __name__ == "__main__":
    main()
