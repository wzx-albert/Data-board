# -*- coding: utf-8 -*-
"""为 metrics 表补齐「取数规格」字段并回填（可重复运行）

两表架构（2026-11-27）里 metrics 只存了展示用元数据，ETL 要通用化还需要
把「怎么取数」结构化进去。本脚本加 7 列并从三个配置源回填：

    fetch_channel  w.wsd / w.edb / derive / http(不更新) / manual
    source_code    wsd 资产代码 或 edb 指标代码
    source_field   wsd 字段名（close/amt/pe_ttm…）；edb 留空
    wind_options   wsd 第 4 参数（一般空）
    scale          取数后乘的系数（两融 EDB 亿元 → 库内元 = 1e8）
    val_offset     取数后加的值（PPI 环比指数量纲 上月=100 → 百分比变化 = 指数 - 100）
    full_start     全量起点
    overlap        增量回退：1d / 1m / 1q

数据源（单一信息源，勿在别处重复定义取数参数）：
- data/source/metric_catalog.json  30 个核心指标（人工维护）
- data/source/industry_codes.json  41 行业 + 总量 × (yoy|amt)
- data/source/sw2_codes.json       124 个申万二级行业收盘价
- data/source/cpi_codes.json       44 项 CPI × (yoy|mom)
- data/source/ppi_codes.json       42 项 PPI（总体 + 41 行业）× (yoy|mom)
- data/source/industry_rev_codes.json 42 项工业企业营业收入
- data/source/china_macro_codes.json  23 项月度中国经济指标（cn.*）
- data/source/industry_va_codes.json  41 行业工业增加值 ×（当月/累计同比，iva.*）

用法（先关 DBeaver）：
    python scripts/etl_spec.py          # 加列 + 回填
    python scripts/etl_spec.py --check  # 只检查覆盖率
"""
import argparse
import json
import os
import sys

import duckdb

import db

SRC = os.path.join(db.BASE, "data", "source")

SPEC_COLS = [
    ("fetch_channel", "VARCHAR"),
    ("source_code", "VARCHAR"),
    ("source_field", "VARCHAR"),
    ("wind_options", "VARCHAR"),
    ("scale", "DOUBLE DEFAULT 1"),
    ("val_offset", "DOUBLE DEFAULT 0"),
    ("full_start", "VARCHAR"),
    ("overlap", "VARCHAR"),
]

# 频率 → 全量起点 / 增量回退（按域名默认，特殊指标由 catalog 覆盖）
DOMAIN_START = {
    "A股核心": "2005-01-04", "中债收益率": "2005-01-04",
    "海外利率": "2010-01-01",
    "资金流向": "2010-01-01", "两融": "2010-01-01",
    "申万二级行业": "1990-01-01", "市场宽度": "1990-01-01",
    "中国宏观": "1992-01-01", "美国宏观": "1992-01-01",
    "PMI": "2005-01-01", "工业利润": "2010-01-01", "中国通胀": "1987-01-01",
    "中国工业": "2006-01-01",
}
FREQ_OVERLAP = {"daily": "1d", "monthly": "1m", "quarterly": "1q"}


def load(name):
    return json.load(open(os.path.join(SRC, name), encoding="utf-8"))


def ensure_columns(con):
    existing = {r[0] for r in con.execute("DESCRIBE metrics").fetchall()}
    added = []
    for col, typ in SPEC_COLS:
        if col not in existing:
            con.execute("ALTER TABLE metrics ADD COLUMN %s %s" % (col, typ))
            added.append(col)
    print("[列] 新增 %d 列: %s" % (len(added), ",".join(added) if added else "（已存在）"))


