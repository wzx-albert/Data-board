# -*- coding: utf-8 -*-
"""将 Wind 导出《中国经济.xlsx》的月度中国宏观指标纳入 DuckDB。

单一信息源：data/source/china_macro_codes.json（26 个唯一 Wind 代码，
其中 3 项已在 DB、23 项新增），源表：Wind数据源/中国经济.xlsx。

本脚本做两件事（幂等）：
  1. 注册 23 个新指标到 metrics（domain=中国宏观，频率 monthly），并写全
     WindPy EDB 取数规格（fetch_channel=w.edb、source_code、overlap=1m、
     full_start、scale=1、val_offset=0），后续 `python scripts/etl.py
     --metric "cn.*"` 或整库增量即可用 WindPy 自动补齐最新月份。
  2. 把 Excel 提供的 2026-01 ~ 2026-11 数值 upsert 到 series；对已在 DB
     的 3 项（CPI/PPI 同比、工业利润累计同比）逐点核对差异。

用法：python scripts/import_china_macro.py
"""
import json
import os
import sys

import openpyxl

import db

BASE = db.BASE
CFG = os.path.join(BASE, "data", "source", "china_macro_codes.json")
DOMAIN = "中国宏观"


def load_excel(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]  # 源表名从 Sheet1 改为「重点经济数据」，取第一个工作表兼容
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    dates = [d.strftime("%Y-%m-%d") for d in rows[1][8:] if d is not None]
    by_code = {}
    for r in rows[2:]:
        code = str(r[4]).strip()
        vals = {dates[i]: float(r[8 + i])
                for i in range(len(dates)) if r[8 + i] is not None}
        if code in by_code:
            if by_code[code] != vals:
                raise SystemExit("Excel 中重复代码 %s 的数值不一致" % code)
            continue
        by_code[code] = vals
    return by_code, dates


def main():
    cfg = json.load(open(CFG, encoding="utf-8"))
    xlsx = os.path.join(BASE, cfg["excel"])
    by_code, dates = load_excel(xlsx)
    con = db.connect()
    try:
        added, existing = [], []
        for i, it in enumerate(cfg["items"]):
            met, code = it["metric"], it["code"]
            vals = by_code.get(code)
            if vals is None:
                print("  [跳过] Excel 无代码 %s (%s)" % (code, met))
                continue
            old = con.execute("SELECT 1 FROM metrics WHERE metric=?", [met]).fetchone()
            if not old:
                db.register_metric(
                    con, met,
                    name=it["name"], domain=DOMAIN, frequency="monthly",
                    unit=it["unit"], source="WindPy EDB", channel="w.edb",
                    code=code,
                    description="%s；Wind EDB %s（来源：%s，更新 %s）" % (
                        it["name"], code, it["source"], it["update_date"]),
                    sort_order=100 + i, is_active=True,
                )
                con.execute(
                    "UPDATE metrics SET fetch_channel=?, source_code=?, source_field=?, "
                    "wind_options=?, scale=?, val_offset=?, full_start=?, overlap=? "
                    "WHERE metric=?",
                    ["w.edb", code, None, "", 1.0, 0.0, it["full_start"], "1m", met],
                )
                added.append((met, code, vals))
            else:
                existing.append((met, code, vals))

        # 写入 Excel 数值（含已有指标的增量覆盖）
        all_rows = [(met, d, v) for met, _, vals in added + existing
                    for d, v in sorted(vals.items())]
        db.upsert_many(con, all_rows)
        con.execute("CHECKPOINT")

        print("[注册] 新增 %d 个指标（domain=%s，w.edb / overlap=1m）" % (len(added), DOMAIN))
        for met, code, vals in added:
            st = con.execute("SELECT count(*), max(date) FROM series WHERE metric=?",
                             [met]).fetchone()
            print("  + %-26s %-10s %-8s 本期 %2d 点 · 库内 %3d 点至 %s" % (
                met, code, "月", len(vals), st[0], st[1]))
        print("[已有] %d 个指标（逐点核对 Excel 与库内数值）" % len(existing))
        n_diff = 0
        for met, code, vals in existing:
            diffs = []
            for d, v in sorted(vals.items()):
                cur = con.execute("SELECT value FROM series WHERE metric=? AND date=?",
                                  [met, d]).fetchone()
                if cur is None or abs(cur[0] - v) > 1e-6:
                    diffs.append((d, v, cur[0] if cur else None))
            n_diff += len(diffs)
            print("  = %-26s %-10s 本期 %2d 点 · 差异 %d %s" % (
                met, code, len(vals), len(diffs), diffs if diffs else ""))
        print("[汇总] 新增 %d / 已有 %d / 写入 %d 点 / 已有差异 %d 点 / Excel 列 %s ~ %s" % (
            len(added), len(existing), len(all_rows), n_diff, dates[0], dates[-1]))
    finally:
        con.close()


if __name__ == "__main__":
    main()
