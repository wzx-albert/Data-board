# -*- coding: utf-8 -*-
"""在 DuckDB 里创建「按板块分好」的视图，方便在 DBeaver 里直接双击看数据。

两表架构（2026-11-27 起）：
- metrics  = 指标元数据主表（一行一个指标：名称/域/频率/单位/来源/代码…）
- series   = 时间序列事实表（一行一个观测，metric 外键指向 metrics）
- 视图是虚拟的，不占空间；宽表视图给人看，底层仍只有两张表。

其中（视图名统一使用中文）：
- 指标字典：含点数与起止日期——运维入口
- 全部数据明细：观测值 + 元数据（打开前建议先按指标/日期筛选）
- 其余按板块把长表 pivot 成宽表

用法（先关掉 DBeaver 的连接，否则文件被锁）：
    python scripts/create_views.py
"""
import json
import os

import db


def build_views():
    """返回 {视图名: SQL}。纯构造，不连库。"""
    # 124 个申万二级行业，每个一列（列名用指数代码，避免中文转写歧义）
    sw2_codes = json.load(open(os.path.join(db.BASE, "data", "source", "sw2_codes.json"),
                               encoding="utf-8"))
    sw2_cols = []
    for r in sw2_codes:
        code = r["code"] if isinstance(r, dict) else r
        sw2_cols.append(
            "max(CASE WHEN metric='sw2.%s' THEN value END) AS \"%s\"" % (code, code)
        )

    # 工业利润：总量 + 8 个行业，增速与金额各一套宽表视图
    ind_cfg = json.load(open(os.path.join(db.BASE, "data", "source", "industry_codes.json"),
                             encoding="utf-8"))
    ind_yoy_cols = ['max(CASE WHEN metric=\'industry.total.yoy\' THEN value END) AS "总额同比"']
    # 总量金额单位是亿元，×10000 换成万元，与行业列单位一致
    ind_amt_cols = ['max(CASE WHEN metric=\'industry.total.amt\' THEN value*10000 END) AS "总额_万元"']
    for ind in ind_cfg["industries"]:
        key, name = ind["key"], ind["name"]
        ind_yoy_cols.append(
            "max(CASE WHEN metric='industry.%s.yoy' THEN value END) AS \"%s\"" % (key, name))
        ind_amt_cols.append(
            "max(CASE WHEN metric='industry.%s.amt' THEN value END) AS \"%s\"" % (key, name))

    views = {
        # ---- 元数据/事实入口 ----
        "指标字典": """
            SELECT m.metric AS "指标ID", m.name AS "名称", m.domain AS "数据域",
                   m.frequency AS "频率", m.unit AS "单位", m.source AS "数据源",
                   m.channel AS "通道", m.code AS "Wind代码", m.description AS "说明",
                   m.is_active AS "启用", count(s.date) AS "点数",
                   strftime(min(s.date), '%Y-%m-%d') AS "起始",
                   strftime(max(s.date), '%Y-%m-%d') AS "最新"
            FROM metrics m LEFT JOIN series s ON m.metric = s.metric
            GROUP BY m.metric, m.name, m.domain, m.frequency, m.unit, m.source,
                     m.channel, m.code, m.description, m.is_active
            ORDER BY m.domain, m.metric
        """,
        "全部数据明细": """
            SELECT s.date AS "日期", m.metric AS "指标ID", m.name AS "指标名称",
                   m.domain AS "数据域", m.unit AS "单位", s.value AS "值"
            FROM series s JOIN metrics m ON s.metric = m.metric
        """,
        # ---- 各板块宽表 ----
        "中国宏观": """
            SELECT date,
                   max(CASE WHEN metric='gdp.cn_gdp_yoy'      THEN value END) AS gdp_yoy,
                   max(CASE WHEN metric='gdp.cn_contrib_cons' THEN value END) AS contrib_cons,
                   max(CASE WHEN metric='gdp.cn_contrib_cap'  THEN value END) AS contrib_cap,
                   max(CASE WHEN metric='gdp.cn_contrib_net'  THEN value END) AS contrib_net
            FROM series WHERE metric LIKE 'gdp.cn_%'
            GROUP BY date
        """,
        "美国宏观": """
            SELECT date,
                   max(CASE WHEN metric='gdp.us_gdp_saar'    THEN value END) AS gdp_saar,
                   max(CASE WHEN metric='gdp.us_contrib_pce' THEN value END) AS contrib_pce,
                   max(CASE WHEN metric='gdp.us_contrib_inv' THEN value END) AS contrib_inv,
                   max(CASE WHEN metric='gdp.us_contrib_gov' THEN value END) AS contrib_gov,
                   max(CASE WHEN metric='gdp.us_contrib_net' THEN value END) AS contrib_net
            FROM series WHERE metric LIKE 'gdp.us_%'
            GROUP BY date
        """,
        "中债收益率": """
            SELECT date,
                   max(CASE WHEN metric='bond.y1'  THEN value END) AS cn_y1,
                   max(CASE WHEN metric='bond.y10' THEN value END) AS cn_y10,
                   max(CASE WHEN metric='bond.aa3' THEN value END) AS cn_aa3
            FROM series WHERE metric LIKE 'bond.%'
            GROUP BY date
        """,
        "美债10Y": """
            SELECT date,
                   max(CASE WHEN metric='us10y.yield' THEN value END) AS "美债10Y收益率"
            FROM series WHERE metric LIKE 'us10y.%'
            GROUP BY date
        """,
        "A股核心": """
            SELECT date,
                   max(CASE WHEN metric='wind.amount'        THEN value END) AS amount,
                   max(CASE WHEN metric='wind.turnover'      THEN value END) AS turnover,
                   max(CASE WHEN metric='wind.pe'            THEN value END) AS pe,
                   max(CASE WHEN metric='wind.pb'            THEN value END) AS pb,
                   max(CASE WHEN metric='wind.mktcap_total'  THEN value END) AS mktcap_total,
                   max(CASE WHEN metric='wind.mktcap_float'  THEN value END) AS mktcap_float,
                   max(CASE WHEN metric='wind.index_close'   THEN value END) AS index_close
            FROM series WHERE metric LIKE 'wind.%'
            GROUP BY date
        """,
        "两融": """
            WITH m AS (
                SELECT date,
                       max(CASE WHEN metric='margin.rzye'  THEN value END) AS rzye,
                       max(CASE WHEN metric='margin.rzmre' THEN value END) AS rzmre
                FROM series WHERE metric LIKE 'margin.%'
                GROUP BY date
            )
            SELECT m.date, m.rzye, m.rzmre,
                   round(m.rzye / NULLIF(w.cap_f, 0) * 100, 4) AS rzye_pct_float
            FROM m
            LEFT JOIN (
                SELECT date, value AS cap_f FROM series WHERE metric='wind.mktcap_float'
            ) w ON m.date = w.date
        """,
        "主动买入净额": """
            SELECT date, value AS net_active_buy
            FROM series WHERE metric='active.net_active_buy'
        """,
        "市场宽度": """
            SELECT date,
                   max(CASE WHEN metric='ma60.pct'   THEN value END) AS pct,
                   max(CASE WHEN metric='ma60.above' THEN value END) AS above,
                   max(CASE WHEN metric='ma60.total' THEN value END) AS total
            FROM series WHERE metric LIKE 'ma60.%'
            GROUP BY date
        """,
        "申万二级行业": """
            SELECT date, %s
            FROM series WHERE metric LIKE 'sw2.%%'
            GROUP BY date
        """ % ",".join(sw2_cols),
        "工业利润增速": """
            SELECT date, %s
            FROM series WHERE metric LIKE 'industry.%%.yoy'
            GROUP BY date
        """ % ",".join(ind_yoy_cols),
        "工业利润金额": """
            SELECT date, %s
            FROM series WHERE metric LIKE 'industry.%%.amt'
            GROUP BY date
        """ % ",".join(ind_amt_cols),
        "PMI": """
            SELECT date,
                   max(CASE WHEN metric='pmi.manufacturing' THEN value END) AS "制造业PMI",
                   max(CASE WHEN metric='pmi.services' THEN value END) AS "服务业PMI",
                   max(CASE WHEN metric='pmi.construction' THEN value END) AS "建筑业PMI"
            FROM series WHERE metric LIKE 'pmi.%%' AND metric NOT LIKE 'pmi.sub.%%'
            GROUP BY date
        """,
        "PMI分项": """
            SELECT date,
                   max(CASE WHEN metric='pmi.sub.production'     THEN value END) AS "生产",
                   max(CASE WHEN metric='pmi.sub.new_orders'     THEN value END) AS "新订单",
                   max(CASE WHEN metric='pmi.sub.new_export'     THEN value END) AS "新出口订单",
                   max(CASE WHEN metric='pmi.sub.backlog'        THEN value END) AS "在手订单",
                   max(CASE WHEN metric='pmi.sub.fg_inventory'   THEN value END) AS "产成品库存",
                   max(CASE WHEN metric='pmi.sub.rm_inventory'   THEN value END) AS "原材料库存",
                   max(CASE WHEN metric='pmi.sub.purchase'       THEN value END) AS "采购量",
                   max(CASE WHEN metric='pmi.sub.import'         THEN value END) AS "进口",
                   max(CASE WHEN metric='pmi.sub.ex_factory'     THEN value END) AS "出厂价格",
                   max(CASE WHEN metric='pmi.sub.rm_purchase_px' THEN value END) AS "原材料购进价格",
                   max(CASE WHEN metric='pmi.sub.employment'     THEN value END) AS "从业人员",
                   max(CASE WHEN metric='pmi.sub.delivery'       THEN value END) AS "供应商配送时间",
                   max(CASE WHEN metric='pmi.sub.expectation'    THEN value END) AS "生产经营预期"
            FROM series WHERE metric LIKE 'pmi.sub.%%'
            GROUP BY date
        """,
        "A股情绪": """
            SELECT date,
                   max(CASE WHEN metric='sent.amt_cap'   THEN value END) AS "成交额/流通市值",
                   max(CASE WHEN metric='sent.turnover'  THEN value END) AS "换手率",
                   max(CASE WHEN metric='sent.ma60'      THEN value END) AS "站上60日线占比",
                   max(CASE WHEN metric='sent.mbuy'      THEN value END) AS "融资买入/成交额",
                   max(CASE WHEN metric='sent.mbal'      THEN value END) AS "融资余额/流通市值",
                   max(CASE WHEN metric='sent.abuy'      THEN value END) AS "主动买入/成交金额",
                   max(CASE WHEN metric='sent.pe'        THEN value END) AS "全A市盈率TTM",
                   max(CASE WHEN metric='sent.pb'        THEN value END) AS "全A市净率",
                   max(CASE WHEN metric='sent.erp'       THEN value END) AS "EP减10Y国债",
                   max(CASE WHEN metric='sent.temp'      THEN value END) AS "情绪温度",
                   max(CASE WHEN metric='sent.pctl.amt_cap'  THEN value END) AS "分位_成交额/流通市值",
                   max(CASE WHEN metric='sent.pctl.turnover' THEN value END) AS "分位_换手率",
                   max(CASE WHEN metric='sent.pctl.ma60'     THEN value END) AS "分位_站上60日线",
                   max(CASE WHEN metric='sent.pctl.mbuy'     THEN value END) AS "分位_融资买入",
                   max(CASE WHEN metric='sent.pctl.mbal'     THEN value END) AS "分位_融资余额",
                   max(CASE WHEN metric='sent.pctl.abuy'     THEN value END) AS "分位_主动买入",
                   max(CASE WHEN metric='sent.pctl.pe'       THEN value END) AS "分位_市盈率",
                   max(CASE WHEN metric='sent.pctl.pb'       THEN value END) AS "分位_市净率",
                   max(CASE WHEN metric='sent.pctl.erp'      THEN value END) AS "分位_ERP"
            FROM series WHERE metric LIKE 'sent.%%'
            GROUP BY date
        """,
    }

    # ---- 出口基础数据宽表（来自 export_raw_basic.json 的列头，三维各建） ----
    exp_path = os.path.join(db.BASE, "data", "source", "export_raw_basic.json")
    if os.path.exists(exp_path):
        exp = json.load(open(exp_path, encoding="utf-8"))

        def esc(s):
            return str(s).replace('"', '""')

        # 1) 产品：日期 × 40 产品
        cols = []
        for prod in exp["A"]["colHeaders"]:
            m = "export.product." + str(prod)
            cols.append('max(CASE WHEN metric=\'%s\' THEN value END) AS "%s"'
                        % (m.replace("'", "''"), esc(prod)))
        views["出口_分产品"] = (
            'SELECT date, %s FROM series WHERE metric LIKE \'export.product.%%\' GROUP BY date'
            % ",".join(cols))

        # 2) 国别：日期 × 38 指标（列名 = 地区_当月 / 地区_累计）
        cols = []
        for j, ind in enumerate(exp["B"]["colHeaders"][1:], start=1):
            reg = exp["B"]["regionRow2"][j] or "总出口"
            suffix = "当月" if j <= 19 else "累计"
            col = str(reg).replace("（", "").replace("）", "") + "_" + suffix
            m = "export.country." + str(ind)
            cols.append('max(CASE WHEN metric=\'%s\' THEN value END) AS "%s"'
                        % (m.replace("'", "''"), esc(col)))
        views["出口_分国别"] = (
            'SELECT date, %s FROM series WHERE metric LIKE \'export.country.%%\' GROUP BY date'
            % ",".join(cols))

        # 3) 地区 × 产品：17 个地区各一张（日期 × 38 产品）
        for country, blk in exp["C"].items():
            cols = []
            for prod in blk["colHeaders"][1:]:
                m = "export.geo.%s.%s" % (country, prod)
                cols.append('max(CASE WHEN metric=\'%s\' THEN value END) AS "%s"'
                            % (m.replace("'", "''"), esc(prod)))
            views["出口_" + country] = (
                'SELECT date, %s FROM series WHERE metric LIKE \'export.geo.%s.%%\' GROUP BY date'
                % (",".join(cols), str(country).replace("'", "''")))

    # ---- CPI 分项宽表：日期 × 44 项，同比 / 环比各一张 ----
    cpi_path = os.path.join(db.BASE, "data", "source", "cpi_codes.json")
    if os.path.exists(cpi_path):
        cpi_items = json.load(open(cpi_path, encoding="utf-8"))["items"]
        for suf, label in (("yoy", "同比"), ("mom", "环比")):
            cols = []
            for it in cpi_items:
                m = "cpi.%s.%s" % (it["key"], suf)
                cols.append('max(CASE WHEN metric=\'%s\' THEN value END) AS "%s"'
                            % (m, str(it["name"]).replace('"', '""')))
            views["中国CPI" + label] = (
                'SELECT date, %s FROM series WHERE metric LIKE \'cpi.%%.%s\' GROUP BY date'
                % (",".join(cols), suf))

    # ---- PPI 分行业宽表：日期 × 41 行业，同比 / 环比各一张 ----
    ppi_path = os.path.join(db.BASE, "data", "source", "ppi_codes.json")
    if os.path.exists(ppi_path):
        ppi_items = json.load(open(ppi_path, encoding="utf-8"))["items"]
        for suf, label in (("yoy", "同比"), ("mom", "环比")):
            cols = []
            for it in ppi_items:
                if not it.get(suf + "_code"):
                    continue
                m = "ppi.%s.%s" % (it["key"], suf)
                cols.append('max(CASE WHEN metric=\'%s\' THEN value END) AS "%s"'
                            % (m, str(it["name"]).replace('"', '""')))
            views["中国PPI" + label] = (
                'SELECT date, %s FROM series WHERE metric LIKE \'ppi.%%.%s\' GROUP BY date'
                % (",".join(cols), suf))

    # ---- 工业企业营业收入宽表：日期 × (总量 + 41 行业) ----
    rev_path = os.path.join(db.BASE, "data", "source", "industry_rev_codes.json")
    if os.path.exists(rev_path):
        rev = json.load(open(rev_path, encoding="utf-8"))
        cols = ['max(CASE WHEN metric=\'industry.rev.total\' THEN value END) AS "工业企业"']
        for it in rev["industries"]:
            m = "industry.rev.%s" % it["key"]
            cols.append('max(CASE WHEN metric=\'%s\' THEN value END) AS "%s"'
                        % (m, str(it["name"]).replace('"', '""')))
        views["中国工业企业收入"] = (
            'SELECT date, %s FROM series WHERE metric LIKE \'industry.rev.%%\' GROUP BY date'
            % ",".join(cols))

    # ---- 月度中国经济宽表：日期 × (23 项新增 cn.* + CPI/PPI/工业利润累计同比) ----
    cm_path = os.path.join(db.BASE, "data", "source", "china_macro_codes.json")
    if os.path.exists(cm_path):
        cm = json.load(open(cm_path, encoding="utf-8"))
        metrics = [it["metric"] for it in cm["items"]]
        cols = ['max(CASE WHEN metric=\'%s\' THEN value END) AS "%s"'
                % (m, str(it["name"]).replace('"', '""'))
                for it, m in zip(cm["items"], metrics)]
        views["中国经济月度"] = (
            'SELECT date, %s FROM series WHERE metric IN (%s) GROUP BY date'
            % (",".join(cols), ",".join("'%s'" % m for m in metrics)))

    # ---- 工业增加值宽表：日期 × 41 行业，当月同比 / 累计同比各一张 ----
    va_path = os.path.join(db.BASE, "data", "source", "industry_va_codes.json")
    if os.path.exists(va_path):
        va = json.load(open(va_path, encoding="utf-8"))
        for suf, label in (("mom", "当月同比"), ("cum", "累计同比")):
            cols = []
            for it in va["items"]:
                m = "iva.%s.%s" % (it["key"], suf)
                cols.append('max(CASE WHEN metric=\'%s\' THEN value END) AS "%s"'
                            % (m, str(it["name"]).replace('"', '""')))
            views["中国工业增加值" + label] = (
                'SELECT date, %s FROM series WHERE metric LIKE \'iva.%%.%s\' GROUP BY date'
                % (",".join(cols), suf))

    return views


