# -*- coding: utf-8 -*-
"""构建出口看板「产品 × 国别」交叉矩阵数据快照（data/export-data.js）。

数据源
------
DuckDB 中三类原始基础数据的月度出口额：
- export.geo.<地区>.<产品>：17 个地区 sheet 的分产品出口额（万美元）→ 矩阵单元格
- export.product.<产品>：总出口-各类产品（含「总出口」列，万美元）→ 各产品总增速、全口径总增速
- export.country.<指标>：总出口-各国当月值（亿美元/万美元）→ 各区域全产品总增速、总出口

若数据库正被 DBeaver 占用无法连接，自动回退读取同一批入库源数据
data/source/export_raw_basic.json 的 A/B/C 三段（两处数据已核对一致）。

计算口径
--------
同比 = 当月出口金额 / 上年同月出口金额 - 1，单位 %，保留 2 位小数。
矩阵结构（每月一个快照）：
  total          全口径总出口同比
  regions[17]    各区域「全部产品合计」出口同比
  products[38]   各产品「全部目的地合计」出口同比
  cells[38][17]  各产品 × 各区域 出口同比
月份：2017-01 起（A 表总出口分产品原始值从 2016-01 开始，2017-01 才有上年同月）
至最新月份。

用法：python scripts/build_export.py [--from-json]
"""
import datetime
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(BASE, "data", "source", "export_raw_basic.json")
OUT = os.path.join(BASE, "data", "export-data.js")

TOTAL_PRODUCT = "总出口"
OTHER_PRODUCT = "其他"
TOTAL_INDICATOR = "中国:出口金额:当月值"
# 展示别名：数据键（库内 metric 名）保持不变，仅前端展示名替换
PRODUCT_ALIAS = {"电脑": "电脑及零部件"}


def load_meta():
    """从源 JSON 读取表头顺序与 B 表地区→指标映射（仅结构，不含数值）。"""
    p = json.load(open(SRC, encoding="utf-8"))
    regions = list(p["C"].keys())
    products = [h for h in p["C"][regions[0]]["colHeaders"][1:]]
    A, B = p["A"], p["B"]
    if TOTAL_PRODUCT not in A["colHeaders"]:
        sys.exit("A 表缺少「总出口」列")
    missing = [x for x in products if x not in A["colHeaders"]]
    if missing:
        sys.exit("A 表缺少产品列：%s" % ",".join(missing))
    # B 表：第 i 列指标名 ↔ 第 i 个 regionRow2 地区名（i>=1 与数据行对齐）
    region_ind = {}
    for i, ind in enumerate(B["colHeaders"]):
        reg = B["regionRow2"][i] if i < len(B["regionRow2"]) else None
        if reg in regions and reg not in region_ind:
            region_ind[reg] = ind
    missing_r = [r for r in regions if r not in region_ind]
    if missing_r:
        sys.exit("B 表缺少地区指标列：%s" % ",".join(missing_r))
    if TOTAL_INDICATOR not in B["colHeaders"]:
        sys.exit("B 表缺少总出口当月值列")
    return regions, products, region_ind


def load_all_from_db():
    """从 DuckDB 读取三类原始序列。

    返回 (geo, prod_total, country)：
      geo:        {(region, product): {ym: value}}
      prod_total: {product: {ym: value}}
      country:    {indicator: {ym: value}}
    """
    import duckdb
    db_path = os.path.join(BASE, "data", "board.duckdb")
    con = duckdb.connect(db_path, read_only=True)
    try:
        geo_rows = con.execute(
            "SELECT metric, strftime(date, '%Y-%m') AS ym, value "
            "FROM series WHERE metric LIKE 'export.geo.%'"
        ).fetchall()
        prod_rows = con.execute(
            "SELECT metric, strftime(date, '%Y-%m') AS ym, value "
            "FROM series WHERE metric LIKE 'export.product.%'"
        ).fetchall()
        ctry_rows = con.execute(
            "SELECT metric, strftime(date, '%Y-%m') AS ym, value "
            "FROM series WHERE metric LIKE 'export.country.%'"
        ).fetchall()
    finally:
        con.close()

    geo = {}
    for m, ym, v in geo_rows:
        if v is None:
            continue
        reg, prod = m[len("export.geo."):].split(".", 1)
        geo.setdefault((reg, prod), {})[ym] = float(v)

    prod_total = {}
    for m, ym, v in prod_rows:
        if v is None:
            continue
        prod_total.setdefault(m[len("export.product."):], {})[ym] = float(v)

    country = {}
    for m, ym, v in ctry_rows:
        if v is None:
            continue
        country.setdefault(m[len("export.country."):], {})[ym] = float(v)
    return geo, prod_total, country