def build_specs():
    """返回 {metric: {7 个取数规格字段}}，唯一定义处。"""
    specs = {}

    # 1. 核心指标：channel 决定怎么拆 code
    cat = load("metric_catalog.json")
    for m in cat["metrics"]:
        metric = m["metric"]
        channel = m["channel"]
        code = m.get("code") or ""
        # A股情绪指标由 build_sentiment.py 独立计算写入，不参与日常 ETL 取数。
        # 用独立通道 'sent' 让 etl.py 明确跳过（避免与 ma60 的 derive 重算混淆）。
        if metric.startswith("sent."):
            channel = "sent"
        s = {
            "fetch_channel": channel if channel in ("w.wsd", "w.edb", "derive", "http", "sent") else "manual",
            "source_code": None, "source_field": None, "wind_options": "",
            "scale": 1.0,
            "full_start": DOMAIN_START.get(m["domain"], "2005-01-04"),
            "overlap": FREQ_OVERLAP.get(m["frequency"], "1d"),
        }
        if channel == "w.wsd":
            # code 形如 881001.WI.amt / S0059744.close：最后一段是字段名
            if "." in code:
                s["source_code"], s["source_field"] = code.rsplit(".", 1)
        elif channel == "w.edb":
            s["source_code"] = code or None
        elif channel == "derive":
            s["source_code"] = "sw2.*"
        # 两融：EDB 返回亿元，库内历史是元
        if metric in ("margin.rzye", "margin.rzmre"):
            s["scale"] = 1e8
        specs[metric] = s

    # 2. 工业利润：总量 + 41 行业 × yoy/amt
    ind = load("industry_codes.json")
    ind_pairs = [("industry.total." + k, ind["total"][k]) for k in ("yoy", "amt")]
    for it in ind["industries"]:
        for k in ("yoy", "amt"):
            ind_pairs.append(("industry.%s.%s" % (it["key"], k), it[k]))
    for metric, code in ind_pairs:
        specs[metric] = {
            "fetch_channel": "w.edb", "source_code": code, "source_field": None,
            "wind_options": "", "scale": 1.0,
            "full_start": DOMAIN_START["工业利润"], "overlap": "1m",
        }

    # 3. 申万二级行业收盘价
    for r in load("sw2_codes.json"):
        code = r["code"] if isinstance(r, dict) else r
        specs["sw2." + code] = {
            "fetch_channel": "w.wsd", "source_code": code, "source_field": "close",
            "wind_options": "", "scale": 1.0,
            "full_start": DOMAIN_START["申万二级行业"], "overlap": "1d",
        }

    # 4. CPI 分项（当月同比 + 当月环比），每项起点不同，取 JSON 自带 full_start
    for it in load("cpi_codes.json")["items"]:
        for suf, ck, sk in (("yoy", "yoy_code", "yoy_start"), ("mom", "mom_code", "mom_start")):
            specs["cpi.%s.%s" % (it["key"], suf)] = {
                "fetch_channel": "w.edb", "source_code": it[ck], "source_field": None,
                "wind_options": "", "scale": 1.0,
                "full_start": it[sk], "overlap": "1m",
            }

    # 5. 中国 PPI（总体 + 41 行业，当月同比 + 当月环比），每项起点不同
    for it in load("ppi_codes.json")["items"]:
        for suf, ck, sk in (("yoy", "yoy_code", "yoy_start"), ("mom", "mom_code", "mom_start")):
            if not it.get(ck):
                continue
            specs["ppi.%s.%s" % (it["key"], suf)] = {
                "fetch_channel": "w.edb", "source_code": it[ck], "source_field": None,
                "wind_options": "", "scale": 1.0,
                # 行业环比 Wind 返回「上月=100」指数，库内统一存环比 %（指数 - 100）；
                # 总体环比 M0049160 本身即 %，item 里 mom_offset=0 不平移
                "offset": (it.get("mom_offset", -100.0) if suf == "mom" else 0.0),
                "full_start": it[sk], "overlap": "1m",
            }

    # 6. 工业企业营业收入:累计值（总量 + 41 行业）
    rev = load("industry_rev_codes.json")
    rev_pairs = [("industry.rev.total", rev["total"])]
    for it in rev["industries"]:
        rev_pairs.append(("industry.rev.%s" % it["key"], it))
    for metric, rec in rev_pairs:
        specs[metric] = {
            "fetch_channel": "w.edb", "source_code": rec["code"], "source_field": None,
            "wind_options": "", "scale": 1.0,
            "full_start": rec["start"], "overlap": "1m",
        }

    # 7. 月度中国经济指标（23 项新增 cn.*；已有 3 项沿用各自原规格）
    cm_path = os.path.join(SRC, "china_macro_codes.json")
    if os.path.exists(cm_path):
        cm = load("china_macro_codes.json")
        for it in cm["items"]:
            if it.get("existing"):
                continue
            specs[it["metric"]] = {
                "fetch_channel": "w.edb", "source_code": it["code"],
                "source_field": None, "wind_options": "", "scale": 1.0,
                "full_start": it["full_start"], "overlap": "1m",
            }

    # 8. 规模以上工业企业工业增加值（41 行业 × 当月同比/累计同比）
    va_path = os.path.join(SRC, "industry_va_codes.json")
    if os.path.exists(va_path):
        for it in load("industry_va_codes.json")["items"]:
            for suf, ck in (("mom", "mom_code"), ("cum", "cum_code")):
                specs["iva.%s.%s" % (it["key"], suf)] = {
                    "fetch_channel": "w.edb", "source_code": it[ck],
                    "source_field": None, "wind_options": "", "scale": 1.0,
                    "full_start": it["full_start"], "overlap": "1m",
                }
    return specs


