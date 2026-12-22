# -*- coding: utf-8 -*-
"""【DEPRECATED 2026-11-27】取数已统一到 scripts/etl.py（元数据驱动，支持全量/增量/指定指标）。本脚本仅作历史参考，勿用于日常更新。
用 WindPy 取中国三大 PMI，直接写入 DuckDB（metric 前缀 pmi.*）

代码（Wind EDB，国家统计局口径，月度，%）：
    M0017126  中国:制造业PMI        （2005 起）
    M5207838  中国:非制造业PMI:服务业（2012 起）
    M5207831  中国:非制造业PMI:建筑业（2008 起）

数据流：Wind EDB → DuckDB pmi.* → build_data.py 派生季节性结构 → 前端
全量取数幂等，重复运行只覆盖同日值。

用法：python scripts/fetch_pmi.py
前置：Wind 终端已打开；DBeaver 已断开 board.duckdb。
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db

sys.path.insert(0, r"D:\Wind\Wind.NET.Client\WindNET\x64")
from WindPy import w

CODES = {
    "pmi.manufacturing": ("M0017126", "制造业PMI"),
    "pmi.services": ("M5207838", "服务业PMI"),
    "pmi.construction": ("M5207831", "建筑业PMI"),
}


def fetch(code, begin, end):
    r = w.edb(code, begin, end)
    if r.ErrorCode != 0:
        sys.exit(f"{code} 取数失败 ErrorCode={r.ErrorCode} {r.Data}")
    return {t.strftime("%Y-%m-%d"): v for t, v in zip(r.Times, r.Data[0])}


def main():
    w.start()
    if not w.isconnected():
        sys.exit("WindPy 未连接，请先打开 Wind 终端")

    records = []
    for metric, (code, name) in CODES.items():
        m = fetch(code, "2005-01-01", None or "2026-12-31")
        vals = [(d, v) for d, v in m.items() if v is not None]
        records += [(metric, d, float(v)) for d, v in vals]
        print(f"[取数] {name} {code}: {len(vals)} 点，{vals[0][0] if vals else '-'} -> {vals[-1][0] if vals else '-'}，末值 {round(vals[-1][1],1) if vals else '-'}")

    con = db.connect()
    try:
        n = db.upsert_many(con, records)
    finally:
        con.close()
    print(f"[写入] DuckDB pmi.* 共 {n} 行")
    print("下一步：python scripts/build_data.py（从 DB 构建前端数据）")


if __name__ == "__main__":
    main()
