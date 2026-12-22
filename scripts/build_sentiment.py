# -*- coding: utf-8 -*-
"""
构建 data/sentiment-data.js（A 股情绪板块数据）

原料：data/source/sentiment.json
    {
      "meta": {"source": "...", "start": "2005-01-04", "end": "..."},
      "dates": ["2005-01-04", ...],                  # 交易日，升序
      "raw": {
        "amount":        [...],   # A股成交额（元）
        "mktcap_total":  [...],   # A股总市值（元）
        "mktcap_float":  [...],   # A股流通市值（元）
        "turnover":      [...],   # 换手率（%，可直接给，也可为空由脚本算）
        "adv":           [...],   # 上涨家数
        "dec":           [...],   # 下跌家数
        "pe":            [...],   # 全A 市盈率 TTM（倍）
        "pb":            [...],   # 全A 市净率（倍）
        "y10":           [...],   # 10 年期国债收益率（%）
        "margin_buy":    [...],   # 融资买入额（元）
        "margin_bal":    [...]    # 融资余额（元）
      }
    }

输出 data/sentiment-data.js:
    window.SENTIMENT_DATA = { meta, dates, series{key: {label,unit,values,pctl,...}}, summary }

分位口径：全历史分位（自数据起点，扩展窗口），0-100。
用法：
    python scripts/build_sentiment.py           # 读真实原料
    python scripts/build_sentiment.py --demo    # 原料缺失时生成占位序列（页面上会标注示例）
"""
import argparse
import bisect
import json
import math
import os
import random
import re
import sys
from datetime import date, datetime, timedelta

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "data", "sentiment-data.js")
SRC = os.path.join(BASE, "data", "source", "sentiment.json")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db

# 指标定义：key, 名称, 单位, 维度, 小数位, 是否反向（分位越高代表情绪越低）
SPECS = [
    ("sent_amt_cap",  "成交额 / 流通市值",     "%",  "量",   2, False),
    ("sent_turnover", "换手率",                "%",  "量",   2, False),
    ("sent_ma60",     "站上60日线占比",        "%",  "价",   1, False),
    ("sent_mbuy",     "融资买入 / 成交额",     "%",  "资金", 2, False),
    ("sent_mbal",     "融资余额 / 流通市值",   "%",  "资金", 2, False),
    ("sent_abuy",     "主动买入 / 成交金额",   "%",  "资金", 2, False),
    ("sent_pe",       "全A 市盈率 TTM",        "倍", "估值", 2, False),
    ("sent_pb",       "全A 市净率",            "倍", "估值", 2, False),
    ("sent_erp",      "EP − 10Y 国债",         "%",  "风险溢价", 2, True),
]


# ------------------------------ 工具 ------------------------------
def pct_series(values):
    """全历史扩展窗口分位：每个点在有史以来的百分位（0-100）"""
    out, book = [], []
    for v in values:
        if v is None or (isinstance(v, float) and math.isnan(v)):
            out.append(None)
            continue
        bisect.insort(book, v)
        pos = bisect.bisect_right(book, v)
        out.append(round(pos / len(book) * 100, 1))
    return out


def div(a, b, scale=1.0, digits=4):
    if a is None or b in (None, 0):
        return None
    try:
        return round(a / b * scale, digits)
    except Exception:
        return None


def safe_get(d, k, n):
    v = d.get(k)
    if not isinstance(v, list):
        return [None] * n
    if len(v) < n:
        return list(v) + [None] * (n - len(v))
    return v[:n]


