#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""取 Wind EDB M0062050（A股资金净主动买入额，亿元），写入 data/source/active_buy.json。

口径：净主动买入额 = 主动买入 − 主动卖出（Wind 市场情绪日频序列）。
"""
import sys, json, os
from datetime import date

sys.path.insert(0, r'D:\Wind\Wind.NET.Client\WindNET\x64')
from WindPy import w

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, 'data', 'source', 'active_buy.json')

r = w.start()
print('start ->', getattr(r, 'ErrorCode', r), '| isconnected:', w.isconnected())
if getattr(r, 'ErrorCode', r) != 0:
    sys.exit('WindPy 未连接')

rr = w.edb('M0062050', '2010-01-01', date.today().isoformat())
if rr.ErrorCode != 0:
    sys.exit('M0062050 取数失败 ErrorCode=%s' % rr.ErrorCode)

rows = []
for i, t in enumerate(rr.Times):
    v = rr.Data[0][i]
    if v is None:
        continue
    rows.append({"date": t.strftime('%Y-%m-%d'), "net_active_buy": round(v, 4)})

payload = {
    "meta": {"source": "Wind EDB M0062050（A股资金净主动买入额）", "unit": "亿元",
             "start": rows[0]["date"], "end": rows[-1]["date"], "count": len(rows)},
    "rows": rows,
}
os.makedirs(os.path.dirname(OUT), exist_ok=True)
json.dump(payload, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False)
print('已写入 %s  %d 点  %s → %s' % (OUT, len(rows), rows[0]['date'], rows[-1]['date']))
