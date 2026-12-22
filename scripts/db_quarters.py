# -*- coding: utf-8 -*-
"""【一次性迁移工具】把旧 quarters.json 的季度序列灌进 DuckDB（gdp.*）

2026-11-25 起季度数据源已改为 DuckDB：
  - 日常取数走 fetch_cn_contrib.py 等，直连写入 gdp.*，不再经过 json；
  - build_data.py 也从 gdp.* 读，json 已退出数据链路。

本脚本只用于一次性迁移历史 json → DB（或核对/补灌），日常无需运行。
幂等，重复运行不产生重复行。

用法：python scripts/db_quarters.py
前置：DBeaver 等工具需先断开 board.duckdb 连接（否则锁库）。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QSRC = os.path.join(BASE, "data", "source", "quarters.json")


def main():
    q = json.load(open(QSRC, encoding="utf-8"))
    dates = q["dates"]
    recs = []
    for key, obj in q["series"].items():
        vals = obj["values"] if isinstance(obj, dict) else obj
        for dt, v in zip(dates, vals):
            if v is not None:
                recs.append(("gdp." + key, dt, float(v)))

    con = db.connect()
    try:
        n = db.upsert_many(con, recs)
        print("[db_quarters] 写入 %d 行 / %d 序列 -> gdp.*" % (n, len(q["series"])))
        for key in q["series"]:
            cnt = con.execute("SELECT count(*) FROM series WHERE metric = ?",
                              ["gdp." + key]).fetchone()[0]
            print("  gdp.%-22s %d 行" % (key, cnt))
    finally:
        con.close()


if __name__ == "__main__":
    main()
