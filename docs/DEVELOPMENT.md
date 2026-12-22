# 开发与维护

> **当前有效链路（2026-12-22 精简后）**：「刷新看板」= `python scripts/refresh.py`（需 Wind 终端开着），6 步串行：`etl.py` → `build_industry.py` → `build_data.py` → `build_assets.py` → `update_daily.py` → `.probe/smoke.js`。数据底座为 DuckDB 两表架构（`metrics` + `series`），单一信息源为 `data/source/*_codes.json` 与 `metric_catalog.json`；新增/重建数据域用 `import_*.py` + `etl_spec.py` + `create_views.py`。文中涉及的 `quarters.json`、`merge_quarters.py`、`wind_fetch.py`、`sentiment.json` 等旧链路文件已删除，相关章节仅作历史存档，以本提示与 `scripts/refresh.py` 为准。

## 目录结构（当前有效部分）

```
index.html                 页面骨架
assets/css/style.css       样式
assets/js/app.js           渲染引擎（一般不用改）
assets/js/registry.js      ★ 图表注册表：加图、改图只改这里
assets/vendor/echarts.min.js
data/economic-data.js      宏观数据（由脚本生成，勿手改）
data/assets-data.js        大类资产日频数据（由脚本生成，勿手改）
data/sentiment-data.js     A股情绪数据（由脚本生成，勿手改）
data/board.duckdb          ★ DuckDB 数据底座（metrics + series 两表，不进仓库）
scripts/refresh.py         ★ 全站一键刷新（6 步串行，失败即中止）
scripts/etl.py             ★ 元数据驱动的增量取数（WindPy → DuckDB）
scripts/etl_spec.py        从 data/source/*_codes.json 回填 metrics 取数规格
scripts/create_views.py    维护 DBeaver 宽表视图
scripts/build_data.py      生成 economic-data.js（中国/海外宏观）
scripts/build_assets.py    生成 assets-data.js（大类资产日频）
scripts/update_daily.py    A股情绪一键更新（含 sent.* 写回）
```

## 页面结构

| 页面 | 路由 | 当前图表 |
|---|---|---|
| 中国宏观 | `#/cn-macro` | 图 1 中国 GDP 不变价当季同比 |
| 海外宏观 | `#/overseas` | 图 2 美国 GDP 增速与结构 |
| 大类资产 | `#/assets` | 图 3 美国 10 年期国债收益率 |

每张图都有全局唯一编号，编号显示在卡片左上角。

### 布局规则（默认两列）

页面容器 `.page` 是两列网格：**一排两张图，左一张右一张**。新增图不需要写任何布局代码，会自动按顺序填格子。

- 每组（`group`）的卡片数为偶数 → 正好两两成排
- 卡片数为奇数 → **落单的最后一张自动占满整行**（`.span-2`），避免右半留空
- 顶部总览面板 `.overview` 与分组标题 `.group-head` 始终占满整行
- 窗口宽度 ≤900px 时回退为单列（手机 / 窄屏）

这套规则由 `app.js` 的 `renderPages()` 自动判定，不要在 `registry.js` 里手写布局字段。

## 时间轴交互

- 底部滑块：拖动两端缩放、拖中间平移
- 图表内滚轮缩放、按住拖动平移
- 右上角快捷区间（5年 / 10年 / 全部 等），点击即切换

## 数据更新（增量，不重取历史）

脚本为增量模式，日常更新不会重复拉历史，也不会反复消耗 Wind 积分。

**① 日频指标（10Y 美债）—— 零积分**

```bash
python scripts/build_data.py
```

只从本地最后日期往前 10 天拉取（覆盖修订），与旧数据合并去重，通常只拉回十几个点。顺带会自动改写 `index.html` 里数据文件的版本号，确保浏览器刷新即见新数据，不会被缓存挡住。

**② 季度指标（中/美 GDP 及分项）—— 每季一次**

只有新季度公布时才需要动。通过 Wind 取**最近 4 期**（不是全历史），并入存量：