def load_all_from_json():
    """回退：从 export_raw_basic.json 的 A/B/C 三段读取同样的值。"""
    p = json.load(open(SRC, encoding="utf-8"))
    A, B, C = p["A"], p["B"], p["C"]

    geo = {}
    for region, blk in C.items():
        prods = blk["colHeaders"][1:]
        for row in blk["data"]:
            ym = row[0][:7]
            for j, prod in enumerate(prods, 1):
                v = row[j]
                if v is not None:
                    geo.setdefault((region, prod), {})[ym] = float(v)

    prod_total = {}
    for lab, row in zip(A["rowLabels"], A["data"]):
        ym = lab[:7]
        for j, prod in enumerate(A["colHeaders"]):
            v = row[j]
            if v is not None:
                prod_total.setdefault(prod, {})[ym] = float(v)

    country = {}
    b_headers = B["colHeaders"]
    for row in B["data"]:
        ym = row[0][:7]
        for i in range(1, len(b_headers)):
            v = row[i]
            if v is not None:
                country.setdefault(b_headers[i], {})[ym] = float(v)
    return geo, prod_total, country


def yoy(series, m, prev_m):
    d = series or {}
    cur, prev = d.get(m), d.get(prev_m)
    if cur is None or prev is None or prev == 0:
        return None
    return round((cur / prev - 1.0) * 100.0, 2)


def year_to_date(d):
    """把月度流量序列按自然年累加成「年初至当月」累计序列。"""
    out = {}
    acc = {}
    for ym in sorted(d or {}):
        y = ym[:4]
        acc[y] = acc.get(y, 0.0) + d[ym]
        out[ym] = acc[y]
    return out


def build_country_rows(row_names, ser_by_name, tot_ser, m, prev_m, scale=1.0):
    """分国别表：同比 / 同比拉动 / 占比（总出口序列按 scale 换算到分地区单位）。"""
    tot_ser = tot_ser or {}
    tot_raw, tot_py_raw = tot_ser.get(m), tot_ser.get(prev_m)
    tot = tot_raw * scale if tot_raw is not None else None
    tot_py = tot_py_raw * scale if tot_py_raw is not None else None
    yoy_row, pull_row, share_row = [], [], []
    for name in row_names:
        if name == TOTAL_PRODUCT:
            tv = yoy(tot_ser, m, prev_m)
            yoy_row.append(tv)
            pull_row.append(tv)
            share_row.append(100.0 if tot is not None else None)
            continue
        ser = ser_by_name.get(name) or {}
        cur, py = ser.get(m), ser.get(prev_m)
        yoy_row.append(yoy(ser, m, prev_m))
        pull_row.append(round((cur - py) / tot_py * 100.0, 2)
                        if (cur is not None and py is not None and tot_py) else None)
        share_row.append(round(cur / tot * 100.0, 2)
                         if (cur is not None and tot) else None)
    return {"yoy": yoy_row, "pull": pull_row, "share": share_row}


