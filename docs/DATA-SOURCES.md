# 数据来源与取数通道

> **当前有效链路（2026-12-22 精简后）**：全部取数统一走 WindPy（`w.edb` / `w.wsd`）→ `python scripts/etl.py` → DuckDB `data/board.duckdb` → `python scripts/refresh.py` 重建前端 JS。东财 HTTP、Wind Excel 插件公式、`wind_fetch.py` 及旧 `fetch_*.py` 已退出链路并清理。下文旧通道记录仅作历史参考。

## 1. 三条取数通道（2026-11-23 实测，历史记录）

| 通道 | 状态 | 可取内容 | 备注 |
|---|---|---|---|
| Wind 终端 Excel 插件（WSD） | ✅ 可用 | 行情、估值、市值、成交额、换手率、中债收益率 | `scripts/wind_fetch.py`，需 Wind 终端登录并开着 |
| Wind Python 接口（WindPy） | ✅ 可用 | EDB 宏观指标（`w.edb()`）、行情 | 需先跑终端「量化接口修复工具」配好 Python 接口，否则 `w.start()` 返回 -2 |
| Wind Excel 插件（EDB 公式） | ❌ 不可用 | — | 程序写 `=EDB()` 返回 `#VALUE!`（走批注协议）；宏观数据改用 WindPy `w.edb()` |

东财公开接口（`datacenter-web.eastmoney.com`）目前仅用于 10Y 美债；两融历史已于 2026-11-25 从东财切换到 WindPy EDB。

## 2. Wind Excel 插件用法

前提：Wind 金融终端已登录并保持运行（Excel 的 WDF.Addin 加载项开机加载，见注册表 `HKLM\SOFTWARE\Microsoft\Office\Excel\Addins\WDF.Addin`）。

```bash
# 权限探测（短区间，看哪些代码/字段能取）
python scripts/wind_fetch.py probe

# 按配置批量取数，输出 JSON
python scripts/wind_fetch.py run config.json out.json
```

配置文件格式：

```json
{
  "wait": 300,
  "jobs": [
    {"label": "amount", "func": "WSD", "code": "881001.WI", "field": "amt",
     "start": "2005-01-01", "end": "2026-11-21"}
  ]
}
```

要点（都是踩过的坑）：

- 每个序列必须**独占一段行区间**（脚本按日期跨度预留，默认 400 行以上）。动态数组向下方溢出，行挨着行会互相阻挡，结果是 `#VALUE!`。
- 一个工作簿、一张表、多个公式，比多张表并发稳定；多表并发时 EDB 会整体挂住。
- `EDB(code, start, end, options)` 第 4 个参数不能传空串，否则 `#VALUE!`（即使传 `"unit=1"` 也一样，本机 EDB 无权限）。
- 宏观 EDB 数据改用 WindPy `w.edb(code, begin, end, "Fill=Previous")`，比 Excel EDB 公式可靠得多，G/M/S 代码都能取。
- 中债收益率曲线的 Wind 代码**不带后缀**：`S0059749`（10Y）、`S0059744`（1Y）、`S0059724`（AA+ 3 年中票）。加 `.IB` / `.WI` 反而取不到。
- 一次会话取 5 个 5000 点级别的序列约 5 分钟，主要是 Excel 端计算耗时。

## 3. 各指标数据来源

### 大类资产 / 宏观
- 中国 GDP、美国 GDP 及分项：Wind EDB（`M0039354`、`G0000002`、`G0001773`、`G0001777`、`G0001784`、`G0001791`）
- 10Y 美债：东方财富公开数据（美国财政部口径），2010 年起
- 中债收益率（1Y / 10Y / AA+ 3Y）：Wind WSD `S0059744` / `S0059749` / `S0059724`，2005 年起
- 美国净出口拉动：Wind EDB `G0001784` 官方值（2026-11-23 起替换残差估算）

### 中国通胀 CPI（domain `中国通胀`，2026-12-21 接入）