```bash
python scripts/merge_quarters.py --data '[{"period":"2026Q4","cn_gdp_yoy":4.6,"us_gdp_saar":1.8,"us_contrib_pce":1.5,"us_contrib_inv":0.2,"us_contrib_gov":0.1}]'
python scripts/build_data.py
```

脚本会自动去重（同期覆盖）、校验连续性（跳期报错）、校验各序列等长。
`us_contrib_net` 不用填，由残差自动计算。

**③ 校验**（不联网、不写文件）

```bash
python scripts/build_data.py --check
```

**④ 全量重拉**（换数据源、修历史时）

```bash
python scripts/build_data.py --full
```

顶栏右上角显示的是日频数据的最后日期；若超过 7 天未更新会变成橙色并提示"待更新"。

## 加一张新图（三步）

1. **取数**。在 `scripts/build_data.py` 里加一个序列，或在数据源取好后手工追加到 `data/economic-data.js` 的 `series` 中，格式：

```js
"我的指标key": {
  "title": "指标名称", "unit": "%", "freq": "M",
  "source": "数据来源",
  "dates": ["2024-01-31", "2024-02-29"],   // 月度/日度用日期
  "labels": ["2024-01", "2024-02"],         // 季度用标签，可省略
  "values": [1.2, 1.5]
}
```

2. **注册图表**。在 `assets/js/registry.js` 的 `charts` 数组末尾追加：

```js
{
  id: 4,                       // 新编号，递增且不要重复
  page: "cn-macro",            // 放到哪个页面
  title: "中国 CPI 同比",
  subtitle: "月度 · 国家统计局",
  unit: "%",
  axisType: "time",            // 月度、日度用 time；季度用 category
  series: [
    { key: "我的指标key", name: "CPI 同比", type: "line", color: "orange", area: true }
  ],
  ranges: [{ label: "3年", periods: 36 }, { label: "全部", periods: null }],
  default: "3年",
  source: "国家统计局 / Wind"
}
```

3. 刷新页面，侧边栏该页面的图表计数会自动 +1。

可选字段：`axisTickBy: "Q1"`（季度轴按年对齐）、`statKey`（卡片右上角主数值用哪个系列）、`deltaMode: "bp"`（利率变动按 bp 显示）、`note`（底部提示）、`tooltipUnit: false`（多系列单位不统一时不显示单位）。

图表类型：`type: "line"` 或 `"bar"`；多个 `bar` 给相同 `stack` 值即堆叠。

---

## A股情绪板块（page: sentiment）

与前三个板块不同：数据不走 `economic-data.js`，而是独立文件 `data/sentiment-data.js`，因为体量大（约 5000 个交易日 × 8 个序列）。

### 数据链路

```
Wind 终端 Excel 插件（WSD 公式）
  ↓ python scripts/wind_fetch.py run config.json data/source/wind_core.json
data/source/wind_core.json          # 881001.WI 的成交额/换手率/PE/PB/总市值/流通市值
data/source/bond.json               # 中债收益率 1Y/10Y/AA+3Y
  ↓ python scripts/fetch_margin.py
data/source/margin.json             # Wind EDB 两融历史（M0075990/M0075987）
  ↓ python scripts/build_sentiment_source.py
data/source/sentiment.json          # 原料：按交易日对齐后的原始字段
  ↓ python scripts/build_sentiment.py
data/sentiment-data.js              # 成品：8 个衍生指标 + 分位 + 汇总
```

也可以绕过 Wind，直接把手工整理的底表导入：

```bash
python scripts/import_sentiment.py --file <csv/xlsx>
```

取数通道可用性、代码与字段清单见 `docs/DATA-SOURCES.md`。

### 原料字段

`data/source/sentiment.json` 的 `raw` 下支持这些字段（缺哪个，对应指标自动留空）：

| 字段 | 含义 | 单位 |
|---|---|---|
| `amount` | A股成交额 | 元 |
| `mktcap_total` / `mktcap_float` | A股总市值（`mkt_cap_ard`）/ 流通市值（`mkt_cap_ashare`） | 元 |
| `turnover` | 换手率（Wind EDB `Y0136582`） | % |
| `adv` / `dec` | 上涨家数 / 下跌家数 | 家 |
| `pe` / `pb` | 全A 市盈率 TTM / 市净率 | 倍 |
| `y10` | 10 年期国债收益率 | % |
| `margin_buy` / `margin_bal` | 融资买入额 / 融资余额 | 元 |

