# -*- coding: utf-8 -*-
"""DuckDB 数据底座：指标元数据 + 时间序列两张表（2026-11-27 架构）

设计
----
成熟的两表结构：元数据是「维度」，序列值是「事实」。

    metrics(metric PK, name, domain, frequency, unit, source, channel,
            code, description, sort_order, is_active, created_at, updated_at)

    series(metric FK→metrics, date, value, PRIMARY KEY(metric, date))

- 一张表管所有指标的属性（中文名/板块/频率/单位/来源/通道/Wind代码），
  在 DBeaver 里打开「指标字典」视图就能看到完整指标字典。
- 另一张表只存观测值，一行 = 一个指标 × 一个日期 × 一个值；主键保证幂等，
  增量 upsert 覆盖同日值，全量校准覆盖历史修订。
- **有值必有元数据**：所有脚本统一走 db.upsert/upsert_many 写数，写入前
  自动把缺失的 metric 注册进 metrics（按前缀推断基础属性）。人工补充的
  中文名等在 data/source/metric_catalog.json，由 migrate_schema.py 灌入；
  日常如需修改，直接在 DBeaver 里编辑 metrics 表即可（表是唯一真相）。

数据文件：data/board.duckdb（单文件、本地、程序可读；不进网页，网页仍读
data/*-data.js 内联数据）。

依赖：pip install duckdb
"""
import datetime
import os

import duckdb

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE, "data", "board.duckdb")

# 指标前缀 → 数据域（用于自动注册元数据）
DOMAIN_BY_PREFIX = [
    ("cn.", "中国宏观"),
    ("gdp.cn_", "中国宏观"),
    ("gdp.us_", "美国宏观"),
    ("wind.", "A股核心"),
    ("bond.", "中债收益率"),
    ("us10y.", "海外利率"),
    ("margin.", "两融"),
    ("active.", "资金流向"),
    ("ma60.", "市场宽度"),
    ("sent.", "A股情绪"),
    ("sw2.", "申万二级行业"),
    ("industry.", "工业利润"),
    ("pmi.", "PMI"),
    ("export.", "出口基础数据"),
    ("cpi.", "中国通胀"),
    ("ppi.", "中国通胀"),
    ("iva.", "中国工业"),
]

META_COLS = ("metric", "name", "domain", "frequency", "unit",
             "source", "channel", "code", "description", "sort_order", "is_active")


def connect():
    """连接数据库并确保两张表存在。"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = duckdb.connect(DB_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS metrics (
            metric      VARCHAR PRIMARY KEY,
            name        VARCHAR NOT NULL,
            domain      VARCHAR NOT NULL,
            frequency   VARCHAR,
            unit        VARCHAR,
            source      VARCHAR,
            channel     VARCHAR,
            code        VARCHAR,
            description VARCHAR,
            sort_order  INTEGER DEFAULT 0,
            is_active   BOOLEAN DEFAULT TRUE,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS series (
            metric VARCHAR NOT NULL REFERENCES metrics(metric),
            date   DATE NOT NULL,
            value  DOUBLE,
            PRIMARY KEY (metric, date)
        )
    """)
    return con


def infer_meta(metric):
    """按 metric 名推断基础元数据，未知指标也能自动注册。

    人工维护的中文名/代码等在 metric_catalog.json 中由迁移脚本覆盖；
    这里只保证任何新指标入库时都不会缺元数据行。
    """
    domain = "其他"
    for prefix, d in DOMAIN_BY_PREFIX:
        if metric.startswith(prefix):
            domain = d
            break
    if metric.startswith("gdp."):
        freq = "quarterly"
    elif (metric.startswith("pmi.") or metric.startswith("industry.")
          or metric.startswith("cpi.") or metric.startswith("ppi.")
          or metric.startswith("iva.")):
        freq = "monthly"
    else:
        freq = "daily"
    if metric.endswith(".yoy") or metric.endswith(".mom") or metric.endswith(".pct") or "turnover" in metric or metric.endswith("zb"):
        unit = "%"
    elif metric.endswith(".amt"):
        unit = "亿元"
    elif metric.endswith(".SI") or "close" in metric:
        unit = "点"
    else:
        unit = ""
    if domain in ("市场宽度", "A股情绪"):
        source, channel = "计算衍生", "derive"
    elif domain in ("A股核心", "中债收益率", "申万二级行业"):
        source, channel = "WindPy WSD", "w.wsd"
    else:
        source, channel = "WindPy EDB", "w.edb"
    return {
        "metric": metric, "name": metric, "domain": domain, "frequency": freq,
        "unit": unit, "source": source, "channel": channel, "code": "",
        "description": "", "sort_order": 0, "is_active": True,
    }


def register_metric(con, metric, overwrite=True, **fields):
    """注册/更新单个指标的元数据。fields 可覆盖 infer_meta 的推断值。

    overwrite=False 时已存在的指标保持不变（用于批量自动注册不冲掉人工维护值）。
    """
    meta = infer_meta(metric)
    meta.update({k: v for k, v in fields.items() if k in META_COLS and v is not None})
    old = con.execute("SELECT 1 FROM metrics WHERE metric = ?", [metric]).fetchone()
    if old and not overwrite:
        return False
    now = datetime.datetime.now()
    if old:
        # 显式 UPDATE：不用 INSERT OR REPLACE，避免 delete+insert 与 series 外键冲突
        cols = [c for c in META_COLS if c != "metric"]
        con.execute("UPDATE metrics SET %s, updated_at=? WHERE metric=?"
                    % ",".join("%s=?" % c for c in cols),
                    [meta[c] for c in cols] + [now, metric])
    else:
        cols = ",".join(META_COLS)
        ph = ",".join("?" for _ in META_COLS)
        con.execute("INSERT INTO metrics (%s,created_at,updated_at) VALUES (%s,?,?)"
                    % (cols, ph),
                    [meta[c] for c in META_COLS] + [now, now])
    return True


