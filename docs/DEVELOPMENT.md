# 开发与维护

数据底座为 DuckDB 两表架构（`metrics` + `series`）；全部取数走 WindPy → `scripts/etl.py` → `scripts/refresh.py` 重建前端 `data/*-data.js`。本文件只记录当前有效链路。

## 目录结构

```
index.html                    页面骨架（资源 ?v= 版本号在此 bump）
assets/css/style.css          样式与设计 token
assets/js/registry.js         ★ 图表注册表：加图、改图只改这里
assets/js/app.js              渲染引擎（一般不用改）
data/economic-data.js         中国 + 海外宏观（build_data.py 生成，勿手改）
data/assets-data.js           大类资产日频（build_assets.py 生成）
data/sentiment-data.js        A股情绪（build_sentiment.py 生成）
data/export-data.js           出口看板（build_export.py 生成）
data/forecast-data.js         经济预测静态快照（build_forecast.py 生成）
data/board.duckdb             ★ DuckDB 底座（不进仓库）
data/source/*_codes.json      ★ 指标代码单一信息源（12 份）
scripts/refresh.py            ★ 全站一键刷新（6 步串行，失败即中止）
scripts/etl.py                ★ 元数据驱动的增量取数（WindPy → DuckDB）
scripts/etl_spec.py           从 data/source/*.json 回填 metrics 取数规格
scripts/db.py                 公共读写与指标前缀推断
scripts/create_views.py       维护 DBeaver 中文宽表视图
scripts/build_*.py            按域生成前端 JS（含 build_industry / build_export / build_forecast）
scripts/import_*.py           各数据域一次性注册与入库
scripts/update_daily.py       A股情绪单独更新（3 步）
.probe/smoke*.js              冒烟测试（refresh.py 依赖 smoke.js）
```

## 页面与布局

8 个页面（`#/cn-macro`、`#/industry`、`#/inflation`、`#/export`、`#/forecast`、`#/overseas`、`#/assets`、`#/sentiment`），共 38 张卡，每张卡在 `registry.js` 有全局唯一 `id`（含 `19B`/`19C`/`20B` 等派生卡）。

- 默认两列网格，卡片按 `order` 排序（未设则取 `id`）；落单的最后一张自动占满整行，`span2: true` 显式整行。
- `single: true` 的页面为单列（图上表下），≤900px 全站回退单列。
- 新增卡片不需要写布局代码，只需在 `registry.js` 追加对象；卡片底部自动显示 `note` / `source`。

## 刷新与日常更新

前置：Wind 终端开着；解释器必须用 `C:/Users/13220/.workbuddy/binaries/python/envs/default/Scripts/python.exe`（shell 默认 `python` 无 duckdb）。

```bash
python scripts/refresh.py                 # 全站一键刷新（用户说「刷新看板」时跑）
python scripts/update_daily.py            # 仅更新 A股情绪（用户说「更新情绪指数」时跑）
python scripts/etl.py --metric "cpi.*"    # 单域增量取数
python scripts/etl.py --dry-run           # 只看取数计划，不连 Wind、不写库
python scripts/etl.py --full              # 全量校准（季度，接住历史修订）
```

`refresh.py` 6 步串行、失败即中止：① `etl.py` 增量补全 DB → ② `build_industry.py` → ③ `build_data.py` → ④ `build_assets.py` → ⑤ `update_daily.py`（情绪已纳入）→ ⑥ `node .probe/smoke.js`。末尾打印各板块 DB 最新日期一览。

ETL 增量起点 = 各指标 DB 最后日期 − overlap（1d/1m/1q），拉到当天；停更指标单独分桶；`ma60` 仅在最新日 sw2 有效行业 ≥80% 时重算；`margin.ltsz` / `margin.rzyezb` 为 manual 跳过。

**推送约定**：仅用户明确说「推送/上线/发布」才 `git push origin main`；改完只本地 commit。

## 加新指标 / 新数据域

1. 在 `data/source/` 对应 `*_codes.json` 或 `metric_catalog.json` 增加指标与取数规格（`w.wsd` / `w.edb` / `derive`）。
2. 跑 `python scripts/etl_spec.py` 回填 `metrics` 表（新增独立域的，先跑对应 `import_*.py` 注册元数据与规格）。
3. 跑 `python scripts/etl.py --metric "前缀*"` 取数入库。
4. **必须在 `scripts/create_views.py` 的 `build_views()` 加中文宽表视图**（DBeaver 双击查看；虚拟不占空间，底层仍只有 `series` 一张表）。
5. 在 `scripts/build_data.py`（或对应 `build_*.py`）加序列，跑它生成前端 JS。
6. 如需新图，在 `registry.js` 追加卡片并 bump `index.html` 的 `?v=`。

## WindPy 实测结论（勿再试错）

- `w.edb` 多代码逗号分隔 ✅；`w.wsd` **单代码多字段** ✅；`w.wsd` **多代码多字段** ❌（ErrorCode -40522018），必须按字段分组做多代码单字段；每批 60。
- `w.start()` 返回 -2 = 终端本地量化 API 服务未起，跑一次「量化接口修复工具」；`ErrorCode == 0` 为连通。
- 环境需 `Lib/site-packages/WindPy.pth` 一行 `D:\Wind\Wind.NET.Client\WindNET\x64`。
- 写值统一 `value = 原始值 × scale + val_offset`；`offset` 是 DuckDB 保留字，列名用 `val_offset`。PPI 行业环比 Wind 返回「上月=100」指数，设 `val_offset=-100` 换算为 %。

## 表格视觉规范

- 紧凑行距：数据行 `line-height:14.3px` + 上下 1px padding + 1px 底边线 = 17.3px；合并大类单元格保留自身内边距与竖排居中。
- 普通值列：热力底色（红涨蓝跌、全表共用色阶、正负各按 92 分位封顶、0 值灰字无底、深色格 t≥0.72 反白字）。
- **变化/差值列**（「相比上月」等）不用热力，改用 0 居中数据条：`td.ep-chg` + `.ep-bar-pos/.ep-bar-neg`，宽 `|d|/cap×50%`、`cap=max(0.2,min(3,92分位))`，tooltip 标 pp。参考图 24 `chgCell`、图 31/35。
- 图 31/35 范式：月份下拉 + 过去 12 个非 1 月月份 + 分组 rowspan + 热力 + 最右「相比上月」条形列。

## 冒烟测试

```bash
node .probe/smoke.js              # 全站 15 图 / 10 情绪图（refresh.py 第 6 步）
node .probe/smoke_industry.js     # 图 13 双轴与占比一致性
node .probe/smoke_industry_va.js  # 图 35 工业增加值表 DOM / 切换 / 2 月口径
node .probe/smoke_forecast.js     # 图 16 / 17 预测分布与明细
node .probe/smoke_export.js       # 出口看板
```
