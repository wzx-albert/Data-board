# -*- coding: utf-8 -*-
"""一次性架构迁移：series 长表 → metrics(元数据) + series(事实值) 两表

会做的事：
1. 备份 data/board.duckdb → data/board.duckdb.bak_YYYYMMDD_HHMMSS
2. 建 metrics 表并注册所有指标元数据：
   - 核心指标取 data/source/metric_catalog.json（人工维护，优先）
   - industry.* / sw2.* 按 industry_codes.json / sw2_codes.json 自动生成
   - 其余按 metric 前缀推断（保证「有值必有元数据」）
3. 删掉依赖旧 series 的视图，重建 series 表（metric 外键 → metrics），搬数据
4. 重建全部视图（含「指标字典」「全部数据明细」）
5. 校验行数、指标数、外键、视图数

前提：先在 DBeaver 里断开数据库连接，否则 DuckDB 文件被锁。
可重复运行：已迁移时只补齐元数据并重建视图，不会再动数据。

用法：
    python scripts/migrate_schema.py
"""
import datetime
import json
import os
import shutil
import sys

import duckdb

import db

BASE = db.BASE
SRC = os.path.join(BASE, "data", "source")


def load(name):
    return json.load(open(os.path.join(SRC, name), encoding="utf-8"))


def has_fk(con):
    r = con.execute("SELECT sql FROM duckdb_tables() WHERE table_name='series'").fetchone()
    return bool(r and "REFERENCES METRICS" in (r[0] or "").upper())


def seed_metadata(con):
    """把元数据灌进 metrics 表。catalog 优先，行业/申万自动生成，其余按规则推断。"""
    n = 0

    # 1. 人工维护的核心指标
    cat = load("metric_catalog.json")
    for m in cat["metrics"]:
        fields = {k: v for k, v in m.items() if k != "metric"}
        db.register_metric(con, m["metric"], overwrite=True, **fields)
        n += 1
    print("[catalog]   %d 个核心指标" % n)

    # 2. 工业利润：总量 + 41 个行业 × (同比, 金额)
    ind = load("industry_codes.json")
    tot = ind["total"]
    db.register_metric(con, "industry.total.yoy", overwrite=True,
                       name="工业企业利润总额同比", domain="工业利润",
                       frequency="monthly", unit="%", source="WindPy EDB",
                       channel="w.edb", code=tot["yoy"], sort_order=1000)
    db.register_metric(con, "industry.total.amt", overwrite=True,
                       name="工业企业利润总额累计值", domain="工业利润",
                       frequency="monthly", unit="亿元", source="WindPy EDB",
                       channel="w.edb", code=tot["amt"], sort_order=1001)
    n += 2
    for i, it in enumerate(ind["industries"]):
        short = it.get("short") or it["name"]
        for suffix, unit, label, code_key in (
                ("yoy", "%", "利润同比", "yoy"),
                ("amt", "亿元", "利润总额", "amt")):
            db.register_metric(con, "industry.%s.%s" % (it["key"], suffix), overwrite=True,
                               name=short + label, domain="工业利润",
                               frequency="monthly", unit=unit, source="WindPy EDB",
                               channel="w.edb", code=it.get(code_key, ""),
                               description=it["name"], sort_order=1100 + i * 2 + (suffix == "amt"))
            n += 1
    print("[industry] %d 个工业利润指标（总量 + %d 行业×2）" %
          (2 + len(ind["industries"]) * 2, len(ind["industries"])))

    # 3. 申万二级行业 124 个收盘价
    sw2 = load("sw2_codes.json")
    for i, r in enumerate(sw2):
        code = r["code"] if isinstance(r, dict) else r
        name = r["name"] if isinstance(r, dict) else r
        db.register_metric(con, "sw2." + code, overwrite=True,
                           name=name, domain="申万二级行业", frequency="daily",
                           unit="点", source="WindPy WSD", channel="w.wsd",
                           code=code + ".close", sort_order=2000 + i)
        n += 1
    print("[sw2]      %d 个申万二级行业收盘价" % len(sw2))

    # 4. 兜底：库里还有但上面都没覆盖的指标（按前缀推断基础元数据）
    all_metrics = [r[0] for r in con.execute("SELECT DISTINCT metric FROM series").fetchall()]
    added = db._ensure_metrics(con, all_metrics)
    covered = con.execute("SELECT count(*) FROM metrics").fetchone()[0]
    print("[兜底]     自动注册 %d 个，metrics 表共 %d 个指标" % (added, covered))
    return covered


