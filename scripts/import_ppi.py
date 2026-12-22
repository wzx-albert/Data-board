# -*- coding: utf-8 -*-
"""注册中国 PPI 指标（总体 + 41 个工业行业，当月同比 + 当月环比）的元数据与取数规格

代码单一信息源：data/source/ppi_codes.json（总体 + 41 个工业行业 × 同比/环比，
来自用户提供的 Wind 导出 Excel「中国PPI.xlsx」「中国PPI2.xlsx」，2026-12-22）。

本脚本只写 metrics 表（元数据 + 取数规格），不取数；取数走统一 ETL：
    python scripts/import_ppi.py                  # 幂等：注册/更新 84 个指标
    python scripts/etl.py --metric "ppi.*" --full # 从 Wind 全量拉取写入 series
日常更新直接 `python scripts/etl.py --metric "ppi.*"`（或整库增量），
overlap=1m，每月统计局发布后自动补齐最新月份。

指标命名：ppi.<key>.yoy（当月同比，%）
          ppi.<key>.mom（当月环比，%）
domain=中国通胀，频率 monthly。
口径：41 个行业的 Wind 环比代码是「上月=100」指数，入库时按取数规格
val_offset=-100 统一换算为百分比变化（环比 % = 指数 - 100，与 CPI 环比一致）；
总体环比 M0049160 的 Wind 数据本身已是 %，由 item 的 mom_offset=0 指定不平移。
存量旧数据（metrics.unit='上月=100'）首次运行本脚本时自动减 100 并改单位，
之后 unit='%' 不再迁移，脚本可反复运行。
"""
import json
import os

import db

BASE = db.BASE
SRC = os.path.join(BASE, "data", "source", "ppi_codes.json")
DOMAIN = "中国通胀"
SORT_BASE = 100   # 接在 CPI 88 个指标之后
MOM_OFFSET = -100.0


def main():
    cfg = json.load(open(SRC, encoding="utf-8"))
    items = cfg["items"]
    con = db.connect()
    # 一次性迁移：旧口径「上月=100」指数 → 环比百分比（幂等：迁移后 unit 改为 %）
    # 只迁移当前仍标 unit='上月=100' 的指标，避免误伤本身即 % 的总体环比
    old_metrics = [r[0] for r in con.execute(
        "SELECT metric FROM metrics WHERE metric LIKE 'ppi.%.mom' AND unit='上月=100'"
    ).fetchall()]
    if old_metrics:
        ph = ",".join("?" for _ in old_metrics)
        n_old = con.execute(
            "SELECT count(*) FROM series WHERE metric IN (%s)" % ph, old_metrics
        ).fetchone()[0]
        con.execute(
            "UPDATE series SET value = round(value - 100, 4) WHERE metric IN (%s)" % ph,
            old_metrics,
        )
        print("[迁移] %d 个 PPI 环比指数指标减 100 → 环比百分比（%d 个观测）"
              % (len(old_metrics), n_old))
    n = 0
    for i, it in enumerate(items):
        mom_offset = it.get("mom_offset", MOM_OFFSET)  # 总体环比已是 %，item 指定 0
        for j, (suf, ck, sk, unit, tag, offset) in enumerate((
                ("yoy", "yoy_code", "yoy_start", "%", "当月同比", 0.0),
                ("mom", "mom_code", "mom_start", "%", "当月环比", mom_offset))):
            code = it.get(ck)
            if not code:
                continue
            metric = "ppi.%s.%s" % (it["key"], suf)
            name = "PPI:%s:%s" % (it["name"], tag)
            if suf == "mom":
                desc_tail = "环比按指数-100 换算" if offset else "环比"
            else:
                desc_tail = "同比"
            db.register_metric(
                con, metric,
                name=name,
                domain=DOMAIN, frequency="monthly", unit=unit,
                source="WindPy EDB", channel="w.edb", code=code,
                description="%s；Wind EDB %s（国家统计局工业生产者出厂价格指数，%s）"
                            % (it["name"], code, desc_tail),
                sort_order=SORT_BASE + i * 2 + j, is_active=True,
            )
            con.execute(
                "UPDATE metrics SET fetch_channel=?, source_code=?, source_field=?, "
                "wind_options=?, scale=?, val_offset=?, full_start=?, overlap=? WHERE metric=?",
                ["w.edb", code, None, "", 1.0, offset, it[sk], "1m", metric],
            )
            n += 1
    con.execute("CHECKPOINT")
    print("[注册] 中国通胀 / PPI %d 个指标（%d 项 = 总体 + 行业，× 同比/环比）" % (n, len(items)))
    rows = con.execute(
        "SELECT count(*), count(DISTINCT source_code) FROM metrics WHERE metric LIKE 'ppi.%'"
    ).fetchone()
    print("[校验] metrics 中 ppi.*：%d 个指标，%d 个不同 Wind 代码" % (rows[0], rows[1]))
    con.close()
    print("下一步：python scripts/etl_spec.py && python scripts/etl.py --metric \"ppi.*\" --full")


if __name__ == "__main__":
    main()
