# -*- coding: utf-8 -*-
"""注册工业企业营业收入（累计值）指标的元数据与取数规格

代码单一信息源：data/source/industry_rev_codes.json（总量 + 41 个工业行业，
来自用户提供的 Wind 导出 Excel「中国工业企业收入.xlsx」，2026-12-22）。
单位亿元，2017-02 起月度累计值。

本脚本只写 metrics 表（元数据 + 取数规格），不取数；取数走统一 ETL：
    python scripts/import_industry_rev.py          # 幂等：注册/更新 42 个指标
    python scripts/etl.py --metric "industry.rev.*" --full
日常更新直接 `python scripts/etl.py --metric "industry.rev.*"`（或整库增量），
overlap=1m。

指标命名：industry.rev.total（工业企业营业收入:累计值）
          industry.rev.<key>（各行业营业收入:累计值）
domain=工业利润，频率 monthly，单位 亿元。
"""
import json
import os

import db

BASE = db.BASE
SRC = os.path.join(BASE, "data", "source", "industry_rev_codes.json")
DOMAIN = "工业利润"
SORT_BASE = 100   # 接在 工业利润 84 个指标之后


def main():
    cfg = json.load(open(SRC, encoding="utf-8"))
    total = cfg["total"]
    items = cfg["industries"]
    con = db.connect()
    n = 0

    recs = [("industry.rev.total", total, "工业企业:营业收入:累计值")]
    for it in items:
        recs.append(("industry.rev.%s" % it["key"], it, "%s:营业收入:累计值" % it["name"]))

    for i, (metric, rec, name) in enumerate(recs):
        db.register_metric(
            con, metric,
            name=name,
            domain=DOMAIN, frequency="monthly", unit=rec.get("unit") or "亿元",
            source="WindPy EDB", channel="w.edb", code=rec["code"],
            description="%s；Wind EDB %s（国家统计局规模以上工业企业营业收入累计值）" % (
                name.replace(":营业收入:累计值", ""), rec["code"]),
            sort_order=SORT_BASE + i, is_active=True,
        )
        con.execute(
            "UPDATE metrics SET fetch_channel=?, source_code=?, source_field=?, "
            "wind_options=?, scale=?, full_start=?, overlap=? WHERE metric=?",
            ["w.edb", rec["code"], None, "", 1.0, rec["start"], "1m", metric],
        )
        n += 1
    con.execute("CHECKPOINT")
    print("[注册] 工业利润 / 营业收入 %d 个指标（总量 + %d 个行业）" % (n, len(items)))
    rows = con.execute(
        "SELECT count(*), count(DISTINCT source_code) FROM metrics WHERE metric LIKE 'industry.rev.%'"
    ).fetchone()
    print("[校验] metrics 中 industry.rev.*：%d 个指标，%d 个不同 Wind 代码" % (rows[0], rows[1]))
    con.close()
    print("下一步：python scripts/etl_spec.py && python scripts/etl.py --metric \"industry.rev.*\" --full")


if __name__ == "__main__":
    main()
