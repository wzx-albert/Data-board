# -*- coding: utf-8 -*-
"""构建 data/assets-data.js（大类资产板块，日频为主）

当前含：
  1) 10Y 美债收益率（2026-11-27 起改从 DuckDB us10y.yield 读，Wind EDB G0000891）

后续扩展汇率、商品（黄金/原油/铜）、权益指数等日频指标时，
统一先入库 DuckDB，再在本脚本里从 DB 读，不再直连公开 HTTP 接口。

用法
----
python scripts/build_assets.py            # 从 DB 读，重建 JS
python scripts/build_assets.py --check    # 只校验 DB 数据一致性，不写文件
"""
import argparse
import json
import os
import re
import sys
from datetime import date, datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "data", "assets-data.js")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db

METRIC = "us10y.yield"


def load_existing():
    if not os.path.exists(OUT):
        return None
    raw = open(OUT, encoding="utf-8").read()
    if "window.ASSETS_DATA = " not in raw:
        return None
    body = raw.split("window.ASSETS_DATA = ", 1)[1].rstrip().rstrip(";")
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return None


def bump_cache_version():
    idx = os.path.join(BASE, "index.html")
    if not os.path.exists(idx):
        return
    html = open(idx, encoding="utf-8").read()
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    new, n = re.subn(r"(data/assets-data\.js\?v=)[\w\.\-]+", r"\g<1>" + stamp, html)
    if n == 0:
        new, n = re.subn(r'(src="data/assets-data\.js)"', r'\g<1>?v=' + stamp + '"', html)
    if n:
        open(idx, "w", encoding="utf-8").write(new)
        print(f"[cache] index.html assets-data.js 版本号 -> {stamp}")


def build(check_only=False):
    if check_only:
        con = duckdb_connect_readonly()
        rows = db.read_series(con, METRIC)
        con.close()
        if rows:
            print(f"[check] {METRIC} {len(rows)} 点：{rows[0][0]} → {rows[-1][0]}，末值 {rows[-1][1]}")
        else:
            print(f"[check] DB 无 {METRIC} 数据")
        return

    con = duckdb_connect_readonly()
    rows = db.read_series(con, METRIC)
    con.close()
    if not rows:
        raise SystemExit(f"DB 中无 {METRIC}，请先运行 python scripts/etl.py --full --metric {METRIC}")

    pairs = [(d, v) for d, v in rows if v is not None]
    print(f"[us10y] 从 DB 读 {len(pairs)} 点：{pairs[0][0]} → {pairs[-1][0]}，末值 {pairs[-1][1]}")

    payload = {
        "meta": {
            "generatedAt": date.today().isoformat(),
            "note": "大类资产板块（日频）。数据源统一入 DuckDB；10Y 美债来自 Wind EDB G0000891（美国财政部口径）",
        },
        "series": {
            "us10y_yield": {
                "title": "美国 10 年期国债收益率", "unit": "%", "freq": "D",
                "source": "Wind EDB / 美国财政部",
                "dates": [r[0] for r in pairs], "values": [r[1] for r in pairs],
            },
        },
    }

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("window.ASSETS_DATA = ")
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    print(f"[out] {OUT}  {os.path.getsize(OUT)} bytes")
    bump_cache_version()


def duckdb_connect_readonly():
    import duckdb
    return duckdb.connect(db.DB_PATH, read_only=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="兼容旧参数；DB 源无需全量重拉（取数走 etl.py --full）")
    ap.add_argument("--check", action="store_true", help="只校验 DB 数据不写文件")
    a = ap.parse_args()
    build(check_only=a.check)