- 44 项（CPI、核心CPI、食品/非食品、消费品/服务 + 八大类及细项，含猪肉/牛肉/羊肉）×（当月同比、当月环比）= 88 条序列，全部 Wind EDB。
- 代码单一信息源：`data/source/cpi_codes.json`（由用户提供的《中国_CPI_当月同比.xlsx》《中国_CPI_环比.xlsx》核对生成，44 项两份表逐项匹配）。
- 落库：`metrics` 指标名 `cpi.<key>.yoy` / `cpi.<key>.mom`（如 `cpi.total.yoy`=M0000612、`cpi.total.mom`=M0000705、`cpi.food_tobacco.meat.pork.yoy`=M0044542），`fetch_channel=w.edb`、`overlap=1m`、`full_start` 取各序列起点（1987-01 起）。
- 取数：`python scripts/import_cpi.py`（仅注册元数据/规格）→ `python scripts/etl.py --metric "cpi.*" --full`（首次全量）；日常 `python scripts/refresh.py` 或 `etl.py --metric "cpi.*"` 增量（88 代码一次批量，约 1 秒）。
- 宽表视图：`中国CPI同比` / `中国CPI环比`（date × 44 项，由 `create_views.py` 生成）。
- 核对：2026-12-21 全量落库 22,705 个观测，与两份 Excel 逐点比对 0 差异；2026-11 值与用户截图一致（CPI -0.2 / 0.6，食品 -0.6 / -3.7，鲜菜 -1.6 / -23.6，旅游 -3.7 / 5.1 等）。

### 中国 PPI（总体 + 分行业，domain `中国通胀`，2026-12-22 接入）

- 总体 + 41 个工业行业 ×（当月同比 `%`、当月环比 `%`）= 84 条序列，全部 Wind EDB；代码单一信息源 `data/source/ppi_codes.json`（由用户提供的《中国PPI.xlsx》分行业、《中国PPI2.xlsx》总体生成）。
- 落库：`ppi.<key>.yoy` / `ppi.<key>.mom`，key=`total` 为总体（`ppi.total.yoy`=M0001227 同比 1996-10 起、`ppi.total.mom`=M0049160 环比 2002-01 起），行业如 `ppi.coal.yoy`=M0001314、`ppi.coal.mom`=M0096756；`fetch_channel=w.edb`、`overlap=1m`、`full_start` 取各序列起点（行业同比最早 1996-10，环比 2013-08 起，部分行业 2020-01 起）；两类单位均为 `%`。
- 环比口径（2026-12-22 起）：41 个行业 Wind 返回「上月=100」指数（99.6 表示环比 -0.4%），取数规格 `val_offset=-100` 由 `etl.py` 换算为环比 %（指数 - 100）；**总体环比 M0049160 的 Wind 数据本身已是 %**，item 里 `mom_offset=0` 不平移。写值统一 `value = 原始值 × scale + val_offset`（offset 非零保留 4 位），日常增量/全量自动换算；存量行业旧数据已一次性减 100（`import_ppi.py` 按 `unit='上月=100'` 判断，幂等）。
- 「开采专业及辅助性活动」两项代码不同：同比用 Wind「开采辅助活动」`Y4322764`（2014-01 起），环比用 `H4812613`（2020-01 起），共用 key `mining_aux`。
- 取数：`python scripts/import_ppi.py`（注册元数据/规格）→ `python scripts/etl.py --metric "ppi.*" --full`；日常 `refresh.py` 或 `etl.py --metric "ppi.*"` 增量（84 代码约 0.6 秒）。
- 宽表视图：`中国PPI同比` / `中国PPI环比`（date × 42 列 = 总体 + 41 行业，均为 %）。
- 前端图表（2026-12-22）：`build_data.py` 的 `ppi_table()` 取 `ppi.*.mom`（已 -100 换算）生成 `economic-data.js` 的 `ppi_table`（截至最新月的近 3 个自然月 × 37 行 = 总体 + 36 个主要行业，1 位小数；按 `industry_codes.json` 的 `hideInTable` 略去 5 个小类，行按 `PPI_GROUPS` 大类顺序排：上游原料 5 → 中游材料 8 → 中游设备 8 → 下游消费 12 → 公用事业 3，总体在最前，每行带 `group` 字段）；图 26「PPI 环比：近 3 个月」热力表（最左为大类合并列，最新月在最左，指标后为「变化(pp)」条形列）、图 27「PPI 分行业环比：近两个月」竖版折线（左侧大类 + 行业名，36 行业与图 26 同序，蓝线=上月、红线=当月）共用该表。
- 同比图表（2026-12-22）：`build_data.py` 的 `ppi_yoy_table()` 取 `ppi.*.yoy` 生成 `economic-data.js` 的 `ppi_yoy_table`（1996-10 起 362 个月 × 37 行，口径与 `ppi_table()` 一致，早期未发布行业留空）；图 28「PPI 同比：当月 / 上月 / 变化」（参照图 24，月份下拉、热力底色 + 变化条形）与图 29「PPI 分项同比走势」（参照图 25，下拉按大类选总体或 36 行业，红线 + 拖动缩放）共用该表。
- 拉动分解（2026-12-22）：`build_data.py` 的 `ppi_pull_table()` 结合 `ppi.*.yoy` 与 `industry.rev.*` 生成 `economic-data.js` 的 `ppi_pull_table`（2018-02 起 98 个月 × 36 个主要行业，收入 1 月无发布故不含 1 月）。每月权重 = 去年同期（目标月 − 12 月）分行业累计营业收入 / 同期整体累计营业收入；拉动 = 行业 PPI 同比 × 权重（pp）；同时输出 `total_yoy` 与 `sum_pull` 供图 30「分行业 PPI 拉动瀑布」计算「其他」残差（= 总体同比 − 36 项合计；2026-11 试算：36 项合计 +5.07 pp、其他 +0.23 pp、总体 PPI 同比 +5.3%）。
- 核对：2026-12-22 全量 18,699 个行业观测，与 Excel 逐点比对 0 差异；总体新增 `ppi.total.yoy` 362 点、`ppi.total.mom` 299 点，与《中国PPI2.xlsx》逐点 0 差异（最新 2026-11：同比 5.3%、环比 -0.3%）；环比 % 口径下 5,641 个行业观测 = 原指数 - 100，全量重跑逐点 0 差异（如煤炭开采 2026-11 环比 -0.4%）。

