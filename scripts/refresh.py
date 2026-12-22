#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""刷新看板：一条命令把四大板块数据补到最新，并重建前端 JS。

触发约定（2026-11-27 起，用户明确）：
  用户说「刷新看板」时运行本脚本。会自动完成：
    1. 先看 DB 各指标保存到哪天 → 增量补全到当天（etl.py，每个指标独立回退）
    2. 重建三大板块的前端 JS（宏观/工业利润、大类资产、情绪）
    3. 跑冒烟测试确认 15 个图表配置无异常
  情绪已纳入刷新链路（取代原「仅说更新情绪指数才跑」的独立约定）；
  仍可单独说「更新情绪指数」只跑 update_daily.py。

任一步失败即中止，后续步骤不执行。

前置：Wind 终端需开着（etl.py / update_daily.py 要用 WindPy）。
用法：
    python scripts/refresh.py
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable

# (说明, 可执行程序, 参数列表)
STEPS = [
    ("增量补全 DuckDB（先看各指标最后日期，再拉到当天）", PY,
     [os.path.join(HERE, "etl.py")]),
    ("重建工业利润中间数据（DB industry.* → industry_profit.json）", PY,
     [os.path.join(HERE, "build_industry.py")]),
    ("重建中国/海外宏观 JS（DB gdp.*/pmi.* → economic-data.js）", PY,
     [os.path.join(HERE, "build_data.py")]),
    ("重建大类资产 JS（DB us10y.yield → assets-data.js）", PY,
     [os.path.join(HERE, "build_assets.py")]),
    ("更新 A股情绪（原始序列 → sent.* 写回 → sentiment-data.js）", PY,
     [os.path.join(HERE, "update_daily.py")]),
    ("冒烟测试（14 图 + 1 表格卡）", "node",
     [os.path.join(ROOT, ".probe", "smoke.js")]),
]

# 汇总展示的指标（每块取一个有代表性的）
SUMMARY = [
    ("中国GDP同比", "gdp.cn_gdp_yoy"),
    ("CPI当月同比", "cpi.total.yoy"),
    ("制造业PMI", "pmi.manufacturing"),
    ("美债10Y", "us10y.yield"),
    ("万得全A成交额", "wind.amount"),
    ("A股情绪温度", "sent.temp"),
]


def report():
    """从 DB 读各板块最新日期，打印刷新结果一览。"""
    sys.path.insert(0, HERE)
    try:
        import db
        import duckdb
    except ImportError:
        return
    try:
        con = duckdb.connect(db.DB_PATH, read_only=True)
        # 视图完整性兜底：缺视图时提示（视图定义由 create_views.py 维护，日常无需重建）
        need = {"指标字典", "全部数据明细", "中国宏观", "美国宏观", "中债收益率",
                "美债10Y", "A股核心", "两融", "主动买入净额", "市场宽度",
                "申万二级行业", "工业利润增速", "工业利润金额", "PMI", "A股情绪",
                "出口_分产品", "出口_分国别",
                "出口_东盟", "出口_欧盟", "出口_美国", "出口_中国香港", "出口_中东17国",
                "出口_日本", "出口_韩国", "出口_印度", "出口_俄罗斯", "出口_澳新",
                "出口_墨西哥", "出口_英国", "出口_中国台湾", "出口_中亚5国",
                "出口_加拿大", "出口_拉美6国", "出口_非洲8国",
                "中国CPI同比", "中国CPI环比",
                "中国PPI同比", "中国PPI环比", "中国工业企业收入",
                "中国工业增加值当月同比", "中国工业增加值累计同比"}
        have = {r[0] for r in con.execute(
            "SELECT view_name FROM duckdb_views() WHERE schema_name='main' AND NOT internal").fetchall()}
        missing = sorted(need - have)
        if missing:
            print("  [提示] 缺失视图 %s，请运行 python scripts/create_views.py" % ", ".join(missing))
        print("\n===== 刷新结果一览（DB 最新日期）=====")
        for name, metric in SUMMARY:
            rows = db.read_series(con, metric)
            if rows:
                print("  %-14s %s  值=%s" % (name, rows[-1][0], rows[-1][1]))
            else:
                print("  %-14s (无数据)" % name)
        n = con.execute("SELECT count(*) FROM series").fetchone()[0]
        m = con.execute("SELECT count(*) FROM metrics").fetchone()[0]
        print("  DB 合计：%d 指标 / %d 个观测值" % (m, n))
        con.close()
    except Exception as e:
        print("  [提示] 读取 DB 汇总失败：%s" % e)


def main():
    print("=" * 60)
    print("刷新看板 — 增量补全 + 重建 JS + 冒烟验证")
    print("前置：Wind 终端需开着")
    print("=" * 60)
    for i, (label, exe, argv) in enumerate(STEPS, 1):
        print("\n===== [%d/%d] %s =====" % (i, len(STEPS), label))
        print("  $ %s %s" % (exe, " ".join(os.path.basename(a) for a in argv)))
        r = subprocess.run([exe] + argv, cwd=ROOT)
        if r.returncode != 0:
            print("\n[中止] 第 %d 步「%s」失败（退出码 %d），后续步骤未执行。"
                  % (i, label, r.returncode))
            sys.exit(r.returncode)
    report()
    print("\n[完成] 刷新看板全部步骤成功，网页数据已是最新。")


if __name__ == "__main__":
    main()
