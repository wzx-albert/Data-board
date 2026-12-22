# -*- coding: utf-8 -*-
"""统一 ETL 引擎：元数据驱动的全量/增量取数（2026-11-27）

取代 db_update.py / fetch_*.py 的分散逻辑。所有「取什么、怎么取」都从
metrics 表的取数规格字段读（由 etl_spec.py 回填），本脚本只负责调度。

用法
----
  python scripts/etl.py                          # 增量更新全部（日常）
  python scripts/etl.py --full                   # 全量校准全部（季度）
  python scripts/etl.py --metric bond.y10        # 指定单个指标
  python scripts/etl.py --metric wind.*,bond.*   # 前缀通配（逗号分隔）
  python scripts/etl.py --channel w.edb          # 只跑某个通道
  python scripts/etl.py --dry-run                # 只打印取数计划，不连 Wind、不写库
  python scripts/etl.py --no-derive              # 跳过衍生指标重算
  python scripts/etl.py --end 2026-11-25         # 指定截止日（补历史用）

批量策略（2026-11-27 WindPy 实测）
---------------------------------
- w.edb 多代码逗号分隔 ✅：一次返回 Codes × Times；混频时短序列填 nan（跳过即可）。
- w.wsd 单代码多字段 ✅：一次返回 Fields × Times。
- w.wsd 多代码多字段 ❌（ErrorCode -40522018）：必须按字段分组做多代码单字段。
  因此 wsd 分两组：同一 code 多字段（wind 881001.WI）走单代码多字段；
  同一 field 多代码（bond/sw2 都是 close）走多代码单字段，每批 60 个。

增量原理
--------
每个指标独立从 DB 读自己的最后日期，按 overlap（1d/1m/1q）往回退作为起点，
拉到今天。每天跑只重拉 1 天；多天没开自动补齐缺口。upsert 同日覆盖幂等。
"""
import argparse
import fnmatch
import math
import os
import sys
import time
from datetime import date, datetime, timedelta

import db

WIND_PATH = r"D:\Wind\Wind.NET.Client\WindNET\x64"
WSD_BATCH = 60       # wsd 多代码单字段每批
EDB_BATCH = 60       # edb 多代码每批
OVERLAP = {"1d": 1, "1m": 1, "1q": 3}


def connect_wind():
    if WIND_PATH not in sys.path:
        sys.path.insert(0, WIND_PATH)
    from WindPy import w
    r = w.start()
    if getattr(r, "ErrorCode", -1) != 0:
        raise SystemExit("WindPy 启动失败，请确认 Wind 终端已打开")
    return w


def valid(v):
    return v is not None and not (isinstance(v, float) and (math.isnan(v) or math.isinf(v)))


def dstr(t):
    return t.strftime("%Y-%m-%d") if hasattr(t, "strftime") else str(t)[:10]


def shift_back(s, overlap):
    """从 YYYY-MM-DD 按 overlap 往回退：1d=1天 / 1m=1月 / 1q=3月。"""
    dt = datetime.strptime(s, "%Y-%m-%d").date()
    n = OVERLAP.get(overlap, 1)
    if overlap == "1d":
        return (dt - timedelta(days=n)).isoformat()
    # 月/季：按月份减，日取 1 号（月度序列起点本就是月初）
    m = dt.month - n
    y = dt.year
    while m <= 0:
        m += 12
        y -= 1
    return "%04d-%02d-01" % (y, m)


# ----------------------------- 规格读取与筛选 -----------------------------

def load_specs(con, metric_filter=None, channel_filter=None):
    sql = """
        SELECT metric, fetch_channel, source_code, source_field, wind_options,
               scale, val_offset, full_start, overlap
        FROM metrics ORDER BY metric
    """
    rows = con.execute(sql).fetchall()
    keys = ["metric", "fetch_channel", "source_code", "source_field",
            "wind_options", "scale", "offset", "full_start", "overlap"]  # val_offset → 键 offset
    specs = [dict(zip(keys, r)) for r in rows]
    if metric_filter:
        pats = [p.strip() for p in metric_filter.split(",") if p.strip()]
        specs = [s for s in specs if any(fnmatch.fnmatch(s["metric"], p) for p in pats)]
    if channel_filter:
        specs = [s for s in specs if s["fetch_channel"] == channel_filter]
    return specs


def start_for(con, spec, full):
    if full:
        return spec["full_start"] or "2005-01-01"
    last = db.last_date(con, spec["metric"])
    if not last:
        return spec["full_start"] or "2005-01-01"
    return shift_back(last, spec["overlap"])