### 工业企业营业收入（domain `工业利润`，2026-12-22 接入）

- 总量 + 41 个工业行业的「营业收入:累计值」（亿元，月度累计，每年 1 月不单独发布）= 42 条序列，Wind EDB；代码单一信息源 `data/source/industry_rev_codes.json`（由用户提供的《中国工业企业收入.xlsx》生成）。
- 落库：`industry.rev.total` / `industry.rev.<key>`（如 `industry.rev.total`=M5767811、`industry.rev.coal`=M5767838），`fetch_channel=w.edb`、`overlap=1m`、`full_start=2017-02-01`、单位亿元。
- 行业 key 与工业利润 `industry_codes.json` 复用同一套（`coal`、`oil`、`steel` …），便于与利润、利润率对照。
- 取数：`python scripts/import_industry_rev.py`（注册元数据/规格）→ `python scripts/etl.py --metric "industry.rev.*" --full`；日常 `refresh.py` 或 `etl.py --metric "industry.rev.*"` 增量（42 代码约 0.2 秒）。
- 宽表视图：`中国工业企业收入`（date × 42 列）。
- 核对：2026-12-22 全量 4,536 个观测，与 Excel 逐点比对 0 差异；最新 2026-10。

### 月度中国经济指标（domain `中国宏观`，2026-12-22 接入）