def fill(con, specs):
    cols = [c for c, _ in SPEC_COLS]
    sql = "UPDATE metrics SET %s WHERE metric = ?" % ",".join("%s=?" % c for c in cols)
    n = 0
    for metric, s in specs.items():
        cur = con.execute("SELECT 1 FROM metrics WHERE metric = ?", [metric]).fetchone()
        if not cur:
            print("  [跳过] metrics 无此指标:", metric)
            continue
        vals = []
        for c in cols:
            # build_specs 里用键 "offset" 表示平移量，落列名 val_offset
            v = s.get("offset" if c == "val_offset" else c)
            if c == "val_offset" and v is None:
                v = 0.0
            vals.append(v)
        con.execute(sql, vals + [metric])
        n += 1
    return n


def check(con):
    total = con.execute("SELECT count(*) FROM metrics").fetchone()[0]
    rows = con.execute("""
        SELECT fetch_channel, count(*) FROM metrics GROUP BY fetch_channel ORDER BY 2 DESC
    """).fetchall()
    print("指标总数 %d；按通道：" % total)
    for ch, n in rows:
        print("  %-10s %d" % (ch or "(空)", n))
    missing = con.execute("""
        SELECT metric FROM metrics
        WHERE fetch_channel IS NULL
           OR (fetch_channel IN ('w.wsd','w.edb') AND source_code IS NULL)
    """).fetchall()
    if missing:
        print("!! 取数规格不完整 %d 个：" % len(missing))
        for r in missing[:30]:
            print("   ", r[0])
    else:
        print("取数规格完整：所有 wsd/edb 指标都有 source_code")
    # wsd 必须有 source_field（实测多代码+多字段会报错，必须按字段分组）
    bad = con.execute("""
        SELECT metric FROM metrics WHERE fetch_channel='w.wsd' AND source_field IS NULL
    """).fetchall()
    print("wsd 缺 field 的指标：%d %s" % (len(bad), [r[0] for r in bad][:10]))
    return not missing and not bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只检查，不写库")
    a = ap.parse_args()

    specs = build_specs()
    print("[规格] 生成 %d 个指标的取数规格" % len(specs))
    con = db.connect()
    if a.check:
        ok = check(con)
        con.close()
        sys.exit(0 if ok else 1)
    ensure_columns(con)
    n = fill(con, specs)
    con.execute("CHECKPOINT")
    print("[回填] %d 个指标" % n)
    check(con)
    con.close()


if __name__ == "__main__":
    main()