### 8 个指标与口径

| key | 指标 | 维度 | 算法 |
|---|---|---|---|
| `sent_amt_cap` | 成交额 / 流通市值 | 量 | amount ÷ mktcap_float（%）；流通市值缺失时用 mktcap_total 兜底 |
| `sent_turnover` | 换手率 | 量 | 直接取 Wind EDB `Y0136582`；缺失留空，不再用 amount÷mktcap_float 兜底（口径不同） |
| `sent_advance` | 上涨家数占比 | 价 | adv ÷ (adv + dec)　**数据待补** |
| `sent_mbuy` | 融资买入 / 成交额 | 资金 | margin_buy ÷ amount |
| `sent_mbal` | 融资余额 / 流通市值 | 资金 | Wind 融资余额(`M0075990`) ÷ Wind 流通市值(`mkt_cap_ashare`) 自算 |
| `sent_pe` | 全A 市盈率 TTM | 估值 | 直接取 |
| `sent_pb` | 全A 市净率 | 估值 | 直接取 |
| `sent_erp` | EP − 10Y 国债 | 风险溢价 | 100 ÷ pe − y10 |

### 分位与情绪温度

- 每个指标输出两条数组：`values`（原值）与 `pctl`（**全历史分位**，自数据起点扩展窗口，0–100）
- 顶部总览的「情绪温度」= 8 个指标分位的算术均值
- **ERP 做方向反转**：ERP 高代表便宜、情绪低，因此汇总时用 `100 − pctl`。该反转在 `build_sentiment.py` 的 `SPECS` 里由 `invert=True` 控制

### 加一个情绪指标

1. 在 `build_sentiment.py` 的 `SPECS` 里加一行 `(key, 名称, 单位, 维度, 小数位, 是否反向)`
2. 在 `values` 字典里算出该指标序列
3. 在 `import_sentiment.py` 的 `ALIASES` 里登记底表列名（如果来自新字段）
4. 在 `registry.js` 里加一张图，给 `dataKey: "新key"` 和 `modeToggle: true`
5. 依次跑 `import_sentiment.py` → `build_sentiment.py`

### 注意

`build_sentiment.py --demo` 会用随机序列生成占位数据，并在 `meta.demo = true`；页面上会出现红色「示例数据」角标。**正式上线前必须用真实底表重建**，不能把 demo 数据推上去。

当前线上为真实数据（2005-01-04 起 5314 个交易日）。8 个指标中 7 个有真实序列，`sent_advance`（上涨家数占比）因缺日频历史源暂为空，页面上标注「数据待补」。

---

## 统一 ETL（2026-11-27 起，日常取数入口）

DuckDB 两表架构：`metrics`（指标元数据 + 取数规格）、`series`（观测值）。所有数据库取数统一走元数据驱动的 `scripts/etl.py`，旧的 `db_update.py` / `fetch_*.py` 已标记 deprecated（仅历史参考）。

### 常用命令

```bash
python scripts/etl.py                          # 增量更新全部（日常）
python scripts/etl.py --full                   # 全量校准（季度，拿历史修订）
python scripts/etl.py --metric wind.*,bond.y10 # 指定指标（前缀通配）
python scripts/etl.py --channel w.edb          # 按通道
python scripts/etl.py --dry-run                # 只看取数计划，不连 Wind、不写库
python scripts/etl.py --end 2026-11-25         # 指定截止日
```

### 加一个新指标（数据库链路）

1. 在 `data/source/metric_catalog.json`（核心）或对应 codes json（行业/申万）加一行，**填好取数规格**：
   - `channel`: `w.wsd` / `w.edb` / `derive`
   - `code`: wsd=`资产代码.字段名`（如 `881001.WI.amt`）；edb=`指标代码`（如 `M0017126`）