def main(con=None, verbose=True):
    con = con or db.connect()
    views = build_views()
    for name, sql in views.items():
        con.execute('CREATE OR REPLACE VIEW "%s" AS %s' % (name.replace('"', '""'), sql))
        if verbose:
            n = con.execute('SELECT count(*) FROM "%s"' % name.replace('"', '""')).fetchone()[0]
            print("  %-16s %6d 行" % (name, n))
    # 清理改名后遗留的旧英文视图（v_ 前缀；本次生成的中文名不在此列）
    stale = [r[0] for r in con.execute(
        "SELECT view_name FROM duckdb_views() "
        "WHERE schema_name='main' AND NOT internal AND view_name LIKE 'v\\_%' ESCAPE '\\'"
    ).fetchall()]
    for name in stale:
        con.execute('DROP VIEW IF EXISTS "%s"' % name.replace('"', '""'))
        if verbose:
            print("  [清理旧视图] %s" % name)
    if verbose:
        print("\n完成：共 %d 个视图，DBeaver 刷新连接后在 main → 视图 下查看。" % len(views))
        print("底层只有 metrics（元数据）和 series（值）两张表，视图不额外占空间。")
    return views


if __name__ == "__main__":
    con = db.connect()
    main(con)
    con.execute("CHECKPOINT")
