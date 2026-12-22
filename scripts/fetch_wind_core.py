#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""用 WindPy 取万得全A(881001.WI) 全量核心序列，写入 wind_core.json。

字段口径（与 Excel WSD 历史导出一致）：
  amt            = 成交额（元）  WSD                  → amount
  turnover       = 换手率（%）   EDB Y0136582         → turnover
  pe_ttm         = 市盈率 TTM（倍）  WSD              → pe
  pb_lf          = 市净率（最新报告期，倍）  WSD      → pb
  mkt_cap_ard    = 总市值（含 B/H 股，元）  WSD       → mktcap_total
  mkt_cap_ashare = 流通市值（A股，不含限售股，元） WSD → mktcap_float
  close          = 收盘点位  WSD                      → index_close

换手率为何用 EDB：WSD 的 turn 字段当天常滞后一日（返回 nan），
EDB Y0136582「万得全A指数:换手率」同步更快；两者历史值逐点完全一致
（5315 点最大绝对差 0.0），仅 EDB 多最新交易日。

结束日期自动取今天，Wind 会自动截到最近交易日（全量重拉覆盖写回）。
"""
import sys
import json
import os
from datetime import date

sys.path.insert(0, r'D:\Wind\Wind.NET.Client\WindNET\x64')
from WindPy import w

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIND_CORE = os.path.join(HERE, 'data', 'source', 'wind_core.json')

CODE = '881001.WI'
START = '2005-01-04'
END = date.today().isoformat()

# (WindPy 字段, 写入 series 的 key)
FIELDS = [
    ('amt',            'amount'),
    ('pe_ttm',         'pe'),
    ('pb_lf',          'pb'),
    ('mkt_cap_ard',    'mktcap_total'),
    ('mkt_cap_ashare', 'mktcap_float'),
    ('close',          'index_close'),
]


def main():
    r = w.start()
    print('start ->', getattr(r, 'ErrorCode', r), '| connected:', w.isconnected())
    if getattr(r, 'ErrorCode', r) != 0:
        sys.exit('WindPy 未连接')

    d = json.load(open(WIND_CORE, encoding='utf-8'))
    series = d.setdefault('series', {})
    for field, key in FIELDS:
        rr = w.wsd(CODE, field, START, END, '')
        if rr.ErrorCode != 0:
            print('  [跳过] %-14s (%s) ErrorCode=%s' % (key, field, rr.ErrorCode))
            continue
        data = [[rr.Times[i].strftime('%Y-%m-%d'), v]
                for i, v in enumerate(rr.Data[0]) if v is not None]
        series[key] = data
        print('  %-14s %-14s 点=%d  %s → %s' %
              (key, field, len(data), data[0][0], data[-1][0]))

    # 换手率：EDB Y0136582（WSD turn 当天滞后一日）
    rr = w.edb('Y0136582', START, END)
    if rr.ErrorCode != 0:
        print('  [跳过] turnover (EDB Y0136582) ErrorCode=%s' % rr.ErrorCode)
    else:
        data = [[rr.Times[i].strftime('%Y-%m-%d'), v]
                for i, v in enumerate(rr.Data[0]) if v is not None]
        series['turnover'] = data
        print('  %-14s %-14s 点=%d  %s → %s' %
              ('turnover', 'EDB:Y0136582', len(data), data[0][0], data[-1][0]))

    d.setdefault('meta', {})['fetchedAt'] = date.today().isoformat()
    d['meta']['channel'] = 'WindPy w.wsd'
    json.dump(d, open(WIND_CORE, 'w', encoding='utf-8'), ensure_ascii=False)
    print('已写入 wind_core.json，series keys:', list(series.keys()))


if __name__ == '__main__':
    main()