2. 跑 `python scripts/etl_spec.py` 回填规格到 DB（加新指标时必须重跑）
   - CPI 例外：88 个指标由 `data/source/cpi_codes.json` 定义，跑 `python scripts/import_cpi.py` 注册元数据+规格（`etl_spec.py` 也会读该文件，重跑不会丢）
   - PPI 例外：84 个指标（总体 + 41 行业 × 同比/环比）由 `data/source/ppi_codes.json` 定义，跑 `python scripts/import_ppi.py` 注册元数据+规格
   - 工业企业收入例外：42 个指标由 `data/source/industry_rev_codes.json` 定义，跑 `python scripts/import_industry_rev.py` 注册元数据+规格
   - 月度中国经济例外：26 个唯一代码（3 已有 + 23 新增 `cn.*`）由 `data/source/china_macro_codes.json` 定义，跑 `python scripts/import_china_macro.py` 注册元数据+规格并从《Wind数据源/中国经济.xlsx》入库（`etl_spec.py` 也会读该文件回填新增 23 项）
3. 跑 `python scripts/etl.py --metric 新指标` 取数
4. 在 `scripts/create_views.py` 的 `build_views()` 里加对应宽表视图（如果有新板块）
5. 在 `scripts/build_data.py` 里加序列，跑它生成前端 js

### WindPy 批量实测结论（勿再试错）

- `w.edb` 多代码逗号分隔 ✅，混频短序列填 nan（跳过即可）
- `w.wsd` **单代码多字段** ✅（一次返回 Fields × Times）
- `w.wsd` **多代码多字段** ❌（ErrorCode -40522018）——必须按字段分组做多代码单字段
- ETL 已按此分组；wsd 每批 60 个代码

### 取数规格的量纲换算（scale / val_offset）

`metrics` 取数规格含两个换算字段，`etl.py` 写值统一按 `value = 原始值 × scale + val_offset`：

- `scale`：乘法系数（默认 1），如两融 EDB 亿元 → 元 `1e8`。
- `val_offset`：加法平移（默认 0），如 PPI 分行业环比 Wind 返回「上月=100」指数，设 `-100` 入库即为环比百分比（`value = 指数 - 100`，offset 非零时四舍五入 4 位）；PPI 总体环比 M0049160 本身是 %，`val_offset=0`（`ppi_codes.json` 用 `mom_offset` 按项指定）。增量与全量都会自动换算，不需在脚本里手改数。
- 注意 `offset` 是 DuckDB 保留字，列名用 `val_offset`；`etl_spec.py` 的 `build_specs()` 字典键仍叫 `offset`。

### 护栏

- `ma60` 衍生指标只在 sw2 全量齐备时重算；最新日有效行业 < 80% 时拒绝（避免部分更新把占比算成 0/1）
- `industry.oil_proc.yoy`（石油加工）Wind 官方 2025-05 停更，ETL 自动把它单独分桶，不拖累整批起点
- `margin.ltsz` / `margin.rzyezb` 是旧东财遗留（channel=manual），ETL 跳过

---

## 中国通胀看板（图 22–29，2026-12-21/22）

