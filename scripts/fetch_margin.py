# -*- coding: utf-8 -*-
"""【DEPRECATED 2026-11-27】取数已统一到 scripts/etl.py（元数据驱动，支持全量/增量/指定指标）。本脚本仅作历史参考，勿用于日常更新。
用 WindPy 取中国两融历史（融资余额、融资买入额），写入 data/source/margin.json。

Wind EDB 代码（用户提供，日频，单位亿元）：
  M0075990  中国:融资余额
  M0075987  中国:融资买入额

输出结构与旧东财版一致，便于下游 build_sentiment_source.py 直接读取：
  {"meta":{...}, "rows":[{"date","rzye","rzmre"}, ...]}
  其中 rzye/rzmre 已从亿元换算为元，与东财版单位一致。

注：融资余额占流通市值比（rzyezb）与流通市值（ltsz）不再由本脚本提供，
    改由下游用 Wind 融资余额 ÷ Wind 万得全A 流通市值(mkt_cap_ashare) 自算，
    实现图7/图8 全 Wind 口径。

用法：
  python scripts/fetch_margin.py          # 全量重拉覆盖（与 update_daily 其它步骤一致）
"""
import json
import os
import sys
from datetime import date

sys.path.insert(0, r'D:\Wind\Wind.NET.Client\WindNET\x64')
from WindPy import w

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "data", "source", "margin.json")
START = "2010-01-01"
END = date.today().isoformat()
YI_TO_YUAN = 1e8

# (Wind EDB 代码, 输出 key)
CODES = [("M0075990", "rzye"), ("M0075987", "rzmre")]


def main():
    r = w.start()
    if getattr(r, "ErrorCode", -1) != 0:
        sys.exit("WindPy 启动失败，请确认 Wind 终端已打开")
    print("start -> ok | connected:", w.isconnected())

    series = {}
    for code, key in CODES:
        rr = w.edb(code, START, END)
        if rr.ErrorCode != 0:
            sys.exit("%s (%s) 取数失败 ErrorCode=%s" % (key, code, rr.ErrorCode))
        vals = {}
        for t, v in zip(rr.Times, rr.Data[0]):
            if v is None:
                continue
            vals[t.strftime("%Y-%m-%d")] = round(float(v) * YI_TO_YUAN)
        series[key] = vals
        ds = sorted(vals)
        print("  %-8s %s  %4d 点  %s → %s  末值=%.2f亿元" %
              (key, code, len(ds), ds[0], ds[-1], vals[ds[-1]] / YI_TO_YUAN))

    dates = sorted(series["rzye"])
    rows = [{"date": d,
             "rzye": series["rzye"].get(d),
             "rzmre": series["rzmre"].get(d)} for d in dates]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"meta": {
        "source": "Wind EDB（M0075990 融资余额、M0075987 融资买入额，亿元→元）",
        "start": dates[0] if dates else "", "end": dates[-1] if dates else "",
        "count": len(rows)},
        "rows": rows}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
    print("已写出 %s  共 %d 条  %s → %s" %
          (OUT, len(rows), dates[0] if dates else "-", dates[-1] if dates else "-"))


if __name__ == "__main__":
    main()