# ------------------------------ 演示数据 ------------------------------
def demo_source(n_years=21):
    """生成 2005-2026 的占位序列，仅用于页面评审，页面上会明确标注"""
    rnd = random.Random(20261120)
    start = date(2005, 1, 4)
    end = date(2026, 11, 20)
    days, cur = [], start
    while cur <= end:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)
    n = len(days)

    # 用几条慢周期正弦 + 噪声模拟牛熊
    def wave(i, period, amp, base, phase=0.0):
        return base + amp * math.sin(2 * math.pi * i / period + phase)

    amount, cap_t, cap_f, turn, adv, dec, pe, pb, y10, mbuy, mbal = ([] for _ in range(11))
    pe_v, pb_v = 22.0, 2.2
    cap = 3.0e12
    for i in range(n):
        cycle = wave(i, 1450, 0.55, 1.0) + wave(i, 320, 0.12, 0.0, 1.2)
        cycle = max(0.35, cycle + rnd.gauss(0, 0.03))
        cap = cap * (1 + 0.00055 * (cycle - 1) * 6 + rnd.gauss(0, 0.006))
        tr = max(0.7, wave(i, 900, 1.1, 2.1) * (0.6 + 0.7 * cycle) + rnd.gauss(0, 0.22))
        amt = cap * tr / 100 * rnd.uniform(0.92, 1.08)
        pe_v = max(11.0, min(78.0, pe_v * (1 + 0.0009 * (cycle - 1) * 8) + rnd.gauss(0, 0.05)))
        pb_v = max(1.2, min(7.5, pb_v * (1 + 0.0008 * (cycle - 1) * 8) + rnd.gauss(0, 0.008)))
        yld = max(1.6, min(5.2, wave(i, 2100, 1.0, 3.3, 2.0) + rnd.gauss(0, 0.015)))
        pct_up = max(0.03, min(0.97, 0.5 + 0.34 * (cycle - 1) * 1.6 + rnd.gauss(0, 0.09)))
        total = 5200
        up = int(total * pct_up)
        amount.append(amt)
        cap_t.append(cap)
        cap_f.append(cap * 0.78)
        turn.append(amt / (cap * 0.78) * 100)
        adv.append(up)
        dec.append(total - up)
        pe.append(pe_v)
        pb.append(pb_v)
        y10.append(yld)
        mbuy.append(amt * max(0.02, min(0.16, 0.055 + 0.05 * (cycle - 1))) * rnd.uniform(0.9, 1.1))
        mbal.append(cap * max(0.005, min(0.055, 0.016 + 0.014 * (cycle - 1))) * rnd.uniform(0.95, 1.05))

    return {
        "meta": {"source": "占位序列（demo）", "start": days[0], "end": days[-1], "demo": True},
        "dates": days,
        "raw": {
            "amount": amount, "mktcap_total": cap_t, "mktcap_float": cap_f,
            "turnover": turn, "adv": adv, "dec": dec, "pe": pe, "pb": pb,
            "y10": y10, "margin_buy": mbuy, "margin_bal": mbal,
        },
    }


# ------------------------------ 写回数据库 ------------------------------
# 前端 key → DB metric（去掉 sent_ 前缀换成 sent.）
def write_to_db(dates, values, pctl, temp, write_db=True):
    """把 9 个情绪指标的值/分位 + 情绪温度写入 DuckDB series（sent.*）。

    分位是全历史扩展窗口，每次全量覆盖（先删该批指标再写），保证与 JS 一致。
    demo 模式不写库。
    """
    if not write_db:
        print("[db] demo 模式，跳过写库")
        return 0
    con = db.connect()
    records = []
    for key, label, unit, group, digits, invert in SPECS:
        mk = "sent." + key.replace("sent_", "")
        pk = "sent.pctl." + key.replace("sent_", "")
        records += [(mk, d, v) for d, v in zip(dates, values[key])]
        records += [(pk, d, v) for d, v in zip(dates, pctl[key])]
    records += [("sent.temp", d, v) for d, v in zip(dates, temp)]
    # 全量覆盖：先清旧值，避免历史分位重算后残留
    con.execute("DELETE FROM series WHERE metric LIKE 'sent.%'")
    n = db.upsert_many(con, records)
    con.execute("CHECKPOINT")
    con.close()
    print("[db] 写入 sent.* %d 行（9 指标值 + 9 分位 + 情绪温度，%d 点）" % (n, len(dates)))
    return n