def _ensure_metrics(con, metrics):
    """批量自动注册缺失指标（已存在的元数据不动）。"""
    missing = [m for m in metrics if m and
               not con.execute("SELECT 1 FROM metrics WHERE metric = ?", [m]).fetchone()]
    if not missing:
        return 0
    rows = []
    for m in sorted(set(missing)):
        v = infer_meta(m)
        rows.append([v[c] for c in META_COLS])
    sql = "INSERT OR IGNORE INTO metrics (%s) VALUES %s" % (
        ",".join(META_COLS),
        ",".join("(" + ",".join("?" for _ in META_COLS) + ")" for _ in rows),
    )
    con.execute(sql, [x for row in rows for x in row])
    return len(rows)


def upsert(con, metric, rows):
    """写入/覆盖某指标的序列。rows = [(date_str, value), ...]，value 可为 None。"""
    if not rows:
        return 0
    data = [(metric, d, v) for d, v in rows if d]
    return upsert_many(con, data)


def upsert_many(con, records, batch=5000):
    """批量写多指标。records = [(metric, date_str, value), ...]。

    DuckDB 的 executemany 逐条插入很慢（几万行会卡住），改用多值
    INSERT ... VALUES (...),(...),... 分批写入，20 万行约 1 秒。
    写值前先自动注册指标元数据（外键要求），保证有值必有元数据。
    """
    data = [r for r in records if r[1]]
    if not data:
        return 0
    _ensure_metrics(con, [r[0] for r in data])
    sql_prefix = "INSERT OR REPLACE INTO series (metric, date, value) VALUES "
    for k in range(0, len(data), batch):
        chunk = data[k:k + batch]
        import math
        def fmt_v(v):
            if v is None:
                return "NULL"
            f = float(v)
            if math.isnan(f) or math.isinf(f):
                return "NULL"
            return repr(f)
        vals = ",".join("('%s','%s',%s)" % (
            str(m).replace("'", "''"), str(d), fmt_v(v)) for m, d, v in chunk)
        con.execute(sql_prefix + vals)
    return len(data)


def read_series(con, metric):
    """读某指标序列，返回 [(date_str, value), ...]，按日期升序。"""
    rows = con.execute(
        "SELECT strftime(date, '%Y-%m-%d'), value "
        "FROM series WHERE metric = ? ORDER BY date",
        [metric],
    ).fetchall()
    return [(d, v) for d, v in rows]


def last_date(con, metric):
    """读某指标最后日期，返回 'YYYY-MM-DD' 或 None（空表）。"""
    r = con.execute("SELECT max(date) FROM series WHERE metric = ?", [metric]).fetchone()
    return r[0].strftime("%Y-%m-%d") if r and r[0] else None


def metrics(con):
    """返回所有 metric 名及点数、起止日期（兼容旧调用，返回 4 列）。"""
    return con.execute("""
        SELECT metric, count(*) AS n,
               strftime(min(date), '%Y-%m-%d') AS d0,
               strftime(max(date), '%Y-%m-%d') AS d1
        FROM series GROUP BY metric ORDER BY metric
    """).fetchall()


def metric_catalog(con):
    """返回指标元数据 + 数据覆盖统计（「指标字典」视图的数据源）。"""
    return con.execute("""
        SELECT m.metric, m.name, m.domain, m.frequency, m.unit, m.source, m.channel,
               m.code, count(s.date) AS n,
               strftime(min(s.date), '%Y-%m-%d') AS d0,
               strftime(max(s.date), '%Y-%m-%d') AS d1
        FROM metrics m LEFT JOIN series s ON m.metric = s.metric
        GROUP BY m.metric, m.name, m.domain, m.frequency, m.unit, m.source, m.channel, m.code
        ORDER BY m.domain, m.metric
    """).fetchall()


def delete_metric(con, metric):
    """删除某指标的值与元数据（DuckDB 没有级联删除，必须先删子表）。"""
    con.execute("DELETE FROM series WHERE metric = ?", [metric])
    con.execute("DELETE FROM metrics WHERE metric = ?", [metric])


def export_snapshot(con, out_dir, prefix_map):
    """把数据库导出为 JSON 快照（兼容旧链路/备份用）。

    prefix_map: {metric 前缀: 输出文件名}，按前缀分组导出为
    {series: {子指标名: [[date,value],...]}} 结构。
    """
    import json
    for prefix, fname in prefix_map.items():
        rows = con.execute(
            "SELECT metric, strftime(date, '%Y-%m-%d'), value "
            "FROM series WHERE metric LIKE ? ORDER BY metric, date",
            [prefix + "%"],
        ).fetchall()
        series = {}
        for metric, d, v in rows:
            key = metric[len(prefix):] if metric.startswith(prefix) else metric
            series.setdefault(key, []).append([d, v])
        path = os.path.join(out_dir, fname)
        json.dump({"series": series}, open(path, "w", encoding="utf-8"),
                  ensure_ascii=False)
        print("[export] %s  %d 个序列" % (path, len(series)))
