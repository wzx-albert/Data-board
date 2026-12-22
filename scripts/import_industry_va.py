# -*- coding: utf-8 -*-
"""将 Wind 导出《中国工业.xlsx》的 41 行业工业增加值（当月/累计同比）纳入 DuckDB。

单一信息源：data/source/industry_va_codes.json（41 行业 × 当月同比/累计同比 = 82 个
Wind EDB 代码），源表：Wind数据源/中国工业.xlsx（2026-12-22 导出，230 个月度截面
2006-02 ~ 2026-11，天然不含 1 月；2 月当月同比为空，看板按累计口径替代）。

本脚本幂等完成两件事：
  1. 注册 82 个指标到 metrics（domain=中国工业，frequency=monthly，unit=%），
     并写全 WindPy EDB 取数规格（fetch_channel=w.edb、source_code、overlap=1m、
     full_start、scale=1、val_offset=0），后续 `python scripts/etl.py --metric "iva.*"`
     或整库增量即可自动补齐最新月份。
  2. 从 WindPy EDB 全量拉取并 upsert 到 series（与 Excel 导出同源同码，
     已核对 8587 + 9165 = 17752 个有效点完全一致）。

用法：python scripts/import_industry_va.py [--end YYYY-MM-DD]
"""
import argparse
import datetime
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db

BASE = db.BASE
SRC = os.path.join(BASE, "data", "source", "industry_va_codes.json")
DOMAIN = "中国工业"
WIND_PATH = r"D:\Wind\Wind.NET.Client\WindNET\x64"
EDB_BATCH = 60


def connect_wind():
    if WIND_PATH not in sys.path:
        sys.path.insert(0, WIND_PATH)
    from WindPy import w
    r = w.start()
    if getattr(r, "ErrorCode", -1) != 0:
        raise SystemExit("WindPy 启动失败，请确认 Wind 终端已打开")
    return w


def valid(v):
    return v is not None and not (isinstance(v, float) and (math.isnan(v) or math.isinf(v)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--end", default=datetime.date.today().isoformat(), help="取数截止日")
    a = ap.parse_args()

    cfg = json.load(open(SRC, encoding="utf-8"))
    items = cfg["items"]
    pairs = []       # (metric, code, full_start, name)
    for i, it in enumerate(items):
        for j, (suf, ck, tag) in enumerate((("mom", "mom_code", "当月同比"),
                                            ("cum", "cum_code", "累计同比"))):
            code = it[ck]
            metric = "iva.%s.%s" % (it["key"], suf)
            pairs.append((metric, code, it["full_start"],
                          "工业增加值:%s:%s" % (it["name"], tag),
                          it["name"], tag, 100 + i * 2 + j))

    con = db.connect()
    try:
        for metric, code, fs, name, ind_name, tag, order in pairs:
            db.register_metric(
                con, metric, name=name, domain=DOMAIN, frequency="monthly",
                unit="%", source="WindPy EDB", channel="w.edb", code=code,
                description="%s工业增加值%s；Wind EDB %s（国家统计局，来源：%s）"
                            % (ind_name, tag, code, cfg.get("excel", "中国工业.xlsx")),
                sort_order=order, is_active=True,
            )
            con.execute(
                "UPDATE metrics SET fetch_channel=?, source_code=?, source_field=?, "
                "wind_options=?, scale=?, val_offset=?, full_start=?, overlap=? "
                "WHERE metric=?",
                ["w.edb", code, None, "", 1.0, 0.0, fs, "1m", metric],
            )
        print("[注册] %d 个指标（domain=%s，w.edb / overlap=1m）" % (len(pairs), DOMAIN))

        w = connect_wind()
        code2metric = {c: m for m, c, *_ in pairs}
        codes = [c for _, c, *_ in pairs]
        records = []
        for k in range(0, len(codes), EDB_BATCH):
            batch = codes[k:k + EDB_BATCH]
            d = w.edb(",".join(batch), "2006-01-01", a.end)
            if d.ErrorCode != 0:
                raise SystemExit("WindPy EDB 取数失败：%s（%s）" % (d.ErrorCode, ",".join(batch)))
            for code, vals in zip(d.Codes, d.Data):
                met = code2metric.get(code)
                if not met:
                    continue
                for t, v in zip(d.Times, vals):
                    if valid(v):
                        records.append((met, t.strftime("%Y-%m-%d"), float(v)))
            print("  [取数] %d/%d 批 · 累计 %d 点" % (k // EDB_BATCH + 1,
                  (len(codes) + EDB_BATCH - 1) // EDB_BATCH, len(records)))
        db.upsert_many(con, records)
        con.execute("CHECKPOINT")
        st = con.execute("""
            SELECT count(*), count(DISTINCT metric),
                   strftime(min(date),'%Y-%m-%d'), strftime(max(date),'%Y-%m-%d')
            FROM series WHERE metric LIKE 'iva.%'
        """).fetchone()
        print("[入库] 写入 %d 点；库内 iva.*：%d 指标 / %d 点 / %s ~ %s"
              % (len(records), st[1], st[0], st[2], st[3]))
    finally:
        con.close()


if __name__ == "__main__":
    main()
