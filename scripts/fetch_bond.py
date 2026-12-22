#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""用 WindPy 取中债收益率曲线，写入 bond.json。

字段口径（与 Excel WSD 历史导出一致）：
  S0059744 = 中债国债 1Y   → y1
  S0059749 = 中债国债 10Y  → y10
  S0059724 = 中票 AA+ 3Y   → aa3

结束日期自动取今天，Wind 会自动截到最近交易日（全量重拉覆盖写回）。
"""
import sys
import json
import os
from datetime import date

sys.path.insert(0, r'D:\Wind\Wind.NET.Client\WindNET\x64')
from WindPy import w

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOND = os.path.join(HERE, 'data', 'source', 'bond.json')

START = '2005-01-04'
END = date.today().isoformat()

CODES = [
    ('S0059744', 'y1'),
    ('S0059749', 'y10'),
    ('S0059724', 'aa3'),
]


def main():
    r = w.start()
    print('start ->', getattr(r, 'ErrorCode', r), '| connected:', w.isconnected())
    if getattr(r, 'ErrorCode', r) != 0:
        sys.exit('WindPy 未连接')

    d = json.load(open(BOND, encoding='utf-8'))
    series = d.setdefault('series', {})
    for code, key in CODES:
        rr = w.wsd(code, 'close', START, END, '')
        if rr.ErrorCode != 0:
            print('  [跳过] %-6s (%s) ErrorCode=%s' % (key, code, rr.ErrorCode))
            continue
        data = [[rr.Times[i].strftime('%Y-%m-%d'), v]
                for i, v in enumerate(rr.Data[0]) if v is not None]
        series[key] = data
        print('  %-6s %-10s 点=%d  %s → %s' %
              (key, code, len(data), data[0][0], data[-1][0]))

    d.setdefault('meta', {})['fetchedAt'] = date.today().isoformat()
    d['meta']['channel'] = 'WindPy w.wsd'
    json.dump(d, open(BOND, 'w', encoding='utf-8'), ensure_ascii=False)
    print('已写入 bond.json，series keys:', list(series.keys()))


if __name__ == '__main__':
    main()
