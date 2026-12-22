# -*- coding: utf-8 -*-
"""从 data/source/forecast_2027.json 生成前端经济预测数据快照。

源数据由表格子代理从 C:\\Users\\13220\\Desktop\\经济预测.xlsx（sheet 2027E）
读出后落盘为 JSON；本脚本不直接读取 Excel，避免破坏工作簿对象。
更新流程：重新读取 Excel → 覆盖 forecast_2027.json → 跑本脚本。

JSON 结构：meta + rows（Excel 全部 30 行：28 指标行 + 2 分组标题行）。
输出 payload 含两份视图：
- rows: 全量行，供明细表展示（保留 Excel 原始行序与缩进/分组）；
- indicators: 仅 chart:true 的 10 项，供散点图展示（name 用 short 简称）。

用法：python scripts/build_forecast.py
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(BASE, "data", "source", "forecast_2027.json")
OUT = os.path.join(BASE, "data", "forecast-data.js")


def main():
    if not os.path.exists(SRC):
        sys.exit("缺少源数据：%s" % SRC)
    p = json.load(open(SRC, encoding="utf-8"))
    rows = p["rows"]
    insts = p["meta"]["institutions"]

    data_rows = [r for r in rows if r.get("type") != "group"]
    groups = [r for r in rows if r.get("type") == "group"]
    if len(data_rows) != 28 or len(groups) != 2:
        sys.exit("Excel 应为 28 指标行 + 2 分组标题行，实际 %d + %d" %
                 (len(data_rows), len(groups)))

    for r in data_rows:
        miss = [x for x in insts if x not in r.get("values", {})]
        if miss:
            sys.exit("%s 缺机构值：%s" % (r["name"], ",".join(miss)))
        if r.get("median") is None:
            sys.exit("%s 缺中位数" % r["name"])

    # 散点图专用：用户指定的 10 项（图注沿用简称，如「社零」「商品房销售」）
    inds = []
    for r in data_rows:
        if not r.get("chart"):
            continue
        inds.append({
            "name": r.get("short") or r["name"],
            "median": r["median"],
            "values": r["values"]
        })
    if len(inds) != 10:
        sys.exit("散点图指标应为 10，实际 %d" % len(inds))

    payload = {"meta": p["meta"], "indicators": inds, "rows": rows}
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("window.FORECAST_DATA = ")
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    print("[out] %s  %d 指标行（图 %d）/ %d 机构  %d bytes" %
          (OUT, len(data_rows), len(inds), len(insts), os.path.getsize(OUT)))


if __name__ == "__main__":
    main()