def load_from_db():
    """从 DuckDB 读原始序列，组装成 build() 需要的 src 结构（替代 sentiment.json）。"""
    con = db.connect()
    sm = lambda m: dict(db.read_series(con, m))
    amount = sm("wind.amount")
    cap_f, cap_t = sm("wind.mktcap_float"), sm("wind.mktcap_total")
    turn, pe, pb = sm("wind.turnover"), sm("wind.pe"), sm("wind.pb")
    idx, y10 = sm("wind.index_close"), sm("bond.y10")
    mbal, mbuy = sm("margin.rzye"), sm("margin.rzmre")
    abuy, ma60 = sm("active.net_active_buy"), sm("ma60.pct")
    con.close()

    dates = sorted(amount)   # 以 Wind 交易日为主轴
    g = lambda d, m: m.get(d)
    r0 = lambda v: None if v is None else round(v)
    r2 = lambda v: None if v is None else round(v, 2)
    r4 = lambda v: None if v is None else round(v, 4)

    raw = {
        "amount": [r0(g(d, amount)) for d in dates],
        "mktcap_total": [r0(g(d, cap_t)) for d in dates],
        "mktcap_float": [r0(g(d, cap_f)) for d in dates],
        "turnover": [r4(g(d, turn)) for d in dates],
        "ma60_breadth": [r4(g(d, ma60)) for d in dates],
        "pe": [r4(g(d, pe)) for d in dates],
        "pb": [r4(g(d, pb)) for d in dates],
        "index_close": [r2(g(d, idx)) for d in dates],
        "y10": [r4(g(d, y10)) for d in dates],
        "margin_buy": [r0(g(d, mbuy)) for d in dates],
        "margin_bal": [r0(g(d, mbal)) for d in dates],
        "margin_bal_float_ratio": [
            r4(g(d, mbal) / g(d, cap_f) * 100) if g(d, mbal) and g(d, cap_f) else None
            for d in dates
        ],
        "net_active_buy": [g(d, abuy) for d in dates],
    }
    meta_src = ("DuckDB series: wind.* / bond.y10 / margin.rzye / margin.rzmre / "
                "active.net_active_buy / ma60.pct")
    return {"meta": {"source": meta_src}, "dates": dates, "raw": raw}


