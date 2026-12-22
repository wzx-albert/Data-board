# -*- coding: utf-8 -*-
"""构建 data/economic-data.js（宏观板块：中国宏观 + 海外宏观）

数据来源与更新方式
------------------
季度序列（中国 GDP 及三大需求拉动、美国 GDP 及分项）
   唯一数据源是 DuckDB 的 gdp.* 序列（data/board.duckdb），脚本只读不联网。
   Wind 取数 → scripts/etl.py 写入 gdp.* → 本脚本构建前端数据。
   新增季度序列只要进了 DuckDB，本脚本自动纳入，无需改 json。

（10Y 美债等日频资产数据已迁至 scripts/build_assets.py → data/assets-data.js）

用法
----
python scripts/build_data.py            # 构建宏观数据
python scripts/build_data.py --check    # 只校验数据一致性，不写文件
"""
import argparse
import json
import os
import re
import sys
from datetime import date, datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "data", "economic-data.js")
DBPATH = os.path.join(BASE, "data", "board.duckdb")
ISRC = os.path.join(BASE, "data", "source", "industry_profit.json")
ICODES = os.path.join(BASE, "data", "source", "industry_codes.json")
CPICODES = os.path.join(BASE, "data", "source", "cpi_codes.json")
PPICODES = os.path.join(BASE, "data", "source", "ppi_codes.json")
REVENUE_CODES = os.path.join(BASE, "data", "source", "industry_rev_codes.json")
VACODES = os.path.join(BASE, "data", "source", "industry_va_codes.json")
PPI_MONTHS = 3   # PPI 环比表展示近 3 个月

# PPI 行业大类与组内顺序（2026-12-22 用户截图定）：
# 上游原料 → 中游材料 → 中游设备 → 下游消费 → 公用事业，共 41 个行业；
# 表格/图表展示时再按 industry_codes.json 的 hideInTable 略去 5 个小类，剩 36 个主要行业
PPI_GROUPS = [
    ("上游原料", ["coal", "oil", "iron_ore", "nf_ore", "nm_ore", "mining_aux", "other_mine"]),
    ("中游材料", ["oil_proc", "steel", "nonferrous", "chem", "chem_fiber", "rubber",
                "wood", "nm_prod", "recycle"]),
    ("中游设备", ["metal_prod", "gen_equip", "spec_equip", "instrument", "electric",
                "transport", "auto", "electronic", "repair"]),
    ("下游消费", ["agri_food", "food", "beverage", "tobacco", "textile", "apparel",
                "leather", "furniture", "paper", "printing", "cultural", "pharma",
                "other_mfg"]),
    ("公用事业", ["power", "gas", "water"]),
]

# 季度序列 key（对应 DuckDB 的 gdp.<key>）
QKEYS = [
    "cn_gdp_yoy", "cn_contrib_cons", "cn_contrib_cap", "cn_contrib_net",
    "us_gdp_saar", "us_contrib_pce", "us_contrib_inv", "us_contrib_gov", "us_contrib_net",
]


