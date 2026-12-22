# -*- coding: utf-8 -*-
"""从《出口-国家产品交叉数据库（2611）》提取原始基础数据到 JSON。

只取用户指定的列范围（原始金额，不含同比/拉动/占比等运算结果）：
- A 总出口-各类产品 L:AY（40 产品列，日期在 K 列）
- B 总出口-各国     L:AX（38 指标列，日期在 L 列）
- C 17 个国家 sheet  GJ:HV（38 产品列，日期在 GJ 列）

结构探查由表格子代理完成，本脚本按其结论落盘，供 import_export.py 入库。
"""
import json
import datetime
import os
from openpyxl import load_workbook

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(BASE, "【独家】出口-国家产品交叉数据库（2611-宏观刘姜枫）.xlsx")
DST = os.path.join(BASE, "data", "source", "export_raw_basic.json")
NOW = datetime.datetime.now().astimezone().isoformat(timespec="seconds")

wb = load_workbook(SRC, data_only=True)  # 普通模式：整表载入内存，批量读取快


def serial_to_ym(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        try:
            return (datetime.datetime(1899, 12, 30) +
                    datetime.timedelta(days=float(v))).strftime("%Y-%m")
        except Exception:
            return None
    return None


def clean(v):
    if v is None:
        return None
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, str):
        s = v.strip()
        return None if (s == "" or s.startswith("#")) else s
    return v


def label(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f"{v} ({serial_to_ym(v)})"
    return clean(v)


def block(ws, r1, r2, c1, c2):
    """一次 iter_rows 读出 [r1..r2] × [c1..c2]，返回 (rows, first_col_values)。"""
    rows = []
    for r in range(r1, r2 + 1):
        vals = [clean(c.value) for c in ws.iter_rows(min_row=r, max_row=r,
                                                     min_col=c1, max_col=c2).__next__()]
        rows.append(vals)
    return rows


# A: 总出口-各类产品, L:AY(12-51), 表头第2行, 数据3-133, 日期列K(11)
wsA = wb["总出口-各类产品"]
hdrA = [c.value for c in wsA[2]]            # 第2行整行
colA = [clean(hdrA[c - 1]) for c in range(12, 52)]
rowsA_raw = block(wsA, 3, 133, 11, 51)      # 含 K(日期) + L:AY(40产品)
A = {
    "sheet": "总出口-各类产品", "range": "L:AY",
    "colHeaders": colA,
    "rowLabels": [label(r[0]) for r in rowsA_raw],
    "data": [r[1:] for r in rowsA_raw],      # 严格只取 L:AY 40 列
}

# B: 总出口-各国, L:AX(12-50), 标签行2-7, 指标名第3行, 数据8-150, 日期列L(12)
wsB = wb["总出口-各国"]
hdrB = [c.value for c in wsB[3]]
unitB = [c.value for c in wsB[5]]
rowsB = block(wsB, 8, 150, 12, 50)
B = {
    "sheet": "总出口-各国", "range": "L:AX",
    "colHeaders": [clean(hdrB[c - 1]) for c in range(12, 51)],
    "unitsByCol": [clean(unitB[c - 1]) for c in range(12, 51)],
    "regionRow2": [clean(wsB.cell(row=2, column=c).value) for c in range(12, 51)],
    "rowLabels": [label(r[0]) for r in rowsB],
    "data": rowsB,                           # 第1列即日期序列号
}

# C: 17 国家/地区 sheet, GJ:HV(192-230), 表头第2行, 数据3-146, 日期列GJ(192)
COUNTRIES = ["东盟", "欧盟", "美国", "中国香港", "中东17国", "日本", "韩国", "印度", "俄罗斯",
             "澳新", "墨西哥", "英国", "中国台湾", "中亚5国", "加拿大", "拉美6国", "非洲8国"]
ws0 = wb[COUNTRIES[0]]
hdrC = [c.value for c in ws0[2]]
prodC = [clean(hdrC[c - 1]) for c in range(193, 231)]  # GK:HV 38产品
C = {}
for name in COUNTRIES:
    ws = wb[name]
    rows = block(ws, 3, 146, 192, 230)
    C[name] = {
        "sheet": name, "range": "GJ:HV",
        "colHeaders": ["日期序列号(Excel)"] + prodC,
        "rowLabels": [label(r[0]) for r in rows],
        "data": rows,                        # 第1列即日期序列号
    }

result = {
    "meta": {
        "workbook": os.path.basename(SRC),
        "extracted_at": NOW,
        "row_orientation": "行为月份, 列为产品/国家指标; 日期为月末Excel序列号",
        "unit_note": "A/C=万美元; B: M/AF(总出口)=亿美元, N-AE/AG-AX(各国)=万美元",
        "missing_rule": "空单元格与#DIV/0!等错误 -> null; 数值保留Excel原值与小数位",
        "counts": {"A": [1, 131, 40], "B": [1, 143, 39], "C": [17, 144, 39]},
    },
    "A": A, "B": B, "C": C,
}

os.makedirs(os.path.dirname(DST), exist_ok=True)
with open(DST, "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
print("written:", DST, "bytes:", os.path.getsize(DST))