def main():
    # 阶段 1：用只读连接探测状态后立即关闭。
    # 不能先 connect() 再 copy2 —— DuckDB 读写连接会独占文件（同进程也一样），
    # copy2 会在持有连接时被 Windows 文件锁拒绝（PermissionError）。
    probe = duckdb.connect(db.DB_PATH, read_only=True)
    before = probe.execute("SELECT count(*) FROM series").fetchone()[0]
    old_metrics = probe.execute("SELECT count(DISTINCT metric) FROM series").fetchone()[0]
    migrated = has_fk(probe)
    probe.close()
    print("[check] series %d 行 / %d 个指标，已迁移=%s" % (before, old_metrics, migrated))

    # 阶段 2：无连接状态下备份，此时文件未被独占
    if not migrated:
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        bak = db.DB_PATH + ".bak_" + stamp
        try:
            shutil.copy2(db.DB_PATH, bak)
        except PermissionError:
            sys.exit("数据库文件被其它程序占用（如 DBeaver 连接着）。"
                     "请彻底退出该程序后重新运行本脚本。当前数据未做任何改动。")
        print("[backup]  %s  %.1f MB" % (bak, os.path.getsize(bak) / 1024 / 1024))

    # 阶段 3：正式连接后开始迁移
    con = db.connect()
    # 元数据先行：重建表时外键要求每个 metric 都有对应行
    n_meta = seed_metadata(con)

    if not has_fk(con):
        import create_views
        # DuckDB 不允许删被视图依赖的表，先移除所有视图
        views = [r[0] for r in con.execute(
            "SELECT view_name FROM duckdb_views() "
            "WHERE schema_name='main' AND NOT internal").fetchall()]
        for v in views:
            con.execute("DROP VIEW IF EXISTS %s" % v)
        print("[view]    已移除 %d 个旧视图" % len(views))

        con.execute("""
            CREATE TABLE series_new (
                metric VARCHAR NOT NULL REFERENCES metrics(metric),
                date   DATE NOT NULL,
                value  DOUBLE,
                PRIMARY KEY (metric, date)
            )
        """)
        con.execute("INSERT INTO series_new SELECT metric, date, value FROM series")
        con.execute("DROP TABLE series")
        con.execute("ALTER TABLE series_new RENAME TO series")
        print("[table]   series 已重建（metric 外键 → metrics）")

    # 重建视图（含「指标字典」/「全部数据明细」）
    import create_views
    create_views.main(con)

    con.execute("CHECKPOINT")

    after = con.execute("SELECT count(*) FROM series").fetchone()[0]
    new_metrics = con.execute("SELECT count(DISTINCT metric) FROM series").fetchone()[0]
    n_views = con.execute("SELECT count(*) FROM duckdb_views() "
                          "WHERE schema_name='main' AND NOT internal").fetchone()[0]
    print("\n=== 校验 ===")
    print("  序列行数：%d → %d %s" % (before, after, "OK" if before == after else "!! 不一致"))
    print("  指标数量：%d → %d（metrics 表 %d）" % (old_metrics, new_metrics, n_meta))
    print("  外键约束：%s" % ("OK" if has_fk(con) else "!! 缺失"))
    print("  视图数量：%d" % n_views)
    print("  数据库：%s  %.1f MB" % (db.DB_PATH, os.path.getsize(db.DB_PATH) / 1024 / 1024))


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
