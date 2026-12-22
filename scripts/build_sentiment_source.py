# -*- coding: utf-8 -*-
"""【DEPRECATED 2026-11-27】A股情绪已迁入 DuckDB：原始序列由 etl.py 维护，派生的 sent.* 由 build_sentiment.py 从 DB 读原始→算→写回。本脚本仅历史参考，勿用于日常更新。 组装 data/source/sentiment.json（A股情绪原料）

输入：
    data/source/wind_core.json      Wind 881001.WI 序列
    data/source/margin.json         Wind EDB 两融历史（M0075990 融资余额 / M0075987 融资买入额）
    data/source/active_buy.json     Wind EDB 资金净主动买入额
    data/source/ma60_breadth.json   申万二级行业指数自算「站上60日线行业占比」
输出：
    data/source/sentiment.json      供 build_sentiment.py 使用
"""
import json
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(BASE, "data", "source")
OUT = os.path.join(SRC_DIR, "sentiment.json")


def load(name):
    p = os.path.join(SRC_DIR, name)
    if not os.path.exists(p):
        raise SystemExit("缺少 %s" % p)
    return json.load(open(p, encoding="utf-8"))


def load_opt(name):
    """可选数据源：文件缺失时返回空 rows，不中断组装。"""
    p = os.path.join(SRC_DIR, name)
    if not os.path.exists(p):
        return {"rows": []}
    return json.load(open(p, encoding="utf-8"))


def main():
    wind = load("wind_core.json")["series"]
    bond = load("bond.json")["series"]
    margin = load("margin.json")
    active = load_opt("active_buy.json")
    ma60 = load_opt("ma60_breadth.json")

    # 以 Wind 交易日为主轴
    dates = [d for d, _ in wind["amount"]]
    n = len(dates)

    def pick(key):
        """按日期对齐取值：各字段长度可能因更新时点不同而差一天，不能用位置对齐。"""
        m = {d: v for d, v in wind[key]} if key in wind else {}
        return [m.get(d) for d in dates]

    mg = {r["date"]: r for r in margin["rows"]}
    ab = {row["date"]: row["net_active_buy"] for row in active.get("rows", [])}
    bd = {d: v for d, v in bond["y10"]} if "y10" in bond else {}
    # Wind 万得全A 流通市值（元），用于自算融资余额占流通市值比（全 Wind 口径）
    cap_f_map = {d: v for d, v in wind.get("mktcap_float", [])}
    # 申万二级行业「站上60日均线占比」（%）：按日期对齐到 Wind 交易日
    ma60_map = {d: v for d, v in zip(ma60.get("dates", []), ma60.get("values", []))}

    def r(v, nd=2):
        return None if v is None else round(v, nd)

    def r0(v):
        return None if v is None else round(v)

    raw = {
        "amount": [r0(v) for v in pick("amount")],                 # 元
        "mktcap_total": [r0(v) for v in pick("mktcap_total")],     # 元（mkt_cap_ard = 万得全A总市值）
        "mktcap_float": [r0(v) for v in pick("mktcap_float")],     # 元（mkt_cap_ashare = 流通市值，不含限售股）
        "turnover": [r(v, 4) for v in pick("turnover")],           # %
        "adv": [None] * n,                                         # 保留字段（上涨家数，暂无源）
        "dec": [None] * n,                                         # 保留字段（下跌家数，暂无源）
        "ma60_breadth": [r(ma60_map.get(d), 2) for d in dates],   # 站上60日均线占比（%）
        "pe": [r(v, 4) for v in pick("pe")],
        "pb": [r(v, 4) for v in pick("pb")],
        "index_close": [r(v, 2) for v in pick("index_close")],   # 万得全A 收盘点位（情绪温度图叠加用）
        "y10": [r(bd.get(d), 4) for d in dates],                   # 10Y 国债收益率（%）
        "margin_buy": [r0(mg[d]["rzmre"]) if d in mg else None for d in dates],
        "margin_bal": [r0(mg[d]["rzye"]) if d in mg else None for d in dates],
        # 全 Wind 口径：Wind 融资余额 ÷ Wind 万得全A 流通市值（两者单位均为元）
        "margin_bal_float_ratio": [
            r(mg[d]["rzye"] / cap_f_map[d] * 100, 4)
            if d in mg and mg[d].get("rzye") and cap_f_map.get(d) else None
            for d in dates
        ],
        "net_active_buy": [ab.get(d) if d in ab else None for d in dates],   # 亿元（Wind EDB M0062050）
    }

    payload = {
        "meta": {
            "source": "Wind 881001.WI + Wind EDB（M0062050 主动买入 / M0075990、M0075987 两融）+ Wind 申万二级行业指数",
            "start": dates[0], "end": dates[-1], "count": n,
            "missing": ["adv", "dec"],
        },
        "dates": dates,
        "raw": raw,
    }
    json.dump(payload, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
    print("已写出 %s  %d 点  %s → %s" % (OUT, n, dates[0], dates[-1]))
    filled = [(k, sum(1 for v in vs if v is not None)) for k, vs in raw.items()]
    for k, c in filled:
        print("  %-22s 有效 %d" % (k, c))


if __name__ == "__main__":
    main()