def quarter_label(d):
    """'2011-03-31' -> '2011Q1'"""
    y, m, _ = d.split("-")
    return "%sQ%d" % (y, (int(m) - 1) // 3 + 1)


def pmi_seasonal():
    """从 DuckDB pmi.* 派生 PMI 图结构，供前端「时间序列 / 季节性」两种视图共用。

    返回 { key: { name, dates:["YYYY-MM",...], values:[...], years:[...], byYear:{...} } }
      - dates/values：原始月度序列，用于时间序列视图（横轴为年月）
      - years/byYear：按年拆解（横轴 1-12 月），用于季节性对比视图
    """
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import db
    METRICS = {
        "pmi_manufacturing": ("pmi.manufacturing", "制造业PMI"),
        "pmi_services": ("pmi.services", "服务业PMI"),
        "pmi_construction": ("pmi.construction", "建筑业PMI"),
    }
    con = db.connect()
    try:
        out = {}
        for key, (metric, name) in METRICS.items():
            rows = db.read_series(con, metric)
            by_year = {}
            dates, values = [], []
            for d, v in rows:
                if v is None:
                    continue
                val = round(float(v), 1)
                dates.append(d[:7])          # YYYY-MM
                values.append(val)
                y, m, _ = d.split("-")
                by_year.setdefault(y, [None] * 12)[int(m) - 1] = val
            years = sorted(by_year)
            out[key] = {"name": name, "dates": dates, "values": values,
                        "years": years, "byYear": by_year}
        return out
    finally:
        con.close()


def pmi_subitems():
    """从 DuckDB pmi.sub.* 读制造业 PMI 13 个分项，输出最近两个月对比（图 33 柱状图）。

    返回 { "months": ["YYYY-MM","YYYY-MM"], "items": [{name, values:[v0,v1]}, ...] }
      - items 按用户清单顺序（生产/新订单/.../生产经营预期）
      - months 取库内最后两个不同月份（升序），values 与之对应，缺月为 None
    """
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import db
    ITEMS = [
        ("生产", "pmi.sub.production"),
        ("新订单", "pmi.sub.new_orders"),
        ("新出口订单", "pmi.sub.new_export"),
        ("在手订单", "pmi.sub.backlog"),
        ("产成品库存", "pmi.sub.fg_inventory"),
        ("原材料库存", "pmi.sub.rm_inventory"),
        ("采购量", "pmi.sub.purchase"),
        ("进口", "pmi.sub.import"),
        ("出厂价格", "pmi.sub.ex_factory"),
        ("原材料购进价格", "pmi.sub.rm_purchase_px"),
        ("从业人员", "pmi.sub.employment"),
        ("供应商配送时间", "pmi.sub.delivery"),
        ("生产经营预期", "pmi.sub.expectation"),
    ]
    con = db.connect()
    try:
        series = {}
        all_months = set()
        for name, metric in ITEMS:
            rows = db.read_series(con, metric)
            m = {}
            for d, v in rows:
                if v is None:
                    continue
                ym = d[:7]
                m[ym] = round(float(v), 1)
                all_months.add(ym)
            series[name] = m
        months = sorted(all_months)[-2:]
        items = [{"name": name, "values": [series[name].get(mo) for mo in months]}
                 for name, _ in ITEMS]
        return {"months": months, "items": items}
    finally:
        con.close()


def quarter_demand():
    """图34：三条季度派生序列（投资累计同比 / 社零当季同比 / 出口当季同比）。

    口径（2026-12-22 用户定）：
      - 投资：cn.fai_yoy 取 3/6/9/12 月值（固定资产投资累计同比）
      - 社零：Q1 取 cn.retail_cum_yoy 的 3 月累计同比；Q2-Q4 取 cn.retail_yoy
        当季三个月当月同比的算术平均（三个月须齐全，缺一留空）
      - 出口：cn.export_cum_amt 累计金额按季度做差得当季金额，再算当季同比
    返回 { dates, labels, series }；某季度三条全缺则跳过（如 2026Q4 缺 12 月）。
    """
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import calendar
    import db
    con = db.connect()
    try:
        def load(metric):
            rows = con.execute(
                "SELECT strftime(date, '%Y-%m-%d'), value FROM series "
                "WHERE metric=? AND value IS NOT NULL ORDER BY date", [metric]).fetchall()
            return {d[:7]: float(v) for d, v in rows}
        fai = load("cn.fai_yoy")
        retail = load("cn.retail_yoy")
        retail_cum = load("cn.retail_cum_yoy")
        exp = load("cn.export_cum_amt")
    finally:
        con.close()

    def quarter_amt(y, q):
        end = "%d-%02d" % (y, q * 3)
        if end not in exp:
            return None
        if q == 1:
            return exp[end]
        prev = "%d-%02d" % (y, (q - 1) * 3)
        return exp[end] - exp[prev] if prev in exp else None

    dates, labels = [], []
    inv, sale, expo = [], [], []
    for y in range(2018, 2027):
        for q in (1, 2, 3, 4):
            i = fai.get("%d-%02d" % (y, q * 3))
            if q == 1:
                s = retail_cum.get("%d-03" % y)
            else:
                vals = [retail.get("%d-%02d" % (y, m)) for m in range(q * 3 - 2, q * 3 + 1)]
                s = round(sum(vals) / 3.0, 2) if all(v is not None for v in vals) else None
            cur, prev = quarter_amt(y, q), quarter_amt(y - 1, q)
            e = round((cur / prev - 1) * 100, 2) if cur is not None and prev else None
            if i is None and s is None and e is None:
                continue
            month = q * 3
            dates.append("%d-%02d-%02d" % (y, month, calendar.monthrange(y, month)[1]))
            labels.append("%dQ%d" % (y, q))
            inv.append(i)
            sale.append(s)
            expo.append(e)
    common = {"dates": dates, "labels": labels, "freq": "Q"}
    return {
        "dates": dates, "labels": labels,
        "series": {
            "qd_fai_yoy": dict(common, title="固定资产投资累计同比", unit="%",
                source="国家统计局 / Wind EDB（M0000273，取 3/6/9/12 月）", values=inv),
            "qd_retail_qyoy": dict(common, title="社会消费品零售总额当季同比", unit="%",
                source="国家统计局 / Wind EDB（M0001440 累计 + M0001428 当月）", values=sale),
            "qd_export_qyoy": dict(common, title="出口当季同比", unit="%",
                source="海关总署 / Wind EDB（M0043623 累计金额季度做差）", values=expo),
        },
    }


# 图13 前端序列屏蔽点：2021年2-5月受疫情低基数影响同比高达 83~179%，
# 线形出现孤立尖峰。仅隐藏图表展示，DB 与 industry_profit.json 仍保留真实值。
HIDDEN_IND_PROFIT_POINTS = {"2021-02", "2021-03", "2021-04", "2021-05"}


def industry_series():
    """图13 用的工业利润月度序列：利润总额累计同比 + 正增长行业占比。

    数据由 scripts/build_industry.py 从 DuckDB 派生，缺失时静默跳过。
    分行业金额/增速/拉动走 ind_table()，不进 series（避免图表序列臃肿）。
    """
    if not os.path.exists(ISRC):
        return {}
    p = json.load(open(ISRC, encoding="utf-8"))
    dates, labels, src = p["dates"], p["labels"], p["meta"]["source"]
    total_yoy = list(p["total"]["yoy"])
    for i, lab in enumerate(labels):
        if lab in HIDDEN_IND_PROFIT_POINTS:
            total_yoy[i] = None
    out = {
        "ind_profit_total": {
            "title": "规模以上工业企业利润总额累计同比", "unit": "%", "freq": "M",
            "source": src, "dates": dates, "labels": labels, "values": total_yoy,
        }
    }
    share = p.get("positiveShare")
    if share:
        out["ind_profit_positive_share"] = {
            "title": "利润正增长行业占比", "unit": "%", "freq": "M",
            "source": src, "dates": dates, "labels": labels,
            "values": share["values"],
            "counts": [c["positive"] for c in share["counts"]],
            "totals": [c["valid"] for c in share["counts"]],
        }
    return out


def ind_table():
    """工业利润分行业明细表（样式对齐图19，支持前端切换月份）：
    每个行业输出 金额/同比/拉动 的完整月度序列；占比由前端按
    行业累计利润 ÷ 当月经上工业利润总额 × 100 即时计算。
    前端按所选月份展示「所选月、上月、变化」三组共 12 列。

    industry_codes.json 里标了 hideInTable 的 5 个小类（开采辅助、其他采矿、
    设备修理、废弃资源、其他制造）不进表，但底层数据与 DBeaver 视图仍保留；
    其余 36 个行业的大类分组与行顺序复用 PPI_GROUPS（同图 26：上游原料 →
    中游材料 → 中游设备 → 下游消费 → 公用事业）。
    """
    if not os.path.exists(ISRC):
        return None
    p = json.load(open(ISRC, encoding="utf-8"))
    n = len(p["dates"])
    if n == 0:
        return None
    hidden = set()
    if os.path.exists(ICODES):
        cfg = json.load(open(ICODES, encoding="utf-8"))
        hidden = {x["key"] for x in cfg["industries"] if x.get("hideInTable")}

    def r1(seq):
        return [None if v is None else round(float(v), 1) for v in seq]

    def r2(seq):
        return [None if v is None else round(float(v), 2) for v in seq]

    # 大类分组与顺序复用 PPI_GROUPS（图 26 口径）；隐去的 5 个小类不进表
    by_key = {it["key"]: it for it in p["industries"]}
    order = []
    for gname, keys in PPI_GROUPS:
        for k in keys:
            it = by_key.get(k)
            if it and k not in hidden:
                order.append((it, gname))
    used = {it["key"] for it, _ in order}
    for it in p["industries"]:          # 兜底：未归入 PPI_GROUPS 的行业放末尾
        if it["key"] not in hidden and it["key"] not in used:
            order.append((it, it.get("group") or "其他"))

    rows = []
    for it, gname in order:
        rows.append({
            "key": it["key"], "name": it["name"], "short": it["short"],
            "group": gname,
            "amt": r1(it["amt"]),
            "yoy": r1(it["rate"]),
            "pull": r2(it["pull"]),
        })
    labels = p["labels"]
    return {
        "months": labels,
        "date": labels[-1],
        "prevDate": labels[-2] if n >= 2 else None,
        "total": {"amt": r1(p["total"]["amt"]), "yoy": r1(p["total"]["yoy"])},
        "rows": rows,
        "source": p["meta"]["source"],
    }


# CPI 分项表起点：2001-01 起，此时 CPI 总指数 + 食品/非食品 + 八大类当月环比均已发布
# （核心CPI 2013-01、食品烟酒及在外餐饮/其他用品及服务 2016-01 起有值，早月留空）。
CPI_TABLE_START = "2001-01"


def cpi_table():
    """中国通胀看板 · CPI 分项表（前端可切换月份）。

    行：cpi_codes.json 中除猪肉/牛肉/羊肉（level=sub）外的 41 项，顺序与代码表一致；
    值：每项输出 当月环比(mom) 与 当月同比(yoy) 的完整月度序列（1 位小数），
        当前左表只展示环比列，同比列留给后续图表复用。
    月份轴：2001-01 起（见 CPI_TABLE_START），缺失留 None。
    """
    if not os.path.exists(CPICODES):
        return None
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import db
    cfg = json.load(open(CPICODES, encoding="utf-8"))
    items = [it for it in cfg["items"] if it.get("level") != "sub"]
    con = db.connect()
    try:
        raw = {}
        for it in items:
            for suf in ("mom", "yoy"):
                m = "cpi.%s.%s" % (it["key"], suf)
                rows = con.execute(
                    "SELECT strftime(date, '%Y-%m'), value FROM series WHERE metric = ?",
                    [m]).fetchall()
                raw[m] = {lab: v for lab, v in rows}
    finally:
        con.close()

    # 月份轴：总指数当月环比存在的月份，且不早于 CPI_TABLE_START
    all_months = sorted(raw.get("cpi.total.mom", {}).keys())
    months = [m for m in all_months if m >= CPI_TABLE_START]
    if not months:
        return None

    def r1(seq):
        return [None if v is None else round(float(v), 1) for v in seq]

    rows = []
    for it in items:
        mom, yoy = [], []
        for m in months:
            mom.append(raw["cpi.%s.mom" % it["key"]].get(m))
            yoy.append(raw["cpi.%s.yoy" % it["key"]].get(m))
        rows.append({
            "key": it["key"], "name": it["name"], "level": it["level"],
            "mom": r1(mom), "yoy": r1(yoy),
        })
    return {
        "months": months,
        "date": months[-1],
        "rows": rows,
        "source": "国家统计局 / Wind EDB（cpi_codes.json 88 条序列）",
    }

def ppi_table():
    """中国通胀看板 · PPI 环比表（近 3 个月，总体 + 36 个主要工业行业，按大类分组）。

    行顺序：总体在最前，其后按 PPI_GROUPS 的大类顺序与组内顺序排列（上游原料 →
    中游材料 → 中游设备 → 下游消费 → 公用事业）；每行带 group 字段供前端合并大类列。
    与图 15 一致，按 industry_codes.json 的 hideInTable 略去 5 个小类
    （开采辅助、其他采矿、废弃资源、其他制造、设备修理），DB 与视图仍保留全部 41 行业。
    值直接取 DuckDB 的 ppi.<key>.mom —— 已由 ETL 按取数规格换算为环比百分比
    （行业 = Wind「上月=100」指数 - 100，总体 M0049160 本身即 %），1 位小数。
    月份轴：以总体环比的最新月份为终点，往前取 3 个自然月（不足留 None）。
    """
    if not os.path.exists(PPICODES):
        return None
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import db
    cfg = json.load(open(PPICODES, encoding="utf-8"))
    items = cfg["items"]
    hidden = set()
    if os.path.exists(ICODES):
        icfg = json.load(open(ICODES, encoding="utf-8"))
        hidden = {x["key"] for x in icfg["industries"] if x.get("hideInTable")}
    con = db.connect()
    try:
        raw = {}
        for it in items:
            m = "ppi.%s.mom" % it["key"]
            rows = con.execute(
                "SELECT strftime(date, '%Y-%m'), value FROM series WHERE metric = ?",
                [m]).fetchall()
            raw[it["key"]] = {lab: v for lab, v in rows}
    finally:
        con.close()

    total_months = sorted(raw.get("total", {}).keys())
    if not total_months:
        total_months = sorted({m for d in raw.values() for m in d})
    if not total_months:
        return None
    last = total_months[-1]

    # 近 PPI_MONTHS 个自然月（升序，含最新月；前端反序显示，图 27 按索引取当月/上月）
    y, mo = int(last[:4]), int(last[5:7])
    months = []
    for k in range(PPI_MONTHS - 1, -1, -1):
        yy, mm = y, mo - k
        while mm <= 0:
            mm += 12
            yy -= 1
        months.append("%04d-%02d" % (yy, mm))

    by_key = {it["key"]: it for it in items}
    order = []      # (key, 大类名)
    if "total" in by_key:
        order.append(("total", ""))
    seen = set()
    for gname, keys in PPI_GROUPS:
        for k in keys:
            if k in by_key and k not in seen and k not in hidden:
                order.append((k, gname))
                seen.add(k)
    for it in items:            # 兜底：未归类的行业放末尾
        if it["key"] != "total" and it["key"] not in seen and it["key"] not in hidden:
            order.append((it["key"], "其他"))
            seen.add(it["key"])

    rows = []
    for k, gname in order:
        it = by_key[k]
        vals = [raw[k].get(m) for m in months]
        rows.append({
            "key": k, "name": it["name"],
            "short": it.get("short") or it["name"],
            "group": gname,
            "level": "total" if k == "total" else "item",
            "mom": [None if v is None else round(float(v), 1) for v in vals],
        })
    return {
        "months": months, "date": last,
        "groups": [g for g, _ in PPI_GROUPS],
        "rows": rows,
        "source": "国家统计局 / Wind EDB（ppi_codes.json 84 条序列）",
    }


def ppi_yoy_table():
    """中国通胀看板 · PPI 同比表（图 28/29 共用，全月份序列）。

    行口径与 ppi_table() 完全一致：总体 + 36 个主要行业（按 PPI_GROUPS 大类顺序，
    按 industry_codes.json 的 hideInTable 略去 5 个小类），每行带 group 字段。
    月份轴：以 ppi.total.yoy 的全部日期为准（1996-10 起），早期未发布的行业留 None。
    图 28 用当月/上月/变化与月份下拉，图 29 用单分项同比历史曲线。
    """
    if not os.path.exists(PPICODES):
        return None
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import db
    cfg = json.load(open(PPICODES, encoding="utf-8"))
    items = cfg["items"]
    hidden = set()
    if os.path.exists(ICODES):
        icfg = json.load(open(ICODES, encoding="utf-8"))
        hidden = {x["key"] for x in icfg["industries"] if x.get("hideInTable")}

    con = db.connect()
    try:
        raw = {}
        for it in items:
            m = "ppi.%s.yoy" % it["key"]
            rows = con.execute(
                "SELECT strftime(date, '%Y-%m'), value FROM series WHERE metric = ?",
                [m]).fetchall()
            raw[it["key"]] = {lab: v for lab, v in rows}
    finally:
        con.close()

    months = sorted(raw.get("total", {}).keys())
    if not months:
        months = sorted({m for d in raw.values() for m in d})
    if not months:
        return None

    by_key = {it["key"]: it for it in items}
    order = []
    if "total" in by_key:
        order.append(("total", ""))
    seen = set()
    for gname, keys in PPI_GROUPS:
        for k in keys:
            if k in by_key and k not in seen and k not in hidden:
                order.append((k, gname))
                seen.add(k)
    for it in items:                # 兜底：未归类的行业放末尾
        if it["key"] != "total" and it["key"] not in seen and it["key"] not in hidden:
            order.append((it["key"], "其他"))
            seen.add(it["key"])

    rows = []
    for k, gname in order:
        it = by_key[k]
        vals = [raw[k].get(m) for m in months]
        rows.append({
            "key": k, "name": it["name"],
            "short": it.get("short") or it["name"],
            "group": gname,
            "level": "total" if k == "total" else "item",
            "yoy": [None if v is None else round(float(v), 1) for v in vals],
        })
    return {
        "months": months, "date": months[-1],
        "groups": [g for g, _ in PPI_GROUPS],
        "rows": rows,
        "source": "国家统计局 / Wind EDB（ppi_codes.json 84 条序列）",
    }


def ppi_pull_table():
    """中国通胀看板 · 分行业 PPI 拉动瀑布（图 30，横向瀑布，参照图 19B）。

    权重 = 去年同期（目标月 − 12 个月）分行业累计营业收入 / 同期整体累计营业收入
    （DB 的 industry.rev.*，累计值）；拉动 = 当月行业 PPI 同比 × 权重（百分点 pp）。
    行业口径与图 26/28 一致：36 个主要行业（略去 hideInTable 的 5 个小类）；
    总体 PPI 同比与 36 项拉动之和一并输出供对照。收入 1 月无发布，故对应 1 月跳过。
    """
    if not os.path.exists(PPICODES) or not os.path.exists(REVENUE_CODES):
        return None
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import db
    pcfg = json.load(open(PPICODES, encoding="utf-8"))
    rcfg = json.load(open(REVENUE_CODES, encoding="utf-8"))
    hidden = set()
    if os.path.exists(ICODES):
        icfg = json.load(open(ICODES, encoding="utf-8"))
        hidden = {x["key"] for x in icfg["industries"] if x.get("hideInTable")}

    con = db.connect()
    try:
        yoy = {}
        for it in pcfg["items"]:
            rows = con.execute(
                "SELECT strftime(date, '%Y-%m'), value FROM series WHERE metric = ?",
                ["ppi.%s.yoy" % it["key"]]).fetchall()
            yoy[it["key"]] = {m: v for m, v in rows}
        rev = {}
        for it in rcfg["industries"] + [rcfg["total"]]:
            rows = con.execute(
                "SELECT strftime(date, '%Y-%m'), value FROM series WHERE metric = ?",
                ["industry.rev.%s" % it["key"]]).fetchall()
            rev[it["key"]] = {m: v for m, v in rows}
    finally:
        con.close()

    by_key = {it["key"]: it for it in pcfg["items"]}
    order = []
    seen = set()
    for gname, keys in PPI_GROUPS:
        for k in keys:
            if k in by_key and k not in seen and k not in hidden:
                order.append((k, gname))
                seen.add(k)
    for it in pcfg["items"]:            # 兜底：未归类的行业放末尾
        if it["key"] != "total" and it["key"] not in seen and it["key"] not in hidden:
            order.append((it["key"], "其他"))
            seen.add(it["key"])

    def prev_year(m):
        return "%d-%s" % (int(m[:4]) - 1, m[5:])

    total_rev = rev.get("total", {})
    months = [m for m in sorted(yoy.get("total", {}).keys())
              if total_rev.get(prev_year(m)) and total_rev[prev_year(m)] > 0]
    if not months:
        return None
    weight_months = [prev_year(m) for m in months]

    rows = []
    for k, gname in order:
        it = by_key[k]
        r = {
            "key": k, "name": it["name"], "short": it.get("short") or it["name"],
            "group": gname, "yoy": [], "weight": [], "pull": [],
        }
        for m, pm in zip(months, weight_months):
            yv = yoy.get(k, {}).get(m)
            rv = rev.get(k, {}).get(pm)
            tv = total_rev.get(pm)
            w = (float(rv) / float(tv)) if (rv is not None and tv) else None
            pull = (float(yv) * w) if (yv is not None and w is not None) else None
            r["yoy"].append(None if yv is None else round(float(yv), 1))
            r["weight"].append(None if w is None else round(w, 4))
            r["pull"].append(None if pull is None else round(pull, 3))
        rows.append(r)

    tot = yoy.get("total", {})
    total_yoy = [None if tot.get(m) is None else round(float(tot[m]), 1) for m in months]
    sum_pull = []
    for i in range(len(months)):
        vals = [r["pull"][i] for r in rows if r["pull"][i] is not None]
        sum_pull.append(round(sum(vals), 2) if vals else None)
    return {
        "months": months, "weight_months": weight_months, "date": months[-1],
        "groups": [g for g, _ in PPI_GROUPS],
        "rows": rows, "total_yoy": total_yoy, "sum_pull": sum_pull,
        "source": "国家统计局 / Wind EDB（ppi_codes.json + industry_rev_codes.json）",
    }


MACRO_HEAT_ROWS = [
    # (group, name, freq, metric 或特殊 key)
    ("GDP", "GDP", "当季", "gdp.cn_gdp_yoy"),
    ("生产", "工业增加值", "当月", "cn.industrial_add_yoy"),
    ("生产", "服务业生产", "当月", "cn.services_index_yoy"),
    ("内需", "消费", "当月", "cn.retail_yoy"),
    ("内需", "投资", "累计", "cn.fai_yoy"),
    ("内需", "基建", "累计", "cn.fai_infra_yoy"),
    ("内需", "制造业", "累计", "cn.fai_mfg_yoy"),
    ("内需", "房地产", "累计", "cn.re_invest_yoy"),
    ("内需", "地产销售", "当月", "__re_sales_yoy__"),
    ("外贸", "出口", "当月", "__export__"),
    ("物价", "CPI", "当月", "cpi.total.yoy"),
    ("物价", "PPI", "当月", "ppi.total.yoy"),
    ("金融", "社融", "存量", "cn.tsf_stock_yoy"),
    ("财政", "预算支出", "累计", "cn.fiscal_exp_yoy"),
    ("财政", "基金支出", "累计", "cn.govfund_exp_yoy"),
]


def macro_heat_table():
    """中国宏观看板 · 重点经济数据热力表（图 31，置顶）。

    返回完整月度数据字典 data{key:{YYYY-MM:value}} 与可选月份 options（去掉 1 月），
    前端按选定月份动态切「过去 11 个月（不含 1 月）」窗口；行按 GDP / 生产 / 内需 /
    外贸 / 物价 / 金融 / 财政 分组，值取 DB 月度同比（累计或当月，见 freq 列）。
    两个特殊口径：
      - 地产销售（当月同比）：DB 只有商品房销售面积累计值 cn.re_sales_area，
        先按「当月 = 本月累计 − 上月累计」（2 月取累计本身，1-2 月合并）算出
        当月值，再与去年同月当月值比得同比。
      - 出口：2 月用累计同比 cn.export_cum_yoy（1-2 月合并发布），3-12 月用
        当月同比 cn.export_yoy。
    """
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import db
    con = db.connect()
    try:
        data = {}
        for _, _, _, key in MACRO_HEAT_ROWS:
            if key.startswith("__"):
                continue
            rows = con.execute(
                "SELECT strftime(date, '%Y-%m'), value FROM series WHERE metric = ?",
                [key]).fetchall()
            data[key] = {m: v for m, v in rows}
        area = dict(con.execute(
            "SELECT strftime(date, '%Y-%m'), value FROM series "
            "WHERE metric = 'cn.re_sales_area'").fetchall())
        # 出口两序列不在 MACRO_HEAT_ROWS 中（由 __export__ 特殊分支取值），单独读
        data["cn.export_yoy"] = dict(con.execute(
            "SELECT strftime(date, '%Y-%m'), value FROM series "
            "WHERE metric = 'cn.export_yoy'").fetchall())
        data["cn.export_cum_yoy"] = dict(con.execute(
            "SELECT strftime(date, '%Y-%m'), value FROM series "
            "WHERE metric = 'cn.export_cum_yoy'").fetchall())
    finally:
        con.close()

    # ---- 地产销售当月同比：累计值差分 → 当月值 → 同比 ----
    def mval(m):
        """某月当月销售面积（万平方米）：2 月=累计值本身（1-2 月合并），
        其余月份 = 本月累计 − 上月累计。"""
        y, mo = int(m[:4]), int(m[5:])
        cur = area.get(m)
        if cur is None:
            return None
        if mo == 2:
            return cur
        prev = area.get("%d-%02d" % (y, mo - 1))
        if prev is None:
            return None
        return cur - prev

    re_yoy = {}
    for m in sorted(area.keys()):
        y, mo = int(m[:4]), int(m[5:])
        pm = "%d-%02d" % (y - 1, mo)
        a, b = mval(m), mval(pm)
        if a is not None and b is not None and b > 0:
            re_yoy[m] = (a / b - 1.0) * 100.0

    # 出口特殊口径：2 月用累计同比（1-2 月合并发布），3-12 月用当月同比
    export_map = {}
    for m, v in data.get("cn.export_yoy", {}).items():
        export_map[m] = v
    for m, v in data.get("cn.export_cum_yoy", {}).items():
        if int(m[5:]) == 2:
            export_map[m] = v

    # 输出完整月度数据字典，前端按选定月份动态切「过去 11 个月（不含 1 月）」窗口。
    # data 只保留表格实际用到的 key（特殊口径已算好）；月份轴取所有 key 的并集。
    final_data = {}
    for _, _, _, key in MACRO_HEAT_ROWS:
        if key == "__re_sales_yoy__":
            final_data[key] = re_yoy
        elif key == "__export__":
            final_data[key] = export_map
        else:
            final_data[key] = data.get(key, {})
    all_months = sorted(set().union(*[set(d) for d in final_data.values()]))
    # 下拉可选月份：去掉 1 月（用户口径"不含 1 月"），降序，默认最新月
    options = [m for m in reversed(all_months) if m[5:7] != "01"]
    latest = options[0] if options else ""
    rows = [
        {"group": g, "name": n, "freq": f, "key": k}
        for g, n, f, k in MACRO_HEAT_ROWS
    ]

    return {
        "months": all_months, "options": options, "default": latest, "date": latest,
        "data": final_data,
        "groups": ["GDP", "生产", "内需", "外贸", "物价", "金融", "财政"],
        "rows": rows,
        "source": "国家统计局 / Wind EDB（cn.* 中国经济月度 + CPI/PPI + GDP）",
    }


def industry_va_table():
    """工业利润页 · 图13下方「规模以上工业企业工业增加值」分组热力表（图35）。

    从 DuckDB 读 iva.<key>.mom / iva.<key>.cum（41 行业 × 当月同比/累计同比，82 码），
    展示 36 个主要行业（按 hideInTable 略去 5 小类），大类分组与顺序复用 PPI_GROUPS。
    前端按所选月份取过去 12 个「非 1 月」月份，支持当月/累计切换；2 月当月同比
    Wind 不发布，前端在当月口径下自动取累计同比替代；最右「相比上月」为 0 居中数据条。
    """
    if not os.path.exists(VACODES):
        return None
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import db
    cfg = json.load(open(VACODES, encoding="utf-8"))
    by_key = {it["key"]: it for it in cfg["items"]}
    hidden = set()
    if os.path.exists(ICODES):
        hidden = {x["key"] for x in json.load(open(ICODES, encoding="utf-8"))["industries"]
                  if x.get("hideInTable")}
    con = db.connect()
    try:
        db_rows = con.execute(
            "SELECT metric, strftime(date,'%Y-%m'), value FROM series "
            "WHERE metric LIKE 'iva.%' ORDER BY metric, date").fetchall()
    finally:
        con.close()
    data = {}
    for met, m, v in db_rows:
        data.setdefault(met, {})[m] = v

    order = []
    for gname, keys in PPI_GROUPS:
        for k in keys:
            if k in by_key and k not in hidden:
                order.append((k, gname))
    for k in by_key:
        if k not in hidden and k not in {x[0] for x in order}:
            order.append((k, "其他"))

    options = sorted({m for d in data.values() for m in d if m[5:7] != "01"}, reverse=True)
    rows = [
        {"key": k, "group": g, "name": by_key[k]["name"], "short": by_key[k]["short"],
         "mom": "iva.%s.mom" % k, "cum": "iva.%s.cum" % k}
        for k, g in order
    ]
    return {
        "options": options, "default": options[0] if options else "",
        "date": options[0] if options else "",
        "groups": [g for g, _ in PPI_GROUPS],
        "rows": rows, "data": data,
        "source": "国家统计局 / Wind EDB（中国工业.xlsx，41 行业 × 当月/累计同比）",
    }


def load_quarters():
    """从 DuckDB 读 gdp.* 序列，对齐到统一季度日期轴。

    以 cn_gdp_yoy 的日期为准（最全，63 期），其他序列按日期补齐，
    缺失期留 None（如 cn_contrib_* 早期无值）。
    """
    if not os.path.exists(DBPATH):
        sys.exit(f"缺少数据库文件：{DBPATH}，请先运行 python scripts/etl.py --full 建库取数")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import db
    con = db.connect()
    try:
        raw = {}
        for k in QKEYS:
            rows = con.execute(
                "SELECT strftime(date, '%Y-%m-%d'), value FROM series "
                "WHERE metric = ? ORDER BY date", ["gdp." + k]
            ).fetchall()
            raw[k] = {d: v for d, v in rows}
    finally:
        con.close()

    dates = sorted(raw.get("cn_gdp_yoy", {}).keys())
    if not dates:
        sys.exit("DuckDB 中无 gdp.cn_gdp_yoy 数据，请先入库")

    labels = [quarter_label(d) for d in dates]
    series = {}
    for k in QKEYS:
        vals = [raw[k].get(d) for d in dates] if k in raw else [None] * len(dates)
        series[k] = {"values": vals}
    return {"dates": dates, "labels": labels, "series": series}


def check_quarters(q):
    dates, labels = q["dates"], q["labels"]
    if len(dates) != len(labels):
        sys.exit(f"季度 dates({len(dates)}) 与 labels({len(labels)}) 长度不一致")
    for k, v in q["series"].items():
        vals = v["values"]
        if len(vals) != len(dates):
            sys.exit(f"序列 {k} 长度 {len(vals)} 与期数 {len(dates)} 不一致")
    for i in range(1, len(dates)):
        if dates[i] <= dates[i - 1]:
            sys.exit(f"季度日期未递增：{dates[i-1]} -> {dates[i]}")
    return True


def bump_cache_version():
    idx = os.path.join(BASE, "index.html")
    if not os.path.exists(idx):
        return
    html = open(idx, encoding="utf-8").read()
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    new, n = re.subn(r"(data/economic-data\.js\?v=)[\w\.\-]+", r"\g<1>" + stamp, html)
    if n == 0:
        new, n = re.subn(r'(src="data/economic-data\.js)"', r'\g<1>?v=' + stamp + '"', html)
    if n:
        open(idx, "w", encoding="utf-8").write(new)
        print(f"[cache] index.html economic-data.js 版本号 -> {stamp}")


def build(check_only=False):
    q = load_quarters()
    check_quarters(q)
    qdates, qlabels = q["dates"], q["labels"]
    sv = {k: v["values"] for k, v in q["series"].items()}

    # 净出口：优先用官方值（G0001784），缺失期用残差兜底（GDP - 消费 - 投资 - 政府）
    net = []
    official_net = sv.get("us_contrib_net", [])
    for i in range(len(qdates)):
        v = official_net[i] if i < len(official_net) else None
        if v is None:
            parts = [sv["us_gdp_saar"][i], sv["us_contrib_pce"][i],
                     sv["us_contrib_inv"][i], sv["us_contrib_gov"][i]]
            v = None if any(p is None for p in parts) else round(parts[0] - sum(parts[1:]), 2)
        net.append(v)
    sv["us_contrib_net"] = net

    if check_only:
        print(f"[check] 季度 {len(qdates)} 期：{qdates[0]} → {qdates[-1]}，各序列等长 ✓")
        return

    payload = {
        "meta": {
            "generatedAt": date.today().isoformat(),
            "note": "季度数据来自 DuckDB gdp.*（Wind EDB），前端只读已构建的 js",
        },
        "series": {
            "cn_gdp_yoy": {
                "title": "中国 GDP 不变价当季同比", "unit": "%", "freq": "Q",
                "source": "国家统计局 / Wind EDB（M0039354）",
                "dates": qdates, "labels": qlabels, "values": sv["cn_gdp_yoy"],
            },
            "cn_contrib_cons": {
                "title": "最终消费支出拉动", "unit": "pct", "freq": "Q",
                "source": "国家统计局 / Wind EDB（M6001137）",
                "dates": qdates, "labels": qlabels, "values": sv["cn_contrib_cons"],
            },
            "cn_contrib_cap": {
                "title": "资本形成总额拉动", "unit": "pct", "freq": "Q",
                "source": "国家统计局 / Wind EDB（M6001138）",
                "dates": qdates, "labels": qlabels, "values": sv["cn_contrib_cap"],
            },
            "cn_contrib_net": {
                "title": "货物和服务净出口拉动", "unit": "pct", "freq": "Q",
                "source": "国家统计局 / Wind EDB（M6001139）",
                "dates": qdates, "labels": qlabels, "values": sv["cn_contrib_net"],
            },
            "us_gdp_saar": {
                "title": "美国实际 GDP 季调环比折年率", "unit": "%", "freq": "Q",
                "source": "美国经济分析局 / Wind EDB（G0000002）",
                "dates": qdates, "labels": qlabels, "values": sv["us_gdp_saar"],
            },
            "us_contrib_pce": {
                "title": "个人消费支出拉动", "unit": "pct", "freq": "Q",
                "source": "BEA / Wind EDB（G0001773）",
                "dates": qdates, "labels": qlabels, "values": sv["us_contrib_pce"],
            },
            "us_contrib_inv": {
                "title": "国内私人投资拉动", "unit": "pct", "freq": "Q",
                "source": "BEA / Wind EDB（G0001777）",
                "dates": qdates, "labels": qlabels, "values": sv["us_contrib_inv"],
            },
            "us_contrib_gov": {
                "title": "政府支出拉动", "unit": "pct", "freq": "Q",
                "source": "BEA / Wind EDB（G1140985；待换 G0001791 补齐 2026Q3）",
                "dates": qdates, "labels": qlabels, "values": sv["us_contrib_gov"],
            },
            "us_contrib_net": {
                "title": "净出口拉动", "unit": "pct", "freq": "Q",
                "source": "残差估算（待换 Wind G0001784 官方值）",
                "dates": qdates, "labels": qlabels, "values": sv["us_contrib_net"],
            },
        },
    }
    # 工业利润月度序列（总量同比 + 8 行业拉动 + 残差），与季度序列并存
    payload["series"].update(industry_series())
    # 图34：投资/社零/出口三条季度派生序列（与图1左右并排）
    qd = quarter_demand()
    payload["series"].update(qd["series"])
    payload["quarter_demand"] = {"dates": qd["dates"], "labels": qd["labels"]}
    # 工业利润全行业明细表（金额最新一期 + 同比/拉动/占比 当月与上月），二维结构放顶层
    payload["ind_table"] = ind_table()
    # 中国通胀：CPI 分项月度表（41 项 × 当月环比/同比，前端切换月份）
    payload["cpi_table"] = cpi_table()
    # 中国通胀：PPI 环比表（近 6 个月，总体 + 41 行业；图26/图27 共用）
    payload["ppi_table"] = ppi_table()
    payload["ppi_yoy_table"] = ppi_yoy_table()
    payload["ppi_pull_table"] = ppi_pull_table()
    # 中国宏观看板置顶：重点经济数据热力表（2-12 月，分组成组）
    payload["macro_heat_table"] = macro_heat_table()
    # 工业利润页图13下方：工业增加值分组分行业热力表（当月/累计切换，2-12 月）
    payload["industry_va_table"] = industry_va_table()
    # PMI 季节性对比（每年一条线，横轴 1-12 月），二维结构放顶层
    payload["pmi_seasonal"] = pmi_seasonal()
    # 制造业 PMI 13 分项最近两个月对比（图 33 柱状图）
    payload["pmi_subitems"] = pmi_subitems()

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("window.ECONOMIC_DATA = ")
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    print(f"[out] {OUT}  {os.path.getsize(OUT)} bytes")
    bump_cache_version()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只校验不写文件")
    a = ap.parse_args()
    build(check_only=a.check)
