# -*- coding: utf-8 -*-
"""从 DuckDB 的 industry.* 序列派生工业利润数据，写入 data/source/industry_profit.json。

输出两类内容：
1. 全部行业的「金额 / 增速 / 增速变动 / 拉动」月度序列，供前端明细表使用（最新一期展示）。
2. 利润正增长的行业占比序列（41 个行业大类，按当期有数据的行业为分母），供图 13 使用。

口径
----
- 总量累计同比：直接用 Wind 官方累计同比（M0000557），不自行反推。
- 分行业累计同比 / 累计值：直接用各行业官方 yoy / amt 序列。
- 金额：行业 amt（万元）÷10000 转亿元；总量 amt 本就是亿元。
- 增速变动：本期累计同比 − 上期累计同比（百分点）。
- 分行业拉动：上年同期行业利润占比 × 本期行业官方增速（仅供明细表使用）。
    占比 = 去年同月行业累计利润(万元) ÷ 去年同月总利润(亿元×10000)。
- 正增长行业占比：当期累计同比 > 0 的行业数 / 当期有同比数据的行业数；
    早年部分行业无数据时以有效行业为分母，counts 字段保留「正增长数/有效数」供 tooltip 展示。

频率：月度（1-2 月合并发布，2 月点为 1-2 月累计）。起点 2012。

用法：python scripts/build_industry.py
"""
import json
import os
import sys

import db

BASE = db.BASE
SRC = os.path.join(BASE, "data", "source")
OUT = os.path.join(SRC, "industry_profit.json")
CODES = os.path.join(SRC, "industry_codes.json")

YI_TO_WAN = 10000.0          # 总量 amt 亿元 → 万元
MIN_DATE = "2012-01-01"


def prev_year(d):
    y, rest = d.split("-", 1)
    return "%04d-%s" % (int(y) - 1, rest)


def main():
    cfg = json.load(open(CODES, encoding="utf-8"))
    inds = cfg["industries"]
    keys = [i["key"] for i in inds]
    meta_of = {i["key"]: i for i in inds}

    con = db.connect()
    S = {}
    for m in [x for x, _, _, _ in db.metrics(con) if x.startswith("industry.")]:
        S[m] = dict(db.read_series(con, m))

    dates = sorted(d for d in S.get("industry.total.yoy", {}) if d >= MIN_DATE)
    if not dates:
        sys.exit("库中无 industry.total.yoy 数据，请先运行 python scripts/etl.py --metric 'industry.*' --full")

    total_yoy = [S["industry.total.yoy"][d] for d in dates]
    labels = [d[:7] for d in dates]
    # 总量金额（亿元）：本期用于表格展示，上年同期用于算拉动基数
    total_amt = [S.get("industry.total.amt", {}).get(d) for d in dates]

    # 全部行业四列序列
    amts, rates, rate_chgs, pulls = {}, {}, {}, {}
    for k in keys:
        amts[k], rates[k], rate_chgs[k], pulls[k] = [], [], [], []

    for idx, d in enumerate(dates):
        t = S["industry.total.yoy"][d]
        pd_ = prev_year(d)
        tamt_prev = S.get("industry.total.amt", {}).get(pd_)
        base_wan = tamt_prev * YI_TO_WAN if tamt_prev else None
        for k in keys:
            r = S.get("industry.%s.yoy" % k, {}).get(d)
            amt_now = S.get("industry.%s.amt" % k, {}).get(d)   # 万元
            amt_prev = S.get("industry.%s.amt" % k, {}).get(pd_)
            rates[k].append(r)
            amts[k].append(round(amt_now / YI_TO_WAN, 1) if amt_now is not None else None)
            # 增速变动 = 本期 − 上月（累计同比之差）
            if idx > 0:
                rp = S.get("industry.%s.yoy" % k, {}).get(dates[idx - 1])
                rate_chgs[k].append(round(r - rp, 1) if (r is not None and rp is not None) else None)
            else:
                rate_chgs[k].append(None)
            if r is None or amt_prev is None or not base_wan:
                pulls[k].append(None)
            else:
                pulls[k].append(round(amt_prev / base_wan * r, 4))

    # 图 13：利润正增长行业占比（41 个行业大类，分母为当期有同比数据的行业）
    pos_values, pos_counts = [], []
    for d in dates:
        rs = [S.get("industry.%s.yoy" % k, {}).get(d) for k in keys]
        valid = [r for r in rs if r is not None]
        pos = sum(1 for r in valid if r > 0)
        pos_values.append(round(pos / len(valid) * 100, 1) if valid else None)
        pos_counts.append({"positive": pos, "valid": len(valid)})

    ind_payload = []
    for k in keys:
        m = meta_of[k]
        ind_payload.append({
            "key": k, "name": m["name"], "short": m.get("short", m["name"]),
            "group": m.get("group", "其他"),
            "amt": amts[k], "rate": rates[k], "rateChg": rate_chgs[k], "pull": pulls[k],
        })

    payload = {
        "meta": {
            "note": "规模以上工业企业利润总额；金额=累计值(亿元)，增速=累计同比，增速变动=环比上月的累计同比之差，拉动=上年同期行业利润占比×行业增速；正增长占比=当期累计同比>0 的行业数/有数据行业数",
            "source": "国家统计局 / Wind EDB（M0000557 等）",
            "freq": "M", "generatedFrom": "DuckDB industry.*",
        },
        "dates": dates, "labels": labels,
        "total": {"name": cfg["total"]["name"], "yoy": total_yoy, "amt": total_amt},
        "industries": ind_payload,
        "positiveShare": {
            "name": "正增长行业占比", "industries": len(keys),
            "values": pos_values, "counts": pos_counts,
        },
    }
    os.makedirs(SRC, exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    print("[out] %s  %d 期  %d 行业  %d bytes" %
          (OUT, len(dates), len(ind_payload), os.path.getsize(OUT)))
    print("  总量最新 %s = %.1f%%，金额 %s 亿元" %
          (dates[-1], total_yoy[-1], total_amt[-1]))
    i = len(dates) - 1
    print("  正增长行业占比最新 %s = %s%%（%d/%d）" %
          (dates[-1], pos_values[i], pos_counts[i]["positive"], pos_counts[i]["valid"]))
    print("  最新明细（前 8）：")
    for it in ind_payload[:8]:
        i = len(dates) - 1
        print("    %-8s 金额%8s亿 增速%7s 变动%6s 拉动%6s" %
              (it["short"], it["amt"][i], it["rate"][i], it["rateChg"][i], it["pull"][i]))


if __name__ == "__main__":
    main()
