/* ============================================================================
 * 图表注册表 —— 全站唯一需要修改的配置文件
 * ----------------------------------------------------------------------------
 * 新增一张图：在 charts 数组里追加一个对象，给一个新的 id 即可，页面会自动渲染。
 *
 * 字段说明：
 *   id         全局唯一编号（正整数，递增）。以后说"改图 7"即指这里的 id。
 *   page       所属页面 id（见 pages）
 *   title      图标题
 *   subtitle   副标题（频率 · 口径）
 *   unit       单位，用于数值展示与 tooltip
 *   axisType   'category' 季度/离散期数  |  'time' 日度、月度
 *   series[]   数据系列，key 指向 data/economic-data.js / assets-data.js 里 series 的键
 *              { key, name, type:'line'|'bar', color, stack?, area?, dashed?, width? }
 *   ranges     时间快捷区间 [{ label, periods }]，periods 为显示最近若干期，null=全部
 *   default    默认区间 label
 *   source     数据来源（显示在卡片底部）
 * ========================================================================== */
window.DASHBOARD_CONFIG = {
  title: "宏观与市场指标看板",

  pages: [
    { id: "cn-macro", name: "中国宏观", desc: "经济增长、价格与政策脉络",
      children: [
        { id: "industry", name: "工业利润", desc: "工业企业利润增速与分行业明细" },
        { id: "inflation", name: "中国通胀", desc: "CPI / PPI 分项环比与物价走势" },
        { id: "export", name: "出口看板", desc: "产品×国别、分产品、分国别" },
        { id: "forecast", name: "经济预测", desc: "2027 年主要机构预测分布 · 预测时间2026/11" }
      ] },
    { id: "industry", name: "工业利润", desc: "工业企业利润增速与 35 个行业利润明细", parent: "cn-macro" },
    { id: "inflation", name: "中国通胀", desc: "CPI / PPI 分项环比与物价走势", parent: "cn-macro" },
    { id: "export", name: "出口看板", desc: "产品×国别、分产品、分国别", parent: "cn-macro",
      single: true },
    { id: "overseas", name: "海外宏观", desc: "美国及主要经济体增长与结构" },
    { id: "assets",   name: "大类资产", desc: "利率、汇率、权益与商品价格" },
    { id: "sentiment", name: "A股情绪", desc: "量、价、资金、估值、风险溢价五个维度",
      overview: "sentiment" },
    { id: "forecast", name: "经济预测", desc: "2027 年主要机构预测分布 · 预测时间2026/11",
      parent: "cn-macro", single: true }
  ],

  charts: [
    /* ---------------------------------------------------------------- 图 31 */
    {
      id: 31,
      order: 0,
      page: "cn-macro",
      title: "重点经济数据",
      subtitle: "月度同比热力表，按 GDP / 生产 / 内需 / 外贸 / 物价 / 金融 / 财政分组",
      macroHeat: true,
      span2: true,
      note: "底色=数值热力（红涨蓝跌，全表共用色阶）；「相比上月」为 0 居中数据条（pp，GDP 当季行不适用）；" +
        "地产销售当月同比 = 商品房销售面积累计值差分出当月值后算同比；出口 2 月为累计同比、3–12 月为当月同比",
      source: "国家统计局 / Wind EDB（cn.* 中国经济月度、CPI、PPI、GDP）",
      channel: "WindPy EDB"
    },

    /* ---------------------------------------------------------------- 图 32 */
    {
      id: 32,
      order: 0.5,
      page: "cn-macro",
      title: "重点经济数据 · 近 6 期走势",
      subtitle: "生产 / 消费 / 投资 / 地产 / 出口 / 物价 / 金融 / 财政，各指标近 6 期当月或累计同比（%）",
      trendGrid: true,
      span2: true,
      source: "国家统计局 / Wind EDB（cn.* 中国经济月度、CPI、PPI）",
      note: "折线末端箭头+数值为最新一期；垂直细线连至 0 轴；全图共用左侧 Y 轴刻度"
    },

    /* ---------------------------------------------------------------- 图 1 */
    {
      id: 1,
      page: "cn-macro",
      rowKey: "gdpRow",
      title: "中国 GDP 不变价当季同比",
      subtitle: "季度 · 当季同比及三大需求拉动（支出法）",
      unit: "%",
      axisType: "category",
      axisTickBy: "Q1",
      statKey: "cn_gdp_yoy",
      tooltipUnit: false,
      series: [
        { key: "cn_contrib_cons", name: "最终消费支出", type: "bar", color: "red",    stack: "c" },
        { key: "cn_contrib_cap",  name: "资本形成总额", type: "bar", color: "blue",   stack: "c" },
        { key: "cn_contrib_net",  name: "净出口",       type: "bar", color: "orange", stack: "c" },
        { key: "cn_gdp_yoy",      name: "GDP 当季同比", type: "line", color: "ink", width: 2.2 }
      ],
      ranges: [
        { label: "5年", periods: 20 },
        { label: "10年", periods: 40 },
        { label: "全部", periods: null }
      ],
      default: "全部",
      note: "堆叠柱为三大需求拉动（官方值，加总=GDP 同比）；2015 年及以前 Wind 无拉动分项数据，仅显示 GDP 线",
      source: "国家统计局 / Wind EDB（M0039354、M6001137、M6001138、M6001139）",
      channel: "WindPy EDB"
    },

    /* ---------------------------------------------------------------- 图 34 */
    {
      id: 34,
      order: 1.1,
      page: "cn-macro",
      rowKey: "gdpRow",
      title: "投资 · 消费 · 出口季度同比",
      subtitle: "季度 · 带标记点（%）",
      unit: "%",
      quarterDemand: true,
      source: "国家统计局 / 海关总署 / Wind EDB（M0000273、M0001440、M0001428、M0043623）",
      channel: "DuckDB 派生",
      note: "投资取 3/6/9/12 月累计同比；社零 Q1 用累计、Q2–Q4 用当月增速均值；出口用累计金额按季度做差算当季同比"
    },

    /* ---------------------------------------------------------------- 图 14 */
    {
      id: 14,
      order: 1.5,
      page: "cn-macro",
      rowKey: "pmiRow",
      title: "中国 PMI ",
      subtitle: "月度 · 默认走势图，可切换「季节性」；勾选指标、选时间范围",
      unit: "%",
      axisType: "category",
      dataKey: "pmi_seasonal",
      years: 5,
      view: "series",
      note: "默认展示走势图（最近 5 年），点「季节性」按 1-12 月叠加每年同月；点图例增删某一年，灰虚线为荣枯线 50",
      source: "国家统计局 / Wind EDB（M0017126、M5207838、M5207831）",
      channel: "WindPy EDB"
    },

    /* ---------------------------------------------------------------- 图 33 */
    {
      id: 33,
      order: 1.6,
      page: "cn-macro",
      rowKey: "pmiRow",
      title: "制造业 PMI 分项 · 近两月对比",
      subtitle: "13 个分项最近两个月对比（柱顶标数值，灰蓝=上月、红=当月，重点分项加粗）",
      unit: "点",
      pmiSubBar: true,
      source: "国家统计局 / Wind EDB（13 个制造业 PMI 分项，如 M0017127 生产、M0017128 新订单）",
      channel: "WindPy EDB"
    },

    /* ---------------------------------------------------------------- 图 13 */
    {
      id: 13,
      page: "industry",
      title: "工业企业利润增速与正增长行业占比",
      subtitle: "月度 · 利润总额累计同比与 41 个行业中利润正增长的占比（1-2月合并发布）",
      unit: "%",
      axisType: "category",
      axisTickBy: "-12|-06",
      statKey: "ind_profit_total",
      tooltipUnit: true,
      yAxes: [
        { unit: "%", scale: true, splitLine: true },
        { unit: "%", min: 0, max: 100, splitLine: false }
      ],
      gridRight: 40,
      series: [
        { key: "ind_profit_total",           name: "利润总额同比",   type: "line", color: "ink",  width: 2, connectNulls: true },
        { key: "ind_profit_positive_share",  name: "正增长行业占比", type: "bar", color: "blue", yAxisIndex: 1, barWidth: "45%" }
      ],
      ranges: [
        { label: "3年", periods: 36 },
        { label: "5年", periods: 60 },
        { label: "全部", periods: null }
      ],
      default: "5年",
      note: "左轴为利润总额累计同比，右轴为累计同比为正的行业占比（41 个行业大类，早年按有数据的行业数计算）；2021年2-5月低基数同比明显偏高（83~179%），图中已隐去该时段（底层数据保留）；分行业金额/同比/拉动/占比见右侧表格",
      source: "国家统计局 / Wind EDB（M0000557 等）",
      channel: "WindPy EDB"
    },

    /* ------------------------------------------------- 图 15（工业利润明细表） */
    {
      id: 15,
      order: 13.5,
      page: "industry",
      title: "工业企业利润",
      subtitle: "月度 · 金额 + 同比 / 拉动 / 占比（所选月份、上月及变化，累计口径）",
      tableOnly: true,
      note: "展示 36 个主要行业，大类与顺序同图 26",
      source: "国家统计局 / Wind EDB（M0000557 等）",
      channel: "WindPy EDB"
    },

    /* ------------------------------------------------- 图 35（工业增加值分组热力表） */
    {
      id: 35,
      order: 14,
      page: "industry",
      title: "规模以上工业企业工业增加值",
      subtitle: "月度同比热力表 · 可切换当月 / 累计，按五大类分组展示过去 12 个月（不含 1 月）",
      industryVaHeat: true,
      span2: true,
      note: "底色=数值热力（红涨蓝跌，全表共用色阶）；最右「相比上月」为 0 居中数据条（pp）；" +
        "不含 1 月；2 月不发布当月同比，当月口径下 2 月沿用累计同比；展示 36 个主要行业，大类与顺序同图 26",
      source: "国家统计局 / Wind EDB（中国工业.xlsx，41 行业 × 当月/累计同比）",
      channel: "WindPy EDB"
    },

    /* ---------------------------------------------------------------- 图 2 */
    {
      id: 2,
      page: "overseas",
      title: "美国 GDP 增速与结构",
      subtitle: "季度 · 实际 GDP 季调环比折年率及分项拉动",
      unit: "%",
      axisType: "category",
      statKey: "us_gdp_saar",
      tooltipUnit: false,
      series: [
        { key: "us_contrib_pce", name: "个人消费支出", type: "bar", color: "red",    stack: "y" },
        { key: "us_contrib_inv", name: "私人投资",     type: "bar", color: "blue",   stack: "y" },
        { key: "us_contrib_gov", name: "政府支出",     type: "bar", color: "purple", stack: "y" },
        { key: "us_contrib_net", name: "净出口", type: "bar", color: "teal",   stack: "y" },
        { key: "us_gdp_saar",    name: "实际 GDP",     type: "line", color: "ink",   width: 2 }
      ],
      ranges: [
        { label: "5年", periods: 20 },
        { label: "10年", periods: 40 },
        { label: "全部", periods: null }
      ],
      default: "5年",
      note: "各分项为 BEA 环比拉动率官方值",
      source: "BEA / Wind EDB（G0000002、G0001773、G0001777、G0001784、G0001791）",
      channel: "WindPy EDB"
    },

    /* ---------------------------------------------------------------- 图 3 */
    {
      id: 3,
      page: "assets",
      title: "美国 10 年期国债收益率",
      subtitle: "日度 · 美国财政部国债收益率曲线",
      unit: "%",
      axisType: "time",
      deltaMode: "bp",
      series: [
        { key: "us10y_yield", name: "10Y 美债收益率", type: "line", color: "blue", area: true, width: 1.6 }
      ],
      ranges: [
        { label: "6个月", periods: 125 },
        { label: "1年",   periods: 250 },
        { label: "3年",   periods: 750 },
        { label: "全部",  periods: null }
      ],
      default: "3年",
      source: "美国财政部（Wind EDB 转引）",
      channel: "Wind EDB"
    },

    /* ==================================================================
     * A股情绪板块（page: sentiment）
     * 与上面三张图不同：dataKey 指向 data/sentiment-data.js，
     * modeToggle 开启后每张图可在「值 / 历史分位」之间切换。
     * ================================================================== */

    /* ---------------------------------------------------------------- 图 4 */
    {
      id: 4,
      page: "sentiment",
      group: "量",
      title: "成交额占流通市值比例",
      subtitle: "日度 · A股成交额 ÷ A股流通市值，反映换手活跃度",
      unit: "%",
      digits: 2,
      axisType: "time",
      dataKey: "sent_amt_cap",
      modeToggle: true,
      ranges: [
        { label: "1年", periods: 250 },
        { label: "3年", periods: 750 },
        { label: "5年", periods: 1250 },
        { label: "全部", periods: null }
      ],
      default: "3年",
      source: "Wind · 万得全A(881001.WI) 成交额与流通市值(mkt_cap_ashare)",
      channel: "Wind WSD"
    },

    /* ---------------------------------------------------------------- 图 5 */
    {
      id: 5,
      page: "sentiment",
      group: "量",
      title: "换手率",
      subtitle: "日度 · 万得全A 指数换手率",
      unit: "%",
      digits: 2,
      axisType: "time",
      dataKey: "sent_turnover",
      modeToggle: true,
      ranges: [
        { label: "1年", periods: 250 },
        { label: "3年", periods: 750 },
        { label: "5年", periods: 1250 },
        { label: "全部", periods: null }
      ],
      default: "3年",
      source: "Wind EDB Y0136582 · 万得全A指数换手率（官方值）",
      channel: "Wind EDB"
    },

    /* ---------------------------------------------------------------- 图 6 */
    {
      id: 6,
      page: "sentiment",
      group: "价",
      title: "站上60日线行业占比",
      subtitle: "日度 · 收盘价 > 60日均线 的申万二级行业数占比",
      unit: "%",
      digits: 1,
      axisType: "time",
      dataKey: "sent_ma60",
      modeToggle: true,
      ranges: [
        { label: "1年", periods: 250 },
        { label: "3年", periods: 750 },
        { label: "5年", periods: 1250 },
        { label: "全部", periods: null }
      ],
      default: "3年",
      source: "Wind 申万二级行业指数（124个）自算（收盘价 > MA60）",
      channel: "Wind"
    },

    /* ---------------------------------------------------------------- 图 7 */
    {
      id: 7,
      page: "sentiment",
      group: "资金",
      title: "融资买入额占成交额",
      subtitle: "日度 · 融资买入额 ÷ A股成交额",
      unit: "%",
      digits: 2,
      axisType: "time",
      dataKey: "sent_mbuy",
      modeToggle: true,
      ranges: [
        { label: "1年", periods: 250 },
        { label: "3年", periods: 750 },
        { label: "全部", periods: null }
      ],
      default: "3年",
      note: "两融自 2010-03 起",
      source: "Wind EDB（M0075987 融资买入额）÷ Wind 万得全A 成交额",
      channel: "WindPy EDB + WSD"
    },

    /* ---------------------------------------------------------------- 图 8 */
    {
      id: 8,
      page: "sentiment",
      group: "资金",
      title: "融资余额占流通市值",
      subtitle: "日度 · 融资余额 ÷ A股流通市值",
      unit: "%",
      digits: 2,
      axisType: "time",
      dataKey: "sent_mbal",
      modeToggle: true,
      ranges: [
        { label: "1年", periods: 250 },
        { label: "3年", periods: 750 },
        { label: "全部", periods: null }
      ],
      default: "3年",
      note: "两融自 2010-03 起",
      source: "Wind EDB（M0075990 融资余额）÷ Wind 万得全A 流通市值(mkt_cap_ashare)",
      channel: "WindPy EDB + WSD"
    },

    /* ---------------------------------------------------------------- 图 9 */
    {
      id: 9,
      page: "sentiment",
      group: "资金",
      title: "主动买入占成交金额",
      subtitle: "日度 · 资金净主动买入额 ÷ A股成交额",
      unit: "%",
      digits: 2,
      axisType: "time",
      dataKey: "sent_abuy",
      modeToggle: true,
      ranges: [
        { label: "1年", periods: 250 },
        { label: "3年", periods: 750 },
        { label: "全部", periods: null }
      ],
      default: "3年",
      note: "净主动买入额自 2010-01 起",
      source: "Wind EDB（M0062050 资金净主动买入额）÷ Wind 万得全A 成交额",
      channel: "WindPy EDB"
    },

    /* ---------------------------------------------------------------- 图 10 */
    {
      id: 10,
      page: "sentiment",
      group: "估值",
      title: "全A 市盈率（TTM）",
      subtitle: "日度 · 万得全A(881001.WI) 整体法",
      unit: "倍",
      digits: 2,
      axisType: "time",
      dataKey: "sent_pe",
      modeToggle: true,
      ranges: [
        { label: "1年", periods: 250 },
        { label: "3年", periods: 750 },
        { label: "5年", periods: 1250 },
        { label: "全部", periods: null }
      ],
      default: "5年",
      source: "Wind · 万得全A(881001.WI) 市盈率 TTM",
      channel: "Wind WSD"
    },

    /* ---------------------------------------------------------------- 图 11 */
    {
      id: 11,
      page: "sentiment",
      group: "估值",
      title: "全A 市净率",
      subtitle: "日度 · 万得全A(881001.WI) 整体法",
      unit: "倍",
      digits: 2,
      axisType: "time",
      dataKey: "sent_pb",
      modeToggle: true,
      ranges: [
        { label: "1年", periods: 250 },
        { label: "3年", periods: 750 },
        { label: "5年", periods: 1250 },
        { label: "全部", periods: null }
      ],
      default: "5年",
      source: "Wind · 万得全A(881001.WI) 市净率 PB(LF)",
      channel: "Wind WSD"
    },

    /* ---------------------------------------------------------------- 图 12 */
    {
      id: 12,
      page: "sentiment",
      group: "风险溢价",
      title: "股权风险溢价（EP − 10Y 国债）",
      subtitle: "日度 · 全A 盈利收益率 减 10年期国债收益率",
      unit: "%",
      digits: 2,
      axisType: "time",
      dataKey: "sent_erp",
      modeToggle: true,
      ranges: [
        { label: "1年", periods: 250 },
        { label: "3年", periods: 750 },
        { label: "5年", periods: 1250 },
        { label: "全部", periods: null }
      ],
      default: "5年",
      note: "数值越高 = 股票越便宜；分位已反转（分位越低 = 情绪越冷）",
      source: "Wind · 万得全A 市盈率 TTM 与中债 10 年期国债收益率(S0059749)",
      channel: "Wind WSD"
    },

    /* -------------------------------------------- 图 16（经济预测散点图） */
    {
      id: 16,
      page: "forecast",
      order: 16,
      title: "2027 年主要经济指标预测分布",
      subtitle: "2027E · 中位数（菱形连线）与 12 家机构预测散点，预测时间2026/11",
      unit: "%",
      forecastChart: true,
      fixedLatest: "2026/11",
      note: "中位数取 Excel 原表 D 列（未现场重算）；仅展示指定的 10 项年度指标",
      source: "经济预测.xlsx（sheet 2027E）· 12 家机构预测",
      channel: "静态快照"
    },

    /* -------------------------------------------- 图 17（经济预测明细表） */
    {
      id: 17,
      page: "forecast",
      order: 17,
      title: "机构预测明细",
      subtitle: "2027E · 中位数 + 12 家机构，覆盖 Excel 全部预测项（单位随指标）",
      forecastTable: true,
      fixedLatest: "2026/11",
      note: "中位数为原表原值；数值正红负绿，可按列横向滚动",
      source: "经济预测.xlsx（sheet 2027E）",
      channel: "静态快照"
    },

    /* ---------------------------------------------------- 出口看板 */
    {
      id: 18, page: "export", order: 18, title: "产品 × 国别",
      subtitle: "交叉矩阵 · 各产品分国别出口同比（%），总出口行列置前，可切换月份与当月/累计口径",
      exportMatrix: true, span2: true,
      source: "海关总署 / 出口国家产品交叉数据库（2611）",
      channel: "DuckDB 派生",
      note: "当月=当月出口额/上年同月-1；累计=年初至当月累计出口额/上年同期累计-1；总出口行/列为全口径合计；冷蓝=下降，暖红=增长"
    },
    {
      id: 19, page: "export", order: 19, title: "分产品",
      subtitle: "月度 · 各产品出口当月同比、同比拉动与占比（最新月占比 / 上月占比 / 变化），可切换月份",
      exportProductTable: true, rowKey: "export19",
      source: "海关总署 / 出口国家产品交叉数据库（2611）",
      channel: "DuckDB 派生",
      note: "同比=当月出口额/上年同月-1；同比拉动=(当月-上年同月)/上年同月总出口；" +
        "占比=产品当月出口额/总出口；变化为当月较上月差值（百分点）；红底=提升，蓝底=回落"
    },
    {
      id: "19B", page: "export", order: 19.5, title: "分产品拉动瀑布",
      subtitle: "月度 · 各产品对出口同比的拉动（pp）逐项累加，可切换月份与当月/累计口径",
      exportPullWaterfall: true, rowKey: "export19",
      source: "海关总署 / 出口国家产品交叉数据库（2611）",
      channel: "DuckDB 派生",
      note: "红色=正拉动，蓝色=负拉动；排序按所选口径拉动降序；总出口行为对应出口同比；累计口径按年初至当月累计金额计算"
    },
    {
      id: "19C", page: "export", order: 19.8, title: "分产品 · 分国别",
      subtitle: "月度 · 选择产品后按 17 地区分解其出口：左侧当月表、右侧累计表（同比 / 拉动 / 占比）",
      exportProductCountryTable: true, span2: true,
      source: "海关总署 / 出口国家产品交叉数据库（2611）",
      channel: "DuckDB 派生",
      note: "所选产品在各地区的同比/拉动/占比；拉动=地区增量/该产品上年同期总出口，占比=地区金额/该产品总出口；" +
        "累计表按年初至当月金额求和；变化为当月较上月差值（百分点）"
    },
    {
      id: 20, page: "export", order: 20, title: "分国别",
      subtitle: "月度 · 17 地区 + 总出口，左侧当月表、右侧累计表（同比 / 拉动 / 占比），可切换月份",
      exportCountryTable: true, span2: true,
      source: "海关总署 / 出口国家产品交叉数据库（2611）",
      channel: "DuckDB 派生",
      note: "当月表按单月出口金额计算，累计表按年初至当月累计金额计算；" +
        "拉动=地区增量/上年同期总出口；占比=地区金额/总出口；变化为当月较上月差值（百分点）"
    },
    {
      id: "20B", page: "export", order: 20.5, title: "分国别 · 分产品",
      subtitle: "月度 · 选择国别后按 38 个产品分解其出口：左侧当月表、右侧累计表（同比 / 拉动 / 占比）",
      exportCountryProductTable: true, span2: true,
      source: "海关总署 / 出口国家产品交叉数据库（2611）",
      channel: "DuckDB 派生",
      note: "所选国别下各产品的同比/拉动/占比；拉动=产品增量/该地区上年同期总出口，" +
        "占比=产品金额/该地区总出口；累计表按年初至当月金额求和；变化为当月较上月差值（百分点）"
    },
    {
      id: 21, page: "export", order: 21, title: "全球出口增速地图",
      subtitle: "月度 · 85 国/地区出口同比热力地图（按 17 个地区分组着色），可切换月份与当月/累计口径",
      exportMap: true, span2: true,
      source: "海关总署 / 出口国家产品交叉数据库（2611）",
      channel: "DuckDB 派生",
      note: "按 17 个地区分组出口同比着色（冷蓝=下降，暖红=增长），同一分组内国家同色；" +
        "地图含 84 个国家/地区（说明表 85 国口径，塞浦路斯同属欧盟与中东17国，归入欧盟）；" +
        "中国台湾、中国香港在底图中并入中国区域，其数值以标签单列"
    },

    /* ---------------------------------------------------- 中国通胀（page: inflation） */
    {
      id: 22, page: "inflation", order: 22, title: "CPI 分项当月环比",
      subtitle: "月度 · 41 个 CPI 分项当月环比，可切换月份",
      cpiTable: true, rowKey: "cpi22",
      source: "国家统计局 / Wind EDB（44 个环比代码）",
      channel: "WindPy EDB",
      note: "41 项 = CPI、核心CPI、食品/非食品、消费品/服务 + 八大类及细项（不含猪肉/牛肉/羊肉细分项）；" +
        "红=环比上涨、蓝=环比下跌，底色越深幅度越大；月份可选 2001-01 起（核心CPI 2013-01、食品烟酒及在外餐饮/其他用品及服务 2016-01 起有值）"
    },
    {
      id: 23, page: "inflation", order: 23, title: "CPI 分项环比 vs 过去10年同期",
      subtitle: "月度 · 黑色竖杠=当月环比，圆点=过去 10 年同月环比（看季节性位置）",
      cpiSeason: true, rowKey: "cpi22",
      source: "国家统计局 / Wind EDB（44 个环比代码）",
      channel: "WindPy EDB",
      note: "黑色竖杠=所选月当月环比，圆点=过去 10 年同一月份的环比值；" +
        "圆点分布在竖杠两侧表示当月值高于/低于往年同期；悬停可看各年同期数值、区间与均值；" +
        "横轴按 96 分位对称取幅，超范围的同期值以边缘三角折叠显示；与左表共用月份"
    },
    {
      id: 24, page: "inflation", order: 24, title: "CPI 分项同比：当月 / 上月 / 变化",
      subtitle: "月度 · 41 个 CPI 分项同比（当月、上月及变化），可切换月份",
      cpiYoyTable: true, rowKey: "cpi24",
      source: "国家统计局 / Wind EDB（44 个同比代码）",
      channel: "WindPy EDB",
      note: "41 项同左表口径；当月/上月两列共用同一红蓝热力色阶（红=同比上涨、蓝=同比下跌），" +
        "变化=当月同比−上月同比（以数据条表示，正红负蓝）；与第一行表格共用所选月份"
    },
    {
      id: 25, page: "inflation", order: 25, title: "CPI 分项同比走势",
      subtitle: "月度 · 单选分项查看同比历史（自该项有数据首月起，可拖动缩放）",
      cpiYoyHistory: true, rowKey: "cpi24",
      source: "国家统计局 / Wind EDB（44 个同比代码）",
      channel: "WindPy EDB",
      note: "下拉可按「总量与主要分类 / 八大类」切换分项；曲线为该分项当月同比历史，" +
        "虚线为 0 轴；核心CPI 自 2013-01、食品烟酒及在外餐饮/其他用品及服务自 2016-01 起有数据"
    },
    {
      id: 26, page: "inflation", order: 26, title: "PPI 环比：近 3 个月",
      subtitle: "月度 · 总体 + 36 个主要工业行业当月环比（%）+ 较上月变化（pp），按大类分组",
      ppiTable: true, rowKey: "ppi26",
      source: "国家统计局 / Wind EDB（84 个代码）",
      channel: "WindPy EDB",
      note: "环比均为 %（行业 = Wind「上月=100」指数 - 100，总体 M0049160 直接为 %）；" +
        "36 个主要行业同图 15，按大类分组、最新月在左；" +
        "热力底色=环比（红涨蓝跌），条形=变化(pp)（红右蓝左，封顶 3pp）"
    },
    {
      id: 27, page: "inflation", order: 27, title: "PPI 分行业环比：近两个月",
      subtitle: "月度 · 36 个主要行业竖版环比折线，左侧大类 + 行业名，顺序同图 26",
      ppiLine: true, rowKey: "ppi26",
      source: "国家统计局 / Wind EDB（84 个代码）",
      channel: "WindPy EDB",
      note: "蓝线=上月环比、红线=当月环比；行业按大类与图 26 同序自上而下排列（不含总体），" +
        "悬停显示行业全称、所属大类、两个月数值及变化（pp）；行业环比 = Wind「上月=100」指数 - 100"
    },
    {
      id: 28, page: "inflation", order: 28, title: "PPI 同比：当月 / 上月 / 变化",
      subtitle: "月度 · 总体 + 36 个主要工业行业同比（%），可切换月份，按大类分组",
      ppiYoyTable: true, rowKey: "ppi28",
      source: "国家统计局 / Wind EDB（84 个代码）",
      channel: "WindPy EDB",
      note: "口径同图 26（总体 + 36 个主要行业，按大类分组）；当月/上月共用红蓝热力色阶（红涨蓝跌），" +
        "变化=当月同比−上月同比，用 0 居中条形图（红右蓝左，封顶 3pp）；月份可选 1996-10 起"
    },
    {
      id: 29, page: "inflation", order: 29, title: "PPI 分项同比走势",
      subtitle: "月度 · 单选总体或主要行业查看同比历史（自该项有数据首月起，可拖动缩放）",
      ppiYoyHistory: true, rowKey: "ppi28",
      source: "国家统计局 / Wind EDB（84 个代码）",
      channel: "WindPy EDB",
      note: "下拉按大类选择总体或 36 个主要行业；红线为该分项当月同比历史，虚线为 0 轴，可拖动缩放；" +
        "部分行业 2002-04 或 2013-08 起有数据"
    },
    {
      id: 30, page: "inflation", order: 30, title: "分行业 PPI 拉动瀑布",
      subtitle: "月度 · 36 个主要行业按大类顺序横排（同图 28），逐项累加至总体 PPI 同比",
      ppiPull: true, span2: true,
      source: "国家统计局 / Wind EDB（PPI 同比 + 工业企业营业收入）",
      channel: "WindPy EDB",
      note: "权重=去年同月累计收入占比；拉动=行业同比×权重(pp)；其他=总体同比−36项合计；1月无收入"
    }
  ]
};