- 数据链路：`cpi_codes.json` / `ppi_codes.json` → `import_cpi.py` / `import_ppi.py` 注册 → `etl.py` 取数入库 → `build_data.py` 的 `cpi_table()` / `ppi_table()` / `ppi_yoy_table()` 生成 `economic-data.js` 的 `cpi_table` / `ppi_table` / `ppi_yoy_table` → `app.js` 渲染。
- 图 22（CPI 当月环比表，可切换月份，41 项）、图 23（CPI 分项环比 vs 过去 10 年同期）、图 24（CPI 同比当月/上月/变化，与图 22 共用月份）、图 25（CPI 单分项同比历史，下拉选 41 项）共用 `CPI_TABLE`；`CPI_MONTH` 管联动。
- 图 26（PPI 环比近 3 个月热力表，37 行 = 总体 + 36 个主要行业；**最左为大类合并列**（上游原料 / 中游材料 / 中游设备 / 下游消费 / 公用事业，rowspan 合并，总体行为「—」），行业按大类分组顺序排（`build_data.py` 的 `PPI_GROUPS`）；**最新月在左**、历史月向右，指标列后首列为「变化(pp)」= 当月环比 − 上月环比，按表格规范用 0 居中条形图（红向右/蓝向左，满幅 = |变化| 92 分位封顶 3pp））、图 27（PPI 分行业环比竖版折线，36 个主要行业与图 26 同序自上而下，左侧大类列 + 行业名列，蓝线=上月、红线=当月）共用 `PPI_TABLE`；PPI 环比已统一为百分比（行业 = 上月=100 指数 - 100，总体 M0049160 本身即 %，由 `metrics.val_offset` 控制），前端不再做换算。
- 图 28（PPI 同比：当月/上月/变化，参照图 24，月份下拉 1996-10 起 362 期，大类合并列 + 总体 + 36 个主要行业，当月/上月共用红蓝热力色阶，变化用 0 居中条形图）、图 29（PPI 分项同比走势，参照图 25，下拉按大类选总体或 36 个主要行业，红线 + 面积 + dataZoom，自该项有数据首月起）共用 `ppi_yoy_table()` 生成的 `PPI_YOY_TABLE`（`ppi.*.yoy`，362 期 × 37 行）；`buildYoyHistoryOption()` 由图 25/29 共用。
- 图 30（分行业 PPI 拉动瀑布）：竖向瀑布（`buildPpiPullCard` / `buildPpiPullOption`，复用 `.wf-card` / `.wf-chart`，`span2: true` 独占整行）；数据由 `ppi_pull_table()` 生成。每月权重 = DB 中去年同期（目标月 − 12 个月）分行业累计营业收入 / 同期整体累计营业收入（`industry.rev.*`），拉动 = 当月行业 PPI 同比 × 权重（pp）；36 个主要行业按**图 28 的大类顺序与组内顺序**横排在 x 轴（行业短名旋转 60°，下方第二 x 轴按组居中显示大类标签），逐项累加（红正蓝负、虚线连接累计路径、柱端标 pp 值、|拉动|<0.03 不标）；末尾「其他」= 总体 PPI 同比 − 36 项拉动合计（橙色残差项），再接「总体同比」实际柱；月份下拉 2018-02 起 98 期（收入 1 月无发布故不含 1 月），悬停显示行业全称、大类、同比、收入占比、拉动与累计。
- 布局：图 22/23、图 24/25、图 26/27、图 28/29 四行两等分（`rowKey` cpi22 / cpi24 / ppi26 / ppi28，`card-row-cpi`），图 30 整行；图 26/28 大类列宽 54px、指标列宽 236px（最长 20 字行业全名不截断）；图 27 图表高 698px（custom 系列绘制左侧大类与行业分隔线）、图 29 图表高 697px，均与左表等高、脚注齐平。

---

## 表格视觉规范（2026-12-22，用户定，以后默认）

- **默认紧凑行距**：所有看板表格（`.em-table` / `.ep-table` / `.ind-ep-table`）数据行统一 `line-height:14.3px` + 上下各 1px padding + 1px 底边线 = **17.3px 行高**（参照图 26，style.css 末尾全局规则）；合并的大类单元格（`.it-group` / `.ppi-grp`）保留自身内边距与竖排居中。图 24/28 均按此行距；同排图表高按左表调整使两卡等高、脚注齐平（图 25=764px、图 27=698px、图 29=697px）。
- 表格里**普通数据列用热力底色**（红涨蓝跌、全表共用色阶、正负各按 92 分位封顶、深色反白字）；**变化/差值列不用热力，改用 0 居中数据条**（参考图 24 `chgCell`：`td.ep-chg` + `.ep-bar-pos/.ep-bar-neg`，宽 = |d|/cap×50%，`cap = max(0.2, min(3, |d| 92 分位))`，`.ep-bar-txt` 浮于条上，tooltip 标 pp）。
- 已落地：图 24（CPI 同比变化列）、图 26（PPI 环比「变化(pp)」列）；以后新增热力表的变化列一律用条形图。
- 大类分组协同（2026-12-22）：图 15「工业企业利润」明细表、图 26「PPI 环比」表、图 27「PPI 分行业环比」竖版图三处的 36 个行业，统一复用 `build_data.py` 的 `PPI_GROUPS` 大类分组与顺序（上游原料 / 中游材料 / 中游设备 / 下游消费 / 公用事业），统一按 `industry_codes.json` 的 `hideInTable` 排除 5 个小类（开采辅助、其他采矿、设备修理、废弃资源、其他制造）；DB 与宽表视图始终保留全部 41 行业。