# ------------------------------ 主流程 ------------------------------
def build(src, demo=False):
    dates = src["dates"]
    n = len(dates)
    raw = src.get("raw") or {}
    g = lambda k: safe_get(raw, k, n)

    amount, cap_t, cap_f = g("amount"), g("mktcap_total"), g("mktcap_float")
    turn_in = g("turnover")
    ma60_breadth = g("ma60_breadth")   # 站上60日线行业占比（%），申万二级行业指数自算
    pe, pb, y10 = g("pe"), g("pb"), g("y10")
    mbuy, mbal = g("margin_buy"), g("margin_bal")
    mbal_r_in = g("margin_bal_float_ratio")
    idx_close = g("index_close")
    abuy = g("net_active_buy")   # 亿元（Wind EDB M0062050）

    # 成交额 / 流通市值（%）：分母用流通市值 cap_f；流通市值缺失时用总市值 cap_t 兜底
    cap_den = cap_f if any(v is not None for v in cap_f) else cap_t

    # 衍生指标
    # 成交额 / 流通市值（%）：amount、cap_den 单位均为元
    amt_cap = [div(amount[i], cap_den[i], 100) for i in range(n)]

    # 换手率：EDB Y0136582 全历史稳定，缺失即留空（卡片取最后有效点），
    # 不再用「成交额/流通市值」兜底——两者口径不同，兜底会造成假值。
    turnover = [None if v is None else round(v, 4) for v in turn_in]

    # 站上60日线行业占比（%）：申万二级行业指数自算，已按日期对齐
    advance = [None if v is None else round(v, 2) for v in ma60_breadth]

    mbuy_r = [div(mbuy[i], amount[i], 100) for i in range(n)]
    mbal_r = []
    for i in range(n):
        if mbal_r_in[i] not in (None, 0):
            mbal_r.append(round(mbal_r_in[i], 4))     # Wind 融资余额÷Wind流通市值，自算占流通市值比
        else:
            mbal_r.append(div(mbal[i], cap_f[i], 100))

    # 主动买入 / 成交金额（%）：净主动买入额(亿元) × 1e8 / 成交额(元) × 100
    abuy_r = [div(abuy[i] * 1e8 if abuy[i] is not None else None, amount[i], 100) for i in range(n)]

    # EP − 10Y：EP = 100 / PE，与国债收益率同为百分数，直接相减
    erp = []
    for i in range(n):
        if pe[i] in (None, 0) or y10[i] is None:
            erp.append(None)
        else:
            erp.append(round(100.0 / pe[i] - y10[i], 3))

    values = {
        "sent_amt_cap": amt_cap, "sent_turnover": turnover, "sent_ma60": advance,
        "sent_mbuy": mbuy_r, "sent_mbal": mbal_r, "sent_abuy": abuy_r,
        "sent_pe": pe, "sent_pb": pb, "sent_erp": erp,
    }

    series = {}
    items = []
    pcts_for_avg = []
    for key, label, unit, group, digits, invert in SPECS:
        vals = values[key]
        vals = [round(v, 4) if isinstance(v, (int, float)) else v for v in vals]
        values[key] = vals
        raw_pctl = pct_series(vals)
        # 反向指标（如 ERP）：分位统一为「分位越高情绪越高」口径，取 100 - 原始分位
        pctl = [None if p is None else (round(100 - p, 1) if invert else p) for p in raw_pctl]
        series[key] = {
            "label": label, "unit": unit, "group": group, "digits": digits,
            "invert": invert, "values": vals, "pctl": pctl,
        }
        # 汇总用最后一个有效点（pctl 已是统一口径分位）
        last_v = last_p = None
        for i in range(n - 1, -1, -1):
            if vals[i] is not None and pctl[i] is not None:
                last_v, last_p = vals[i], pctl[i]
                break
        items.append({"key": key, "label": label, "unit": unit, "group": group,
                      "digits": digits, "value": last_v, "pctl": last_p})
        if last_p is not None:
            pcts_for_avg.append(last_p)

    # 情绪温度日度序列：每个交易日取各指标「统一口径分位」的算术平均（缺失指标跳过）
    temp = []
    for i in range(n):
        row = [series[k]["pctl"][i] for k, *_ in SPECS if series[k]["pctl"][i] is not None]
        temp.append(round(sum(row) / len(row), 1) if row else None)

    avg = round(sum(pcts_for_avg) / len(pcts_for_avg), 1) if pcts_for_avg else None

    # 写回数据库：9 指标值 + 9 分位 + 情绪温度（demo 模式跳过）
    pctl_map = {k: series[k]["pctl"] for k, *_ in SPECS}
    write_to_db(dates, values, pctl_map, temp, write_db=not demo)

    payload = {
        "meta": {
            "generatedAt": date.today().isoformat(),
            "demo": bool(src.get("meta", {}).get("demo")),
            "source": src.get("meta", {}).get("source", ""),
            "start": dates[0] if n else "",
            "end": dates[-1] if n else "",
            "count": n,
            "windowNote": "分位为全历史分位（自数据起点，扩展窗口）",
        },
        "dates": dates,
        "series": series,
        "index": {"label": "万得全A", "unit": "点",
                  "values": [round(v, 2) if isinstance(v, (int, float)) else v for v in idx_close]},
        "summary": {"avg": avg, "items": items, "temp": temp},
    }

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("window.SENTIMENT_DATA = ")
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    print(f"[out] {OUT}  {os.path.getsize(OUT)/1024:.1f} KB  {n} 点 {dates[0]} → {dates[-1]}")
    print(f"[summary] 情绪温度（分位均值）= {avg}")
    for it in items:
        v = "-" if it["value"] is None else it["value"]
        print(f"  {it['label']:16s} {str(v):>10} {it['unit']:<2s} 分位 {it['pctl']}")
    bump_cache()


def bump_cache():
    idx = os.path.join(BASE, "index.html")
    if not os.path.exists(idx):
        return
    html = open(idx, encoding="utf-8").read()
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    new, n = re.subn(r"(data/sentiment-data\.js\?v=)[\w\.\-]+", r"\g<1>" + stamp, html)
    if n == 0:
        new, n = re.subn(r'(src="data/sentiment-data\.js)"', r'\g<1>?v=' + stamp + '"', html)
    if n:
        open(idx, "w", encoding="utf-8").write(new)
        print(f"[cache] index.html 情绪数据版本号 -> {stamp}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="A股情绪：从 DuckDB 读原始 → 算指标/分位 → 写回 DB → 生成前端 JS")
    ap.add_argument("--demo", action="store_true", help="用占位序列（不写库，仅页面评审）")
    ap.add_argument("--json", action="store_true", help="兼容旧链路：从 data/source/sentiment.json 读（仍写库）")
    a = ap.parse_args()

    if a.demo:
        print("[demo] 使用占位序列，不写数据库")
        build(demo_source(), demo=True)
    elif a.json:
        if not os.path.exists(SRC):
            raise SystemExit("缺少 %s" % SRC)
        print("[source] 从 sentiment.json 读取（兼容模式）")
        build(json.load(open(SRC, encoding="utf-8")))
    else:
        print("[source] 从 DuckDB 读取原始序列")
        build(load_from_db())