def batch_start(con, specs, full):
    """一批共用一个起点：取组内最早的（多拉一点没关系，upsert 幂等）。"""
    starts = [start_for(con, s, full) for s in specs]
    return min(starts)


def split_by_start(con, specs, full):
    """按起点分桶：避免个别滞后指标（如停更的 oil_proc）拖累整批回溯。

    同桶内起点相同的指标一起批量取；起点明显偏早的（早于桶内最早起点 90 天
    以上）单独成组，用它们自己的起点。这样日常增量只拉最近几天，不会为了
    一个 2025 年停更的序列把所有指标都从 2025 年重拉。
    """
    if full:
        return [(spec["full_start"] or "2005-01-01", [spec]) for spec in specs]
    starts = {s["metric"]: start_for(con, s, full) for s in specs}
    # 按起点字符串分组（日期格式统一，字典序即时间序）
    buckets = {}
    for s in specs:
        buckets.setdefault(starts[s["metric"]], []).append(s)
    if len(buckets) <= 1:
        return list(buckets.items())
    # 主流起点 = 指标数最多的桶；偏离 > 90 天的单独保留自己的起点
    main_start = max(buckets, key=lambda k: len(buckets[k]))
    mdt = datetime.strptime(main_start, "%Y-%m-%d").date()
    merged = {}
    for start, group in buckets.items():
        dt = datetime.strptime(start, "%Y-%m-%d").date()
        if (mdt - dt).days > 90:      # 明显偏早的滞后指标，单独成组
            key = "late:" + start
            merged[key] = group
        else:
            key = "main:" + main_start
            merged.setdefault(key, []).extend(group)
    out = []
    for key, group in merged.items():
        start = key.split(":", 1)[1]
        out.append((start, group))
    return out


# ----------------------------- 取数执行 -----------------------------