---

## A股情绪已迁入 DuckDB（2026-11-27 起）

情绪数据不再走 `sentiment.json` 中间文件，**原始与派生全部落在 DuckDB**：

- 原始：`wind.*`（成交/换手/PE/PB/市值/收盘）、`bond.y10`、`margin.rzye`、`margin.rzmre`、`active.net_active_buy`、`ma60.pct`
- 派生：`sent.*` 共 19 个指标 = 9 个指标值 + 9 个分位（`sent.pctl.*`）+ 情绪温度（`sent.temp`），5319 点/条
- DBeaver 视图：`v_sentiment`（日期 + 9 指标值 + 温度 + 9 分位，一行一天）

### 更新命令（保持独立触发）

```bash
python scripts/update_daily.py     # 只有用户说「更新情绪指数/A股情绪」才跑
```

内部三步：① `etl.py --metric wind.*,bond.*,margin.*,active.*,sw2.*` 更新原始 →
② `etl.py --channel derive` 重算 ma60 → ③ `build_sentiment.py` 从 DB 读原始、算指标/分位、写回 `sent.*`、生成 `sentiment-data.js`。

日常 `python scripts/etl.py` **不带情绪**：`sent.*` 的 `fetch_channel='sent'`，ETL 明确跳过（不会去 Wind 取它们，也不会被 ma60 的 derive 重算误伤）。

### 一致性保证

- `build_sentiment.py` 写库是全量覆盖：先 `DELETE FROM series WHERE metric LIKE 'sent.%'` 再 upsert，因为分位是扩展窗口，历史每一天都会随新数据重算。
- 前端 `sentiment-data.js` 与 DB `sent.*` 同源同次生成，逐点比对一致。
- 旧链路 `build_sentiment_source.py` / `import_sentiment.py` / `sentiment.json` 已 deprecated，仅作历史参考；`build_sentiment.py --json` 可临时兼容从 json 读（仍写库）。

---

## 刷新看板统一入口（2026-11-27 起，用户说「刷新看板」时跑）

```bash
python scripts/refresh.py
```

一条命令完成 6 步（任一步失败即中止）：
1. `etl.py` —— 先看 DB 各指标最后日期，再增量补全到当天（含美债 `us10y.yield`）
2. `build_industry.py` —— DB `industry.*` → 工业利润中间 json
3. `build_data.py` —— DB `gdp.*/pmi.*` → `economic-data.js`
4. `build_assets.py` —— DB `us10y.yield` → `assets-data.js`
5. `update_daily.py` —— 情绪三步（已纳入刷新链路，取代原「仅说更新情绪指数才跑」的独立约定）
6. `node .probe/smoke.js` —— 冒烟测试

最后打印各板块 DB 最新日期一览。前置：Wind 终端开着。

单独说「更新情绪指数 / A股情绪」仍可只跑 `update_daily.py`。

## 10Y 美债换源 + 入库（2026-11-27 起）

- 原走东方财富 HTTP 直接写 `assets-data.js`，现改走 Wind EDB `G0000891`（美国财政部口径，%），入 DB `us10y.yield`，domain=海外利率，全量起点 2010-01-01。
- `build_assets.py` 改为从 DB 读（`--check` 校验，`--full` 保留兼容但取数走 `etl.py --full --metric us10y.yield`）。
- 换源验证：与东财 4221 个共同日期逐点差异 0；Wind 多 3 个最新交易日（11-23~25）。
- 前端 `registry.js` 来源标注同步改为「美国财政部（Wind EDB 转引）/ Wind EDB」。
- DBeaver 新增视图 `v_us10y`（共 15 个视图）。