- 来源：Wind 导出《Wind数据源/中国经济.xlsx》（2026-12-22 更新，27 行 / 26 个唯一 Wind 代码，`S0029658` 重复两行数值一致），涵盖工业增加值、服务业生产指数、社零、固投（总/基建/制造）、房地产投资与商品房销售面积、进出口、工业企业营收/利润/存货、社融与存贷款、M1/M2、一般公共预算与政府性基金收支。
- 代码单一信息源 `data/source/china_macro_codes.json`：**3 项已在 DB**（`M0000612` CPI 同比 → `cpi.total.yoy`、`M0001227` PPI 同比 → `ppi.total.yoy`、`M0000557` 工业利润累计同比 → `industry.total.yoy`，逐点核对 0 差异）；**23 项新增**注册为 `cn.<key>`（如 `cn.retail_yoy`、`cn.m1_yoy`、`cn.tsf_flow`）。
- 落库规格：`fetch_channel=w.edb`、`source_code`=Wind 代码、`overlap=1m`、`full_start`=各指标发布起点、`scale=1`、`val_offset=0`；`db.py` 前缀推断 `cn.* → 中国宏观`，`etl_spec.py` 亦读 `china_macro_codes.json` 回填。
- 入库：`python scripts/import_china_macro.py`（幂等，写入 Excel 2026-01 ~ 2026-11 共 268 点；已有 3 项核对 0 差异）；后续 `python scripts/etl.py --metric "cn.*"` 或整库增量用 WindPy 自动更新。
- 宽表视图：`中国经济月度`（date × 26 列 = 23 项新增 + 3 项已有，479 行）。

### A股情绪（页面 `sentiment`）

| 指标 | 数据 | 来源 | 状态 |
|---|---|---|---|
| 成交额 / 流通市值 | `amt` ÷ `mkt_cap_ashare` | Wind 881001.WI | ✅ 2005 起 |
| 换手率 | EDB `Y0136582`（万得全A指数换手率，%） | WindPy EDB | ✅ 2005 起；比 WSD `turn` 早一天出数 |
| 上涨家数占比 | 涨/跌家数 | — | ❌ 待补 |
| 融资买入 / 成交额 | Wind EDB `M0075987`（融资买入额，亿元）÷ 全A成交额 | WindPy EDB + WSD | ✅ 2010-03 起 |
| 融资余额 / 流通市值 | Wind EDB `M0075990`（融资余额，亿元）÷ `mkt_cap_ashare` | WindPy EDB + WSD | ✅ 2010-03 起 |
| 全A PE(TTM) | `pe_ttm` | Wind 881001.WI | ✅ 2005 起 |
| 全A PB | `pb_lf` | Wind 881001.WI | ✅ 2005 起 |
| ERP = EP − 10Y 国债 | `pe_ttm` + `S0059749` | Wind | ✅ 2005 起 |

## 4. 待补数据

| 指标 | 想用的源 | 当前状态 |
|---|---|---|
| 上涨 / 下跌家数（日频历史） | Wind EDB 涨跌家数 | 待补：需确认 EDB 代码，WindPy 已可用 |

## 5. 检索经验

- Wind EDB 的中文正式名是「GDP环比拉动率」，不要用英文名直译去搜。
- Wind 指数字段口径（万得全A 881001.WI）：`mkt_cap_ard` = **总市值**（含 B/H 股，全股本 × A股价，约 111 万亿元）；`mkt_cap_ashare` = **流通市值**（A股口径，不含限售股，约 85 万亿元）。`mkt_cap` / `total_mv` / `mkt_cap_float` 对指数都返回空，流通市值必须用 `mkt_cap_ashare`。
- 指数没有 `up_num` / `down_num` / `rise_num` 之类字段，家数只能在 EDB 或逐日板块统计里拿。

## 6. WindPy 用法（宏观 EDB 主通道）

前提：终端「量化接口修复工具」完成 Python 接口配置（一次性）。之后 `w.start()` 返回 0 即连通。

```python
import sys
sys.path.insert(0, r"D:\Wind\Wind.NET.Client\WindNET\x64")
from WindPy import w
w.start()                       # 返回 0 即连通
r = w.edb("G0001791", "2011-03-31", "2026-09-30", "Fill=Previous")  # G=国际宏观，M=中国宏观，S=利率
# r.ErrorCode == 0 表示成功；r.Times 是期数序列，r.Data[0] 是值
```

- 季度数据更新脚本：`scripts/fetch_quarters.py`（取 G 代码对齐 `quarters.json`，只动待补字段）。
- 常见坑：`w.start()` 返回 -2 = 终端本地量化 API 服务没起（不是权限、不是 Python 版本、不是 dll），跑一次「量化接口修复工具」即可。