def do_edb(w, con, specs, start, end):
    """w.edb 多代码批量。返回写入行数。"""
    by_code = {}
    for s in specs:
        by_code.setdefault(s["source_code"], []).append(s)
    codes = list(by_code)
    recs = []
    for k in range(0, len(codes), EDB_BATCH):
        chunk = codes[k:k + EDB_BATCH]
        rr = w.edb(",".join(chunk), start, end)
        if getattr(rr, "ErrorCode", -1) != 0:
            print("    [失败] edb 批次 %d ErrorCode=%s，逐个重试" %
                  (k // EDB_BATCH + 1, rr.ErrorCode), flush=True)
            for code in chunk:  # 降级逐个取
                r2 = w.edb(code, start, end)
                if getattr(r2, "ErrorCode", -1) == 0:
                    recs += _edb_rows({code: by_code[code]}, r2)
            continue
        recs += _edb_rows({c: by_code[c] for c in chunk}, rr)
    return db.upsert_many(con, recs), len(recs)


def apply_spec(v, spec):
    """按取数规格换算：value = 原始值 × scale + offset。

    offset 用于量纲平移（如 PPI 环比「上月=100」指数 → 百分比变化 = 指数 - 100）；
    offset 非零时按原始精度（1 位小数）保留 4 位，避免 99.6-100 的浮点尾数。
    """
    scale = spec["scale"] or 1.0
    offset = spec.get("offset") or 0.0
    out = float(v) * scale + offset
    return round(out, 4) if offset else out


def _edb_rows(by_code, rr):
    recs = []
    for i, code in enumerate(getattr(rr, "Codes", []) or []):
        specs = by_code.get(code)
        if not specs or i >= len(rr.Data):
            continue
        spec = specs[0]
        for t, v in zip(rr.Times or [], rr.Data[i]):
            if valid(v):
                recs.append((spec["metric"], dstr(t), apply_spec(v, spec)))
    return recs


def do_wsd(w, con, specs, start, end):
    """w.wsd 分组：同 code 多字段 + 同 field 多代码（实测不能同时多代码多字段）。"""
    recs = []

    # 组 A：同一 source_code 有多个 field → 单代码多字段（wind 881001.WI 六字段）
    by_code = {}
    for s in specs:
        by_code.setdefault(s["source_code"], []).append(s)
    multi_field = {c: ss for c, ss in by_code.items() if len(ss) > 1}
    used = set()
    for code, ss in multi_field.items():
        fields = [s["source_field"] for s in ss]
        rr = w.wsd(code, ",".join(fields), start, end, "")
        if getattr(rr, "ErrorCode", -1) != 0:
            print("    [失败] wsd %s ErrorCode=%s，逐个重试" % (code, rr.ErrorCode), flush=True)
            for s in ss:
                r2 = w.wsd(code, s["source_field"], start, end, "")
                if getattr(r2, "ErrorCode", -1) == 0:
                    recs += _wsd_rows({s["source_field"].upper(): s}, r2)
            continue
        # Fields 返回大写，Data[i] 与 Fields[i] 对应
        fmap = {f.upper(): s for s in ss for f in [s["source_field"]]}
        recs += _wsd_rows(fmap, rr)
        used.update(s["metric"] for s in ss)

    # 组 B：剩余按 source_field 分组 → 多代码单字段（bond/sw2 都是 close）
    by_field = {}
    for s in specs:
        if s["metric"] in used:
            continue
        by_field.setdefault(s["source_field"], []).append(s)
    for field, ss in by_field.items():
        codes = list(dict.fromkeys(s["source_code"] for s in ss))
        for k in range(0, len(codes), WSD_BATCH):
            chunk = codes[k:k + WSD_BATCH]
            rr = w.wsd(",".join(chunk), field, start, end, "")
            if getattr(rr, "ErrorCode", -1) != 0:
                print("    [失败] wsd %s 批次 %d ErrorCode=%s" %
                      (field, k // WSD_BATCH + 1, rr.ErrorCode), flush=True)
                continue
            cmap = {}
            for s in ss:
                if s["source_code"] in chunk:
                    cmap[s["source_code"]] = s
            recs += _wsd_rows_by_code(cmap, rr)
    return db.upsert_many(con, recs), len(recs)


def _wsd_rows(fmap, rr):
    """单代码多字段：Fields[i] ↔ Data[i]。"""
    recs = []
    for i, f in enumerate(getattr(rr, "Fields", []) or []):
        spec = fmap.get(str(f).upper())
        if not spec or i >= len(rr.Data):
            continue
        for t, v in zip(rr.Times or [], rr.Data[i]):
            if valid(v):
                recs.append((spec["metric"], dstr(t), apply_spec(v, spec)))
    return recs


def _wsd_rows_by_code(cmap, rr):
    """多代码单字段：Codes[i] ↔ Data[i]。"""
    recs = []
    for i, code in enumerate(getattr(rr, "Codes", []) or []):
        spec = cmap.get(code)
        if not spec or i >= len(rr.Data):
            continue
        for t, v in zip(rr.Times or [], rr.Data[i]):
            if valid(v):
                recs.append((spec["metric"], dstr(t), apply_spec(v, spec)))
    return recs


# ----------------------------- 衍生指标 -----------------------------

def derive_ma60(con):
    """由 124 个申万二级行业指数收盘价重算 ma60.pct/above/total（本地计算）。

    护栏：必须先确认 sw2 全量齐备再重算。若只更新了个别行业（如调试时指定
    --metric sw2.801012.SI），最新日期只有 1 个行业有值，重算会把 124 个行业的
    ma60 全变成 0/1，破坏数据。此时拒绝重算并提示。
    """
    codes = [r[0] for r in con.execute(
        "SELECT metric FROM metrics WHERE fetch_channel='w.wsd' "
        "AND source_field='close' AND metric LIKE 'sw2.%'").fetchall()]
    if not codes:
        print("  [ma60] 无 sw2 规格，跳过", flush=True)
        return
    # 最新交易日必须有足够多的行业同时有值，否则说明 sw2 只更新了一部分
    latest = con.execute("SELECT max(date) FROM series WHERE metric LIKE 'sw2.%'").fetchone()[0]
    if latest:
        n_latest = con.execute(
            "SELECT count(DISTINCT metric) FROM series "
            "WHERE metric LIKE 'sw2.%' AND date = ?", [latest]).fetchone()[0]
        if n_latest < len(codes) * 0.8:
            print("  [ma60] 跳过：最新日 %s 只有 %d/%d 个行业有值（sw2 未全量更新），"
                  "避免误算。请先跑 `python scripts/etl.py --metric 'sw2.*'`" %
                  (latest.strftime("%Y-%m-%d"), n_latest, len(codes)), flush=True)
            return
    by_date = {}
    for c in codes:
        for d, v in db.read_series(con, c):
            if v is not None:
                by_date.setdefault(d, {})[c] = v
    dates = sorted(by_date)
    window, above, total = {}, {}, {}
    for d in dates:
        day = by_date[d]
        for c, v in day.items():
            w = window.setdefault(c, [])
            w.append(v)
            if len(w) > 60:
                w.pop(0)
        valid_codes = [c for c in day
                       if len(window[c]) >= 60 and len(set(window[c])) > 1]
        if not valid_codes:
            continue
        n_above = sum(1 for c in valid_codes if day[c] > sum(window[c]) / 60)
        total[d], above[d] = len(valid_codes), n_above
    if not total:
        print("  [ma60] 无可计算日期", flush=True)
        return
    recs = []
    for d in sorted(total):
        recs.append(("ma60.pct", d, round(above[d] / total[d] * 100, 2)))
        recs.append(("ma60.above", d, above[d]))
        recs.append(("ma60.total", d, total[d]))
    con.execute("DELETE FROM series WHERE metric LIKE 'ma60.%'")
    db.upsert_many(con, recs)
    last = sorted(total)[-1]
    print("  [ma60] %d 日，最新 %s/%s=%.2f%%" %
          (len(total), above[last], total[last], above[last] / total[last] * 100), flush=True)


# ----------------------------- 主流程 -----------------------------

def plan_lines(specs, con, full, end):
    """dry-run 计划：按通道+起点汇总。"""
    groups = {}
    for s in specs:
        key = (s["fetch_channel"], start_for(con, s, full) if s["fetch_channel"] != "derive" else "-")
        groups.setdefault(key, []).append(s["metric"])
    for (ch, start), ms in sorted(groups.items()):
        print("  %-9s 起点=%-12s 终点=%s  指标 %d 个" % (ch, start, end, len(ms)))
        if len(ms) <= 8:
            print("      " + ", ".join(ms))
        else:
            print("      " + ", ".join(ms[:5]) + " ...")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--metric", help="指定指标，逗号分隔，支持 fnmatch 通配（如 wind.*）")
    ap.add_argument("--channel", choices=["w.wsd", "w.edb", "derive", "manual", "http"])
    ap.add_argument("--full", action="store_true", help="全量校准")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划，不连 Wind、不写库")
    ap.add_argument("--no-derive", action="store_true", help="跳过衍生指标重算")
    ap.add_argument("--end", help="截止日期 YYYY-MM-DD，默认今天")
    a = ap.parse_args()

    end = a.end or date.today().isoformat()
    con = db.connect()
    specs = load_specs(con, a.metric, a.channel)
    if not specs:
        print("没有匹配的指标。可用 --metric 查看，或检查取数规格是否已回填（etl_spec.py）。")
        return
    runnable = [s for s in specs if s["fetch_channel"] in ("w.wsd", "w.edb")]
    skipped = [s for s in specs if s["fetch_channel"] not in ("w.wsd", "w.edb", "derive")]

    print("[etl] %s | %s | 指标 %d（可取数 %d / 衍生 %d / 跳过 %d）" % (
        "全量" if a.full else "增量",
        " ".join(s["metric"] for s in specs[:3]) + ("…" if len(specs) > 3 else ""),
        len(specs), len(runnable),
        len([s for s in specs if s["fetch_channel"] == "derive"]), len(skipped)), flush=True)
    if skipped:
        print("  跳过不更新的指标：%s" % ", ".join(s["metric"] for s in skipped), flush=True)

    if a.dry_run:
        print("[dry-run] 取数计划：")
        plan_lines(specs, con, a.full, end)
        con.close()
        return

    w = connect_wind() if runnable else None
    t0 = time.time()
    totals = {"w.wsd": 0, "w.edb": 0}
    for ch in ("w.edb", "w.wsd"):
        group = [s for s in runnable if s["fetch_channel"] == ch]
        if not group:
            continue
        for start, sub in split_by_start(con, group, a.full):
            print("[%s] %s %s → %s（%d 个指标）" %
                  (ch, "全量" if a.full else "增量", start, end, len(sub)), flush=True)
            n, raw = do_edb(w, con, sub, start, end) if ch == "w.edb" \
                else do_wsd(w, con, sub, start, end)
            totals[ch] += n
            print("    → 写入 %d 行（取到 %d 点，累计 %.1fs）" %
                  (n, raw, time.time() - t0), flush=True)

    if not a.no_derive and (not a.metric or any(s["fetch_channel"] == "derive" for s in specs)):
        print("[derive] 重算衍生指标", flush=True)
        derive_ma60(con)
    con.execute("CHECKPOINT")
    print("\n[done] w.edb %d 行 / w.wsd %d 行，总耗时 %.1fs" %
          (totals["w.edb"], totals["w.wsd"], time.time() - t0))
    con.close()


if __name__ == "__main__":
    main()