def main():
    regions, products, region_ind = load_meta()
    use_json = "--from-json" in sys.argv
    data = None
    if not use_json:
        try:
            data = load_all_from_db()
            print("数据源：DuckDB export.geo.* / export.product.* / export.country.*")
        except Exception as e:
            print("DuckDB 不可用（%s），回退读取 export_raw_basic.json" %
                  str(e).splitlines()[0])
    if data is None:
        if not os.path.exists(SRC):
            sys.exit("缺少源数据：%s" % SRC)
        data = load_all_from_json()
        print("数据源：data/source/export_raw_basic.json（A/B/C 段）")
    geo, prod_total, country = data

    # 各序列汇总映射
    region_series = {reg: country.get(region_ind[reg]) for reg in regions}
    total_series = country.get(TOTAL_INDICATOR) or prod_total.get(TOTAL_PRODUCT)
    if not total_series:
        sys.exit("缺少总出口序列")
    region_cum_series = {reg: country.get(region_ind[reg].replace("当月值", "累计值"))
                         for reg in regions}
    total_cum_series = country.get(TOTAL_INDICATOR.replace("当月值", "累计值"))
    for reg in regions:
        if not region_series[reg]:
            sys.exit("缺少地区合计序列：%s" % reg)

    all_months = sorted({ym for d in geo.values() for ym in d})
    # 产品总出口 A 表最早月份 + 12 个月才可算同比
    a_months = sorted(prod_total.get(TOTAL_PRODUCT, {}))
    start = "%d%s" % (int(a_months[0][:4]) + 1, a_months[0][4:]) if a_months else "2017-01"
    latest = all_months[-1]
    months = [m for m in all_months if start <= m <= latest]

    matrix = {}
    matrix_cum = {}
    filled = 0
    total_cells = 0
    # 分产品表：38 个产品 + 其他 + 总出口，逐月输出同比 / 同比拉动 / 占比
    if OTHER_PRODUCT not in prod_total:
        sys.exit("A 表缺少「其他」列")
    row_names = products + [OTHER_PRODUCT, TOTAL_PRODUCT]
    prod_table = {}
    prod_table_cum = {}
    country_row_names = regions + [TOTAL_PRODUCT]
    country_table = {}
    # 分产品×分国别表：先算累计序列（产品系列与各区域×产品系列）
    geo_cum = {k: year_to_date(v) for k, v in geo.items()}
    prod_cum = {k: year_to_date(v) for k, v in prod_total.items()}
    product_country_table = {}
    product_row_names = products + [TOTAL_PRODUCT]
    # 各地区「其他」残差序列 = 地区总出口 − 38 个产品之和（仅当月 38 个产品都有值时计算）
    geo_other = {}
    for reg in regions:
        tot_map = region_series.get(reg) or {}
        res = {}
        for ym, tv in tot_map.items():
            ssum = 0.0
            ok = True
            for prod in products:
                pv = (geo.get((reg, prod)) or {}).get(ym)
                if pv is None:
                    ok = False
                    break
                ssum += pv
            if ok and tv is not None:
                res[ym] = tv - ssum
        geo_other[reg] = res
    geo_other_cum = {reg: year_to_date(v) for reg, v in geo_other.items()}
    country_product_table = {}
    for m in months:
        prev_m = "%d%s" % (int(m[:4]) - 1, m[4:])
        tot = prod_total.get(TOTAL_PRODUCT, {}).get(m)
        tot_py = prod_total.get(TOTAL_PRODUCT, {}).get(prev_m)
        yoy_row, pull_row, share_row = [], [], []
        for name in row_names:
            if name == TOTAL_PRODUCT:
                tv = yoy(prod_total.get(TOTAL_PRODUCT), m, prev_m)
                yoy_row.append(tv)
                pull_row.append(tv)
                share_row.append(100.0 if tot is not None else None)
                continue
            ser = prod_total.get(name) or {}
            cur, py = ser.get(m), ser.get(prev_m)
            yoy_row.append(yoy(ser, m, prev_m))
            pull_row.append(round((cur - py) / tot_py * 100.0, 2)
                            if (cur is not None and py is not None and tot_py) else None)
            share_row.append(round(cur / tot * 100.0, 2)
                             if (cur is not None and tot) else None)
        prod_table[m] = {"yoy": yoy_row, "pull": pull_row, "share": share_row}
        # 分产品表·累计口径：年初至当月累计金额同比 / 拉动 / 占比
        cum_tot = prod_cum.get(TOTAL_PRODUCT, {}).get(m)
        cum_tot_py = prod_cum.get(TOTAL_PRODUCT, {}).get(prev_m)
        cyoy, cpull, cshare = [], [], []
        for name in row_names:
            if name == TOTAL_PRODUCT:
                tv = yoy(prod_cum.get(TOTAL_PRODUCT), m, prev_m)
                cyoy.append(tv)
                cpull.append(tv)
                cshare.append(100.0 if cum_tot is not None else None)
                continue
            ser = prod_cum.get(name) or {}
            c_cur, c_py = ser.get(m), ser.get(prev_m)
            cyoy.append(yoy(ser, m, prev_m))
            cpull.append(round((c_cur - c_py) / cum_tot_py * 100.0, 2)
                         if (c_cur is not None and c_py is not None and cum_tot_py) else None)
            cshare.append(round(c_cur / cum_tot * 100.0, 2)
                          if (c_cur is not None and cum_tot) else None)
        prod_table_cum[m] = {"yoy": cyoy, "pull": cpull, "share": cshare}
        country_table[m] = {
            "cur": build_country_rows(country_row_names, region_series, total_series,
                                      m, prev_m, scale=10000.0),
            "cum": build_country_rows(country_row_names, region_cum_series, total_cum_series,
                                      m, prev_m, scale=10000.0),
        }
        pct_month = {}
        for prod in products:
            cur_map = {reg: geo.get((reg, prod)) for reg in regions}
            cum_map = {reg: geo_cum.get((reg, prod)) for reg in regions}
            tot_cur = prod_total.get(prod)
            tot_cum = prod_cum.get(prod)
            pct_month[prod] = {
                "cur": build_country_rows(country_row_names, cur_map, tot_cur, m, prev_m, scale=1.0),
                "cum": build_country_rows(country_row_names, cum_map, tot_cum, m, prev_m, scale=1.0),
            }
        product_country_table[m] = pct_month
        # 分国别×分产品表：行=38 产品 + 总出口；国别选项含 17 地区 + 总出口（全部目的地）
        cpt_month = {}
        cpt_row_names = row_names  # 38 产品 + 其他 + 总出口
        for reg in regions + [TOTAL_PRODUCT]:
            if reg == TOTAL_PRODUCT:
                cur_map = {prod: prod_total.get(prod) for prod in products}
                cum_map = {prod: prod_cum.get(prod) for prod in products}
                cur_map[OTHER_PRODUCT] = prod_total.get(OTHER_PRODUCT)
                cum_map[OTHER_PRODUCT] = prod_cum.get(OTHER_PRODUCT)
                tot_cur = prod_total.get(TOTAL_PRODUCT)
                tot_cum = prod_cum.get(TOTAL_PRODUCT)
            else:
                cur_map = {prod: geo.get((reg, prod)) for prod in products}
                cum_map = {prod: geo_cum.get((reg, prod)) for prod in products}
                cur_map[OTHER_PRODUCT] = geo_other[reg]
                cum_map[OTHER_PRODUCT] = geo_other_cum[reg]
                tot_cur = region_series[reg]
                tot_cum = region_cum_series[reg]
            cpt_month[reg] = {
                "cur": build_country_rows(cpt_row_names, cur_map, tot_cur, m, prev_m, scale=1.0),
                "cum": build_country_rows(cpt_row_names, cum_map, tot_cum, m, prev_m, scale=1.0),
            }
        country_product_table[m] = cpt_month
        cells = []
        for prod in products:
            row = []
            for reg in regions:
                v = yoy(geo.get((reg, prod)), m, prev_m)
                if v is not None:
                    filled += 1
                total_cells += 1
                row.append(v)
            cells.append(row)
        matrix[m] = {
            "total": yoy(total_series, m, prev_m),
            "regions": [yoy(region_series[reg], m, prev_m) for reg in regions],
            "products": [yoy(prod_total.get(prod), m, prev_m) for prod in products],
            "cells": cells,
        }
        # 累计口径矩阵：年初至当月累计金额同比（对照上年同期累计）
        cum_cells = []
        for prod in products:
            cum_cells.append([yoy(geo_cum.get((reg, prod)), m, prev_m) for reg in regions])
        matrix_cum[m] = {
            "total": yoy(total_cum_series, m, prev_m),
            "regions": [yoy(region_cum_series[reg], m, prev_m) for reg in regions],
            "products": [yoy(prod_cum.get(prod), m, prev_m) for prod in products],
            "cells": cum_cells,
        }

    # 世界地图：说明表 85 国 -> 17 地区分组的映射（国家名用 GeoJSON 英文名）
    map_countries = []
    map_path = os.path.join(os.path.dirname(SRC), "export_country_map.json")
    if os.path.exists(map_path):
        with open(map_path, encoding="utf-8") as f:
            map_countries = json.load(f)
    payload = {
        "meta": {
            "source": "海关总署 / 出口国家产品交叉数据库（2611）",
            "database": "DuckDB export.geo.* / export.product.* / export.country.*",
            "unit": "%",
            "latestMonth": latest,
            "method": "当月出口金额 / 上年同月出口金额 - 1",
            "note": "总出口列/行采用海关总署全口径（全部目的地/全部产品），"
                    "与分项之和可能存在「其他」项差异",
            "regions": len(regions),
            "products": len(products),
            "months": len(months),
            "generatedAt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        },
        "regions": regions,
        "products": products,
        "productNames": [PRODUCT_ALIAS.get(p, p) for p in row_names],
        "months": months,
        "matrix": matrix,
        "matrixCum": matrix_cum,
        "productTable": prod_table,
        "productTableCum": prod_table_cum,
        "countryNames": country_row_names,
        "countryTable": country_table,
        "productCountryTable": product_country_table,
        "countryProductTable": country_product_table,
        "mapCountries": map_countries,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("window.EXPORT_DATA = ")
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")

    lm = matrix[latest]
    print("矩阵：%d 产品 × %d 地区 × %d 个月（%s ~ %s）" %
          (len(products), len(regions), len(months), months[0], latest))
    print("有效同比单元格：%d / %d（%.1f%%）" %
          (filled, total_cells, filled * 100.0 / total_cells if total_cells else 0))
    print("最新月 %s：总出口 %s%% | 首个产品总增速 %s/%s%% | 东盟总增速 %s%%" %
          (latest, lm["total"], products[0], lm["products"][0], lm["regions"][0]))
    pt = prod_table[latest]
    print("分产品表：%d 行（含其他/总出口）× 当月同比/同比拉动/占比 | %s 首个产品占比 %s%%" %
          (len(row_names), latest, pt["share"][0]))
    ptc = prod_table_cum[latest]
    print("分产品表·累计：%d 行 | %s 首个产品累计拉动 %s pp / 占比 %s%%" %
          (len(row_names), latest, ptc["pull"][0], ptc["share"][0]))
    ct = country_table[latest]
    print("分国别表：%d 行 × 当月/累计 × 同比/拉动/占比 | 东盟当月同比 %s%% / 累计同比 %s%%" %
          (len(country_row_names), ct["cur"]["yoy"][0], ct["cum"]["yoy"][0]))
    p1 = product_country_table[latest]["电脑"]
    print("分产品×分国别表：%d 产品 × %d 行 × 当月/累计 | %s 电脑 东盟当月同比 %s%% / 累计同比 %s%%" %
          (len(products), len(country_row_names), latest,
           p1["cur"]["yoy"][0], p1["cum"]["yoy"][0]))
    cp1 = country_product_table[latest]["美国"]
    print("分国别×分产品表：%d 国别 × %d 行(含其他) × 当月/累计 | %s 美国 电脑当月同比 %s%% / 累计同比 %s%%" %
          (len(regions) + 1, len(row_names), latest,
           cp1["cur"]["yoy"][products.index("电脑")], cp1["cum"]["yoy"][products.index("电脑")]))
    print("世界地图国家映射：%d 个国家/地区 -> %d 个地区分组" %
          (len(map_countries), len({c["group"] for c in map_countries})))
    print("输出：%s（%.0f KB）" % (OUT, os.path.getsize(OUT) / 1024.0))


if __name__ == "__main__":
    main()
