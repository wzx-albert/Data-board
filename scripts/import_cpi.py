# -*- coding: utf-8 -*-
"""注册 CPI 分项指标（当月同比 + 当月环比）的元数据与取数规格

代码单一信息源：data/source/cpi_codes.json（44 项：CPI、核心CPI、食品/非食品、
消费品/服务 + 八大类及细项；每项含 yoy_code / mom_code 及各自起点）。
代码由用户提供的两份 Wind 导出 Excel 核对而来（2026-12-21）。

本脚本只写 metrics 表（元数据 + 取数规格），不取数；取数走统一 ETL：
    python scripts/import_cpi.py                  # 幂等：注册/更新 88 个指标
    python scripts/etl.py --metric "cpi.*" --full # 从 Wind 全量拉取写入 series
日常更新直接 `python scripts/etl.py --metric "cpi.*"`（或整库增量），
overlap=1m，每月统计局发布后自动补齐最新月份。

指标命名：cpi.<key>.yoy / cpi.<key>.mom，domain=中国通胀，频率 monthly，单位 %。
"""
import json
import os
import sys

import db

BASE = db.BASE
SRC = os.path.join(BASE, "data", "source", "cpi_codes.json")
DOMAIN = "中国通胀"
SPEC_COLS = ("fetch_channel", "source_code", "source_field", "wind_options",
             "scale", "full_start", "overlap")


def short_wind_name(full):
    """Wind 全名去掉「中国:」前缀并统一「当月」措辞，如
    中国:CPI:食品烟酒:粮食:当月同比 → CPI:食品烟酒:粮食:当月同比；
    中国:CPI:环比 → CPI:当月环比。"""
    s = full
    if s.startswith("中国:"):
        s = s[len("中国:"):]
    if s.endswith(":环比"):
        s = s[:-len(":环比")] + ":当月环比"
    return s


def main():
    cfg = json.load(open(SRC, encoding="utf-8"))
    items = cfg["items"]
    con = db.connect()
    n = 0
    for i, it in enumerate(items):
        for j, (suf, ck, sk) in enumerate((("yoy", "yoy_code", "yoy_start"),
                                           ("mom", "mom_code", "mom_start"))):
            metric = "cpi.%s.%s" % (it["key"], suf)
            full = it["yoy_full"] if suf == "yoy" else it["mom_full"]
            db.register_metric(
                con, metric,
                name=short_wind_name(full),
                domain=DOMAIN, frequency="monthly", unit="%",
                source="WindPy EDB", channel="w.edb", code=it[ck],
                description="%s；Wind EDB %s（国家统计局居民消费价格指数）" % (it["name"], it[ck]),
                sort_order=i * 2 + j, is_active=True,
            )
            con.execute(
                "UPDATE metrics SET fetch_channel=?, source_code=?, source_field=?, "
                "wind_options=?, scale=?, full_start=?, overlap=? WHERE metric=?",
                ["w.edb", it[ck], None, "", 1.0, it[sk], "1m", metric],
            )
            n += 1
    con.execute("CHECKPOINT")
    print("[注册] 中国通胀 %d 个指标（%d 项 × 同比/环比）" % (n, len(items)))
    rows = con.execute(
        "SELECT count(*), count(DISTINCT source_code) FROM metrics WHERE domain=?",
        [DOMAIN]).fetchone()
    print("[校验] metrics 中 %s：%d 个指标，%d 个不同 Wind 代码" % (DOMAIN, rows[0], rows[1]))
    con.close()
    print("下一步：python scripts/etl.py --metric \"cpi.*\" --full")


if __name__ == "__main__":
    main()
