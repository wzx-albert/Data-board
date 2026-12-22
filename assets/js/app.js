/* ============================================================================
 * 渲染引擎：读取 registry.js 配置 + 各数据文件，生成看板
 * 数据源分三域：ECONOMIC_DATA（宏观季度）、ASSETS_DATA（大类资产日频）、
 *              SENTIMENT_DATA（A股情绪日频）。前两者合并进 DATA 统一查表。
 * 一般无需改动此文件；新增指标请只修改 registry.js + 对应数据文件。
 * ========================================================================== */
(function () {
  "use strict";

  var CFG = window.DASHBOARD_CONFIG;
  var DATA = Object.assign({},
    (window.ECONOMIC_DATA && window.ECONOMIC_DATA.series) || {},
    (window.ASSETS_DATA && window.ASSETS_DATA.series) || {});
  var SENT = (window.SENTIMENT_DATA && window.SENTIMENT_DATA.series) ? window.SENTIMENT_DATA : null;
  var PMI = (window.ECONOMIC_DATA && window.ECONOMIC_DATA.pmi_seasonal) || null;
  var IND_TABLE = window.ECONOMIC_DATA && window.ECONOMIC_DATA.ind_table || null;
  var CPI_TABLE = window.ECONOMIC_DATA && window.ECONOMIC_DATA.cpi_table || null;
  var FCST = window.FORECAST_DATA || null;
  var EXPORT = window.EXPORT_DATA || null;
  // 纯表格卡：独立占一列，不创建 ECharts 实例、不参与图表初始化
  function isTableCard(chart) { return !!chart.tableOnly || !!chart.forecastTable; }
  function isForecastTable(chart) { return !!chart.forecastTable; }
  function isForecastChart(chart) { return !!chart.forecastChart; }
  function isExportMatrix(chart) { return !!chart.exportMatrix; }
  function isExportProductTable(chart) { return !!chart.exportProductTable; }
  function isExportPullWaterfall(chart) { return !!chart.exportPullWaterfall; }
  function isExportCountryTable(chart) { return !!chart.exportCountryTable; }
  function isExportProductCountryTable(chart) { return !!chart.exportProductCountryTable; }
  function isExportCountryProductTable(chart) { return !!chart.exportCountryProductTable; }
  function isExportMap(chart) { return !!chart.exportMap; }
  function isCpiTable(chart) { return !!chart.cpiTable; }
  function isCpiSeason(chart) { return !!chart.cpiSeason; }
  function isCpiYoyTable(chart) { return !!chart.cpiYoyTable; }
  function isCpiYoyHistory(chart) { return !!chart.cpiYoyHistory; }
  // 占位卡：框架已就位、数据未接入，不创建 ECharts 实例
  function isPlaceholder(chart) { return !!chart.placeholder; }

  var PALETTE = {
    blue: "#1e4b8f",
    red: "#c8362f",
    orange: "#e0913a",
    green: "#17835b",
    purple: "#6b5b95",
    teal: "#3d8ea8",
    ink: "#2b3240",
    gray: "#8a919e"
  };

  var FONT = '-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif';

  /* 中国通胀页：左表（图22）与右图（图23）共用所选月份，任一侧切换两边同步 */
  var CPI_MONTH = { value: null, subs: [] };
  function setCpiMonth(m) {
    CPI_MONTH.value = m;
    CPI_MONTH.subs.forEach(function (fn) { try { fn(m); } catch (e) {} });
  }
  function onCpiMonth(fn) { CPI_MONTH.subs.push(fn); }
  var CPI_YOY_ITEM = new Map();   // 图25 所选分项 key
  function cpiYoyKeyOf(chart) {
    if (!CPI_YOY_ITEM.has(chart.id)) CPI_YOY_ITEM.set(chart.id, "total");
    return CPI_YOY_ITEM.get(chart.id);
  }
  function cpiMonthOf(t) {
    var months = (t && t.months) || [];
    if (!months.length) return null;
    if (CPI_MONTH.value && months.indexOf(CPI_MONTH.value) >= 0) return CPI_MONTH.value;
    return months[months.length - 1];
  }

  /* tooltip 定位：默认贴在鼠标左下方，避免遮住鼠标处的数据点。
     左/下方空间不足时自动翻到另一侧，保证浮窗始终在画布内。 */
  function tooltipPos(point, params, dom, rect, size) {
    var gap = 14;
    var cw = size.contentSize[0], ch = size.contentSize[1];
    var vw = size.viewSize[0], vh = size.viewSize[1];
    var x = point[0] - cw - gap;          // 默认：鼠标左侧
    var y = point[1] + gap;               // 默认：鼠标下方
    if (x < 4) x = point[0] + gap;        // 左侧放不下 → 翻到右侧
    if (y + ch > vh - 4) y = point[1] - ch - gap; // 下方放不下 → 翻到上方
    if (x + cw > vw - 4) x = vw - cw - 4; // 右侧兜底
    if (y < 4) y = 4;                     // 上方兜底
    return [x, y];
  }

  var instances = new Map();   // chartId -> echarts instance
  var observers = new Map();   // chartId -> ResizeObserver
  var modes = new Map();       // chartId -> "raw" | "pctl"
  var currentPage = null;

  /* --------------------------- 情绪板块辅助 --------------------------- */
  function isSent(chart) { return !!chart.dataKey && chart.dataKey !== "pmi_seasonal"; }
  function isPmi(chart) { return chart.dataKey === "pmi_seasonal"; }

  // 勾选状态：每个 PMI 图 -> { key: true/false }
  var pmiChecked = new Map();
  function pmiState(chart) {
    if (!pmiChecked.has(chart.id)) {
      var init = {};
      Object.keys(PMI || {}).forEach(function (k) { init[k] = true; });
      pmiChecked.set(chart.id, init);
    }
    return pmiChecked.get(chart.id);
  }
  // 时间范围年数（每个图独立，默认取注册表 years）
  var pmiRange = new Map();
  function pmiYears(chart) {
    if (!pmiRange.has(chart.id)) pmiRange.set(chart.id, chart.years || 10);
    return pmiRange.get(chart.id);
  }
  // 图例按年份显示/隐藏的状态：{ "2026年": true/false }，切换时间/指标重建时保留
  var pmiLegend = new Map();
  function pmiLegendState(chart) {
    if (!pmiLegend.has(chart.id)) pmiLegend.set(chart.id, {});
    return pmiLegend.get(chart.id);
  }
  // 视图模式：seasonal=季节性对比 / series=时间序列，默认季节性
  var pmiViews = new Map();
  function pmiView(chart) {
    if (!pmiViews.has(chart.id)) pmiViews.set(chart.id, chart.view || "seasonal");
    return pmiViews.get(chart.id);
  }
  // 按当前时间范围裁剪原始月度序列（keep=0 表示全部）
  function pmiSlice(grp, keep) {
    var d = grp.dates || [], v = grp.values || [];
    if (keep && d.length > keep * 12) {
      return { dates: d.slice(-keep * 12), values: v.slice(-keep * 12) };
    }
    return { dates: d, values: v };
  }
  function sentSeries(chart) {
    return (SENT && SENT.series && chart.dataKey) ? SENT.series[chart.dataKey] : null;
  }
  function sentUnit(chart, mode) {
    var s = sentSeries(chart);
    if (mode === "pctl") return "%";
    return (s && s.unit) || chart.unit || "";
  }
  function sentPairs(chart, mode) {
    var s = sentSeries(chart);
    if (!s || !SENT) return [];
    var arr = mode === "pctl" ? s.pctl : s.values;
    var out = [];
    for (var i = 0; i < arr.length; i++) {
      if (arr[i] === null || arr[i] === undefined) continue;
      out.push([SENT.dates[i], arr[i]]);
    }
    return out;
  }
  function modeOf(chart) { return modes.get(chart.id) || "raw"; }

  /* ------------------------------ utils ------------------------------ */
  function el(tag, cls, html) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }
  function fmt(v, d) {
    if (v === null || v === undefined || isNaN(v)) return "—";
    return Number(v).toFixed(d === undefined ? 2 : d);
  }
  function seriesOf(key) {
    return DATA[key] || null;
  }
  function lastTwo(values) {
    var last = null, prev = null;
    for (var i = values.length - 1; i >= 0; i--) {
      var v = values[i];
      if (v === null || v === undefined) continue;
      if (last === null) { last = v; }
      else { prev = v; break; }
    }
    return { last: last, prev: prev };
  }
  function xData(chart) {
    if (isSent(chart)) return (SENT && SENT.dates) || [];
    var s = seriesOf(chart.series[0].key);
    if (!s) return [];
    return chart.axisType === "time" ? s.dates : (s.labels || s.dates);
  }

  var GROUP_COLOR = { "量": "red", "价": "orange", "资金": "purple", "估值": "blue", "风险溢价": "teal" };

  function buildSentSeries(chart, mode) {
    var s = sentSeries(chart);
    var col = PALETTE[GROUP_COLOR[chart.group] || "blue"] || PALETTE.blue;
    var item = {
      name: (s && s.label) || chart.title,
      type: "line",
      yAxisIndex: 0,
      itemStyle: { color: col },
      emphasis: { focus: "series" },
      lineStyle: { width: 1.6, color: col },
      showSymbol: false,
      sampling: "lttb",
      z: 12,
      data: sentPairs(chart, mode)
    };
    item.areaStyle = {
      color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
        { offset: 0, color: hexA(col, mode === "pctl" ? 0.26 : 0.18) },
        { offset: 1, color: hexA(col, 0.01) }
      ])
    };
    if (mode === "pctl") {
      item.markLine = {
        silent: true, symbol: "none", animation: false,
        lineStyle: { color: "#c9d1de", type: "dashed", width: 1 },
        label: { show: false },
        data: [{ yAxis: 20 }, { yAxis: 80 }]
      };
    }
    return item;
  }

  function buildPmiOption(chart) {
    return pmiView(chart) === "series" ? buildPmiSeriesOption(chart) : buildPmiSeasonOption(chart);
  }

  /* PMI 时间序列：横轴为年月，每个勾选指标一条线，含荣枯线 50。
     时间范围由卡片下拉控制（最近 5/7/10 年 / 全部）。 */
  function buildPmiSeriesOption(chart) {
    var sel = pmiState(chart);
    var checked = Object.keys(sel).filter(function (k) { return sel[k]; });
    var keep = pmiYears(chart);
    var baseColor = { pmi_manufacturing: "#c8362f", pmi_services: "#1e4b8f", pmi_construction: "#e0913a" };
    // 日期轴取所有指标并集（以制造业为主轴，它最全）
    var axis = pmiSlice(PMI.pmi_manufacturing || { dates: [], values: [] }, keep).dates;
    var series = [];
    checked.forEach(function (key) {
      var grp = PMI[key];
      if (!grp) return;
      var sl = pmiSlice(grp, keep);
      var valByDate = {};
      sl.dates.forEach(function (d, i) { valByDate[d] = sl.values[i]; });
      var isFirst = key === checked[0];
      series.push({
        name: grp.name, type: "line",
        data: axis.map(function (d) { return valByDate[d] !== undefined ? valByDate[d] : null; }),
        symbol: "circle", symbolSize: 3, showSymbol: false,
        smooth: 0.15, connectNulls: true,
        lineStyle: { width: isFirst ? 2.2 : 1.6, color: baseColor[key] || "#8a919e" },
        itemStyle: { color: baseColor[key] || "#8a919e" },
        z: isFirst ? 10 : 4,
        markLine: isFirst ? {
          silent: true, symbol: "none", animation: false,
          lineStyle: { color: "#b9c0cc", type: "dashed", width: 1 },
          label: { show: true, formatter: "荣枯线 50", position: "insideEndTop", color: "#a4abb6", fontSize: 10 },
          data: [{ yAxis: 50 }]
        } : undefined
      });
    });
    return {
      animationDuration: 480,
      textStyle: { fontFamily: FONT },
      grid: { left: 8, right: 20, top: 34, bottom: 52, containLabel: true },
      legend: {
        top: 4, left: 0, icon: "roundRect", itemWidth: 9, itemHeight: 9, itemGap: 16,
        data: checked.map(function (k) { return PMI[k] && PMI[k].name || k; }),
        textStyle: { color: "#5f6773", fontSize: 11.5 }
      },
      tooltip: {
        trigger: "axis", position: tooltipPos,
        backgroundColor: "rgba(255,255,255,.98)",
        borderColor: "#e2e5ea", borderWidth: 1, padding: [9, 12],
        textStyle: { color: "#1a1f29", fontSize: 12 },
        extraCssText: "box-shadow:0 6px 20px rgba(20,28,45,.10);border-radius:8px;max-height:340px;overflow:auto;",
        axisPointer: { type: "line", lineStyle: { color: "#c3cbd8", width: 1, type: "dashed" } },
        formatter: function (params) {
          if (!params.length) return "";
          return '<div style="font-size:12px;font-weight:600;color:#1a1f29">' + params[0].axisValue + "</div>" +
            params.map(function (p) {
              if (p.value === null || p.value === undefined) return "";
              return '<div style="display:flex;align-items:center;gap:14px;justify-content:space-between;margin-top:3px">' +
                '<span style="color:#5f6773">' + p.marker + p.seriesName + "</span>" +
                '<span style="font-variant-numeric:tabular-nums;font-weight:600">' + fmt(p.value, 1) +
                '<span style="color:#949ba6;font-weight:400;font-size:11px"> %</span></span></div>';
            }).filter(Boolean).join("");
        }
      },
      xAxis: {
        type: "category", data: axis, boundaryGap: false,
        axisLine: { lineStyle: { color: "#e2e5ea" } }, axisTick: { show: false },
        axisLabel: { color: "#949ba6", fontSize: 11, margin: 10 },
        splitLine: { show: false }
      },
      yAxis: {
        type: "value", scale: true,
        axisLine: { show: false }, axisTick: { show: false },
        axisLabel: { color: "#949ba6", fontSize: 11 },
        splitLine: { lineStyle: { color: "#eef0f4" } }
      },
      dataZoom: [
        { type: "inside", start: 0, end: 100, throttle: 60 },
        { type: "slider", start: 0, end: 100, height: 16, bottom: 4,
          borderColor: "transparent", backgroundColor: "#f6f7fa",
          fillerColor: "rgba(30,75,143,.13)", handleSize: "90%",
          handleStyle: { color: "#fff", borderColor: "#aab4c4", borderWidth: 1 },
          moveHandleSize: 5, moveHandleStyle: { color: "#c9d1de" },
          dataBackground: { lineStyle: { color: "#c2cad6", width: 1 }, areaStyle: { color: "#eceff5" } },
          selectedDataBackground: { lineStyle: { color: "#6f8ab5", width: 1 }, areaStyle: { color: "rgba(30,75,143,.14)" } },
          textStyle: { color: "#a4abb6", fontSize: 10 }, brushSelect: false }
      ],
      series: series
    };
  }

  /* PMI 季节性对比：横轴 1-12 月，每个勾选指标的每年画一条线。
     图例按「年份」组织，点击图例可增删某一年（所有指标该年同步）；另有最近 N 年均值线与荣枯线 50。
     时间范围由卡片下拉选择（最近 5/7/10 年 / 全部）。 */
  function buildPmiSeasonOption(chart) {
    var sel = pmiState(chart);
    var checked = Object.keys(sel).filter(function (k) { return sel[k]; });
    var keep = pmiYears(chart);                 // 0 = 全部
    var legState = pmiLegendState(chart);
    var baseColor = { pmi_manufacturing: "#c8362f", pmi_services: "#1e4b8f", pmi_construction: "#e0913a" };
    var months = [];
    for (var i = 1; i <= 12; i++) months.push(i + "月");

    // 所有勾选指标的年份并集（升序），作为图例年份轴
    var yearSet = {};
    checked.forEach(function (key) {
      var g = PMI[key];
      if (!g) return;
      var ys = keep ? g.years.slice(-keep) : g.years;
      ys.forEach(function (yr) { if (g.byYear[yr]) yearSet[yr] = true; });
    });
    var years = Object.keys(yearSet).sort();
    var maxYear = years.length ? years[years.length - 1] : "";
    var avgNames = checked.map(function (k) { return (PMI[k] && PMI[k].name || k) + "均值"; });

    var series = [];
    checked.forEach(function (key) {
      var grp = PMI[key];
      if (!grp) return;
      var color = baseColor[key] || "#8a919e";
      // 各年份线：同一年不同指标共用 name，图例点一次即可同步增删该年
      years.forEach(function (yr, yi) {
        var vals = grp.byYear[yr];
        if (!vals) return;                       // 该指标该年无数据（如服务业 2012 前）
        var isLatest = yr === maxYear;
        var alpha = 0.26 + 0.6 * (yi / Math.max(1, years.length - 1));
        series.push({
          name: yr + "年",
          type: "line",
          data: vals,
          symbol: "circle", symbolSize: isLatest ? 5 : 3, showSymbol: false,
          smooth: 0.2, connectNulls: true,
          lineStyle: { width: isLatest ? 2.2 : 1, color: hexA(color, isLatest ? 1 : alpha) },
          itemStyle: { color: hexA(color, isLatest ? 1 : alpha) },
          z: isLatest ? 10 : 2,
          pmiYear: yr, pmiName: grp.name
        });
      });
      // 最近 N 年均值（按同月求均值）
      var useYears = keep ? grp.years.slice(-keep) : grp.years;
      var avg = [];
      for (var m = 0; m < 12; m++) {
        var s = 0, c = 0;
        useYears.forEach(function (yr) {
          var v = grp.byYear[yr] && grp.byYear[yr][m];
          if (v !== null && v !== undefined) { s += v; c++; }
        });
        avg.push(c ? +(s / c).toFixed(2) : null);
      }
      var isFirst = key === checked[0];
      series.push({
        name: (grp.name || key) + "均值",
        type: "line", data: avg,
        symbol: "emptyCircle", symbolSize: 6, showSymbol: true,
        smooth: 0.2, connectNulls: true,
        lineStyle: { width: 2.6, color: color }, itemStyle: { color: color },
        z: 14, pmiName: grp.name, pmiAvg: true,
        markLine: isFirst ? {
          silent: true, symbol: "none", animation: false,
          lineStyle: { color: "#b9c0cc", type: "dashed", width: 1 },
          label: { show: true, formatter: "荣枯线 50", position: "insideEndTop", color: "#a4abb6", fontSize: 10 },
          data: [{ yAxis: 50 }]
        } : undefined
      });
    });

    // 图例顺序：均值在前，年份从旧到新；未记录过的项默认显示
    var legendData = avgNames.concat(years.map(function (y) { return y + "年"; }));
    var legendSel = {};
    legendData.forEach(function (nm) { legendSel[nm] = legState[nm] !== false; });

    return {
      animationDuration: 480,
      textStyle: { fontFamily: FONT },
      grid: { left: 8, right: 20, top: 34, bottom: 40, containLabel: true },
      legend: {
        top: 4, left: 0, icon: "roundRect", itemWidth: 9, itemHeight: 9, itemGap: 12,
        type: "scroll", data: legendData, selected: legendSel,
        textStyle: { color: "#5f6773", fontSize: 11.5 }
      },
      tooltip: {
        trigger: "axis",
        position: tooltipPos,
        backgroundColor: "rgba(255,255,255,.98)",
        borderColor: "#e2e5ea", borderWidth: 1, padding: [9, 12],
        textStyle: { color: "#1a1f29", fontSize: 12 },
        extraCssText: "box-shadow:0 6px 20px rgba(20,28,45,.10);border-radius:8px;max-height:340px;overflow:auto;",
        axisPointer: { type: "line", lineStyle: { color: "#c3cbd8", width: 1, type: "dashed" } },
        formatter: function (params) {
          if (!params.length) return "";
          var head = params[0].axisValue;
          var rows = params.map(function (p) {
            if (p.value === null || p.value === undefined) return "";
            var line = (series || [])[p.seriesIndex] || {};
            var label = line.pmiAvg ? ((line.pmiName || "") + "均值") : ((line.pmiName || "") + " " + (line.pmiYear || "") + "年");
            return '<div style="display:flex;align-items:center;gap:14px;justify-content:space-between;margin-top:3px">' +
              '<span style="color:#5f6773">' + p.marker + label + "</span>" +
              '<span style="font-variant-numeric:tabular-nums;font-weight:600">' + fmt(p.value, 1) +
              '<span style="color:#949ba6;font-weight:400;font-size:11px"> %</span></span></div>';
          }).filter(Boolean).join("");
          return '<div style="font-size:12px;font-weight:600;color:#1a1f29">' + head + "</div>" + rows;
        }
      },
      xAxis: {
        type: "category", data: months, boundaryGap: false,
        axisLine: { lineStyle: { color: "#e2e5ea" } }, axisTick: { show: false },
        axisLabel: { color: "#949ba6", fontSize: 11, margin: 10 },
        splitLine: { show: false }
      },
      yAxis: {
        type: "value", scale: true,
        axisLine: { show: false }, axisTick: { show: false },
        axisLabel: { color: "#949ba6", fontSize: 11 },
        splitLine: { lineStyle: { color: "#eef0f4" } }
      },
      series: series
    };
  }

  /* 经济预测分布图：横轴为 10 个指标（value 轴便于散点横向微抖），
     中位数用红色菱形连线凸显，12 家机构用半透明散点围绕中位数分布。 */
  function buildForecastOption(chart) {
    var inds = (FCST && FCST.indicators) || [];
    var insts = (FCST && FCST.meta && FCST.meta.institutions) || [];
    var n = inds.length;
    var colors = [PALETTE.gray, PALETTE.blue, PALETTE.teal, PALETTE.green, PALETTE.purple,
      PALETTE.orange, "#a0816c", "#7b8fa8", "#b56576", "#6f9f9c", "#8b7bb8", "#5b8c5a"];
    var medData = [], dots = [];
    for (var i = 0; i < n; i++) {
      var it = inds[i];
      medData.push([i + 0.15, it.median]);
      for (var j = 0; j < insts.length; j++) {
        var v = it.values[insts[j]];
        if (v === null || v === undefined) continue;
        dots.push({
          name: insts[j],
          value: [i + 0.02 + j * 0.024, v],
          itemStyle: { color: colors[j % colors.length], opacity: 0.72 }
        });
      }
    }
    return {
      animationDuration: 480,
      textStyle: { fontFamily: FONT },
      grid: { left: 8, right: 18, top: 46, bottom: 78, containLabel: true },
      legend: {
        top: 6, left: 0, icon: "roundRect", itemWidth: 9, itemHeight: 9, itemGap: 16,
        data: ["中位数", "机构预测"],
        textStyle: { color: "#5f6773", fontSize: 11.5 }
      },
      tooltip: {
        trigger: "item",
        position: tooltipPos,
        backgroundColor: "rgba(255,255,255,.98)",
        borderColor: "#e2e5ea", borderWidth: 1, padding: [9, 12],
        textStyle: { color: "#1a1f29", fontSize: 12 },
        extraCssText: "box-shadow:0 6px 20px rgba(20,28,45,.10);border-radius:8px;",
        formatter: function (p) {
          var x = p.value ? p.value[0] : 0;
          var idx = Math.max(0, Math.min(n - 1, Math.round(x)));
          var head = inds[idx] ? inds[idx].name : "";
          var who = p.seriesName === "中位数" ? "中位数" : p.name;
          return '<div style="font-size:12px;font-weight:600;color:#1a1f29">' + head + "</div>" +
            '<div style="display:flex;gap:14px;justify-content:space-between;margin-top:5px">' +
            '<span style="color:#5f6773">' + p.marker + who + "</span>" +
            '<span style="font-weight:600;font-variant-numeric:tabular-nums">' +
            fmt(p.value ? p.value[1] : null, 1) + "%</span></div>";
        }
      },
      xAxis: {
        type: "value", min: 0, max: n - 1 + 0.3, interval: 1,
        axisLine: { lineStyle: { color: "#e2e5ea" } },
        axisTick: { show: false },
        axisLabel: {
          color: "#949ba6", fontSize: 10, interval: 0, rotate: 28, margin: 12,
          formatter: function (v) {
            var i = Math.round(v);
            return (i >= 0 && i < n && Math.abs(v - i) < 0.01) ? inds[i].name : "";
          }
        },
        splitLine: { show: false }
      },
      yAxis: {
        type: "value", scale: true,
        axisLine: { show: false }, axisTick: { show: false },
        axisLabel: { color: "#949ba6", fontSize: 11,
          formatter: function (v) { return v + "%"; } },
        splitLine: { lineStyle: { color: "#f0f2f6", type: "dashed" } }
      },
      series: [
        { name: "机构预测", type: "scatter", data: dots, symbolSize: 9, z: 4 },
        {
          name: "中位数", type: "line", data: medData, symbol: "diamond", symbolSize: 15,
          showSymbol: true, z: 12,
          lineStyle: { color: PALETTE.red, width: 2.4 },
          itemStyle: { color: PALETTE.red, borderColor: "#fff", borderWidth: 1 },
          markLine: {
            silent: true, symbol: "none", animation: false,
            lineStyle: { color: "#c9d1de", type: "dashed", width: 1 },
            label: { show: false }, data: [{ yAxis: 0 }]
          }
        }
      ]
    };
  }

  function buildOption(chart, mode) {
    mode = mode || "raw";
    if (isCpiSeason(chart)) return buildCpiSeasonOption(chart);
    if (isCpiYoyHistory(chart)) return buildCpiYoyHistoryOption(chart);
    if (isForecastChart(chart)) return buildForecastOption(chart);
    if (isExportMap(chart)) return buildExportMapOption(chart);
    if (isExportPullWaterfall(chart)) return buildExportPullWaterfallOption(chart);
    if (isPmi(chart)) return buildPmiOption(chart);
    var sent = isSent(chart);
    var xs = xData(chart);
    var n = xs.length;
    var multi = !sent && chart.series.length > 1;
    var showLegend = multi || chart.legend === true;

    var zoom = { start: 0, end: 100 };
    var defRange = (chart.ranges || []).filter(function (r) { return r.label === chart.default; })[0];
    if (defRange && defRange.periods && defRange.periods < n) {
      zoom.start = ((n - defRange.periods) / n) * 100;
    }

    var xAxis = chart.axisType === "time"
      ? {
          type: "time",
          boundaryGap: false,
          axisLine: { lineStyle: { color: "#e2e5ea" } },
          axisTick: { show: false },
          axisLabel: {
            color: "#949ba6", fontSize: 11, hideOverlap: true, margin: 10,
            formatter: function (val) {
              var d = new Date(val);
              return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2);
            }
          },
          splitLine: { show: false }
        }
      : {
          type: "category",
          boundaryGap: showLegend,
          data: xs,
          axisLine: { lineStyle: { color: "#e2e5ea" } },
          axisTick: { show: false },
          axisLabel: {
            color: "#949ba6", fontSize: 11, hideOverlap: true, margin: 12,
            interval: chart.axisTickBy
              ? function (i, v) { return new RegExp(chart.axisTickBy + "$").test(v); }
              : "auto"
          },
          splitLine: { show: false }
        };

    var series = sent ? [buildSentSeries(chart, mode)] : chart.series.map(function (s) {
      var src = seriesOf(s.key);
      var color = PALETTE[s.color] || s.color || PALETTE.blue;
      var item = {
        name: s.name,
        type: s.type,
        yAxisIndex: s.yAxisIndex || 0,
        itemStyle: { color: color },
        emphasis: { focus: "series" },
        z: s.type === "line" ? 12 : 2
      };

      if (s.type === "bar") {
        item.stack = s.stack || null;
        item.barWidth = s.barWidth || "58%";
      }
      if (s.type === "line") {
        item.width = s.width || 2;
        item.lineStyle = { width: s.width || 2, color: color };
        item.smooth = !!s.smooth;
        if (s.connectNulls) item.connectNulls = true;
        item.symbol = chart.axisType === "time" ? "none" : "circle";
        item.symbolSize = 4;
        item.showSymbol = chart.axisType !== "time";
        if (chart.axisType === "time") item.sampling = "lttb";
        if (s.area) {
          item.areaStyle = {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: hexA(color, 0.22) },
              { offset: 1, color: hexA(color, 0.01) }
            ])
          };
        }
        if (s.dashed) item.lineStyle.type = "dashed";
      }

      if (!src) { item.data = []; return item; }

      if (chart.axisType === "time") {
        var d = [], v = src.values;
        for (var i = 0; i < src.dates.length; i++) {
          if (v[i] === null || v[i] === undefined) continue;
          d.push([src.dates[i], v[i]]);
        }
        item.data = d;
        if (s.type === "bar") delete item.sampling;
      } else {
        item.data = src.values;
      }
      return item;
    });

    // 双轴支持：chart.yAxes 传入 [{unit,scale,min,max,splitLine}, ...]，
    // 与 series[].yAxisIndex 对应；未配置时保持原来的单轴行为。
    function yAxisItem(ax) {
      ax = ax || {};
      var u = ax.unit !== undefined ? ax.unit : chart.unit;
      return {
        type: "value",
        scale: ax.scale !== undefined ? ax.scale : !(sent && mode === "pctl"),
        min: ax.min !== undefined ? ax.min : (sent && mode === "pctl" ? 0 : null),
        max: ax.max !== undefined ? ax.max : (sent && mode === "pctl" ? 100 : null),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: {
          color: "#949ba6", fontSize: 11, margin: 10,
          formatter: function (v) {
            var unit = sent && ax.unit === undefined ? sentUnit(chart, mode) : u;
            return v + (unit === "%" ? "%" : "");
          }
        },
        splitLine: ax.splitLine === false
          ? { show: false }
          : { lineStyle: { color: "#f0f2f6", type: "dashed" } }
      };
    }

    var opt = {
      animationDuration: 480,
      animationEasing: "cubicOut",
      textStyle: { fontFamily: FONT },
      grid: {
        left: 6, right: chart.gridRight || 20,
        top: showLegend ? 44 : 22,
        bottom: 68,
        containLabel: true
      },
      legend: showLegend ? {
        top: 6, left: 0, icon: "roundRect",
        itemWidth: 9, itemHeight: 9, itemGap: 16,
        textStyle: { color: "#5f6773", fontSize: 11.5 }
      } : { show: false },
      tooltip: {
        trigger: "axis",
        position: tooltipPos,
        backgroundColor: "rgba(255,255,255,.98)",
        borderColor: "#e2e5ea",
        borderWidth: 1,
        padding: [9, 12],
        textStyle: { color: "#1a1f29", fontSize: 12 },
        extraCssText: "box-shadow:0 6px 20px rgba(20,28,45,.10);border-radius:8px;",
        axisPointer: {
          type: "line",
          lineStyle: { color: "#c3cbd8", width: 1, type: "dashed" }
        },
        formatter: function (params) {
          if (!params.length) return "";
          var head = params[0].axisValueLabel || params[0].axisValue;
          var rows = params.map(function (p) {
            var v = p.value;
            if (Array.isArray(v)) v = v[1];
            var unit = chart.tooltipUnit === false
              ? ""
              : sent
                ? sentUnit(chart, mode)
                : ((p.seriesName && chart.seriesUnit && chart.seriesUnit[p.seriesName]) || chart.unit || "");
            // 若序列附带 rate（分行业拉动）或 counts（正增长行业数），在 tooltip 追加显示
            var rateHtml = "", countHtml = "";
            var sc = (chart.series || [])[p.seriesIndex];
            if (sc) {
              var srcRate = seriesOf(sc.key);
              if (srcRate && srcRate.rate && srcRate.rate[p.dataIndex] != null) {
                rateHtml = '<span style="color:#949ba6;font-weight:400;font-size:11px"> · 增速 ' +
                  fmt(srcRate.rate[p.dataIndex], 1) + '%</span>';
              }
              if (srcRate && srcRate.counts && srcRate.counts[p.dataIndex] != null) {
                countHtml = '<span style="color:#949ba6;font-weight:400;font-size:11px"> · ' +
                  srcRate.counts[p.dataIndex] + '/' + srcRate.totals[p.dataIndex] + ' 个行业</span>';
              }
            }
            return '<div style="display:flex;align-items:center;gap:14px;justify-content:space-between;margin-top:5px">' +
              '<span style="color:#5f6773">' + p.marker + p.seriesName + "</span>" +
              '<span style="font-variant-numeric:tabular-nums;font-weight:600">' + fmt(v) +
              (unit ? '<span style="color:#949ba6;font-weight:400;font-size:11px"> ' + unit + "</span>" : "") +
              rateHtml + countHtml +
              "</span></div>";
          }).join("");
          return '<div style="font-size:12px;font-weight:600;color:#1a1f29">' + head + "</div>" + rows;
        }
      },
      xAxis: xAxis,
      yAxis: chart.yAxes ? chart.yAxes.map(yAxisItem) : yAxisItem(),
      dataZoom: [
        { type: "inside", start: zoom.start, end: zoom.end, throttle: 60 },
        {
          type: "slider",
          start: zoom.start, end: zoom.end,
          height: 22, bottom: 6,
          borderColor: "transparent",
          backgroundColor: "#f6f7fa",
          fillerColor: "rgba(30,75,143,.13)",
          handleSize: "90%",
          handleStyle: { color: "#fff", borderColor: "#aab4c4", borderWidth: 1 },
          moveHandleSize: 5,
          moveHandleStyle: { color: "#c9d1de" },
          dataBackground: {
            lineStyle: { color: "#c2cad6", width: 1 },
            areaStyle: { color: "#eceff5" }
          },
          selectedDataBackground: {
            lineStyle: { color: "#6f8ab5", width: 1 },
            areaStyle: { color: "rgba(30,75,143,.14)" }
          },
          textStyle: { color: "#a4abb6", fontSize: 10 },
          brushSelect: false
        }
      ],
      series: series
    };
    return opt;
  }

  function hexA(hex, a) {
    var h = hex.replace("#", "");
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    var r = parseInt(h.slice(0, 2), 16), g = parseInt(h.slice(2, 4), 16), b = parseInt(h.slice(4, 6), 16);
    return "rgba(" + r + "," + g + "," + b + "," + a + ")";
  }

  /* 工业利润分行业明细表（样式对齐图19，支持切换月份）：
     分组 | 行业 | 金额（所选月份，仅一列）|
     同比 / 拉动 / 占比 三组，每组两列热力格（所选月、上月）+ 一列变化数据条。
     占比 = 行业累计利润 ÷ 当选月规上工业利润总额 × 100；
     热力色阶按组独立取 92 分位并夹在合理区间；变化条以 0 居中、正红负蓝。 */
  function buildIndTable(t) {
    var wrap = el("div", "ind-table-wrap");
    var months = t.months || [];
    if (!months.length) return wrap;

    var cap = el("div", "ind-table-cap");
    var capLeft = el("span", "");
    var capRight = el("span", "ind-total");
    cap.appendChild(capLeft);
    cap.appendChild(capRight);
    wrap.appendChild(cap);

    var lg = el("div", "em-toolbar ind-toolbar");
    var mlab = el("label", "em-month-label");
    mlab.appendChild(el("span", "", "月份"));
    var sel = el("select", "pmi-select em-month-select");
    for (var mi = months.length - 1; mi >= 0; mi--) {
      var opt = el("option");
      opt.value = months[mi];
      opt.textContent = months[mi];
      sel.appendChild(opt);
    }
    sel.value = months[months.length - 1];
    mlab.appendChild(sel);
    lg.appendChild(mlab);

    var lgx = el("span", "em-legend ind-legend");
    lgx.appendChild(el("span", "ep-lg-cap", "负"));
    lgx.appendChild(el("span", "em-lg-bar ep-lg-bar"));
    lgx.appendChild(el("span", "ep-lg-cap", "正"));
    lgx.appendChild(el("span", "ep-bar-sample"));
    lgx.appendChild(el("span", "ep-lg-cap", "变化（当月 − 上月）"));
    lg.appendChild(lgx);
    lg.appendChild(el("span", "em-unit", "单位：% · 热力=数值 · 数据条=变化"));
    wrap.appendChild(lg);

    var GROUPS = [
      { key: "yoy",   label: "同比", suffix: "%", dec: 1, barSuffix: "%",
        heatLim: { pos: [20, 120], neg: [15, 90] }, barLim: [15, 60] },
      { key: "pull",  label: "拉动", suffix: "%", dec: 1, barSuffix: "%",
        heatLim: { pos: [0.8, 6], neg: [0.6, 5] }, barLim: [0.5, 4] },
      { key: "share", label: "占比", suffix: "%", dec: 1, barSuffix: "%",
        heatLim: { pos: [5, 30], neg: [5, 30] }, barLim: [0.3, 4] }
    ];

    var table = el("table", "ep-table ind-ep-table");
    var thead = el("thead");
    var hr1 = el("tr", "ep-hr1");
    var gth = el("th", "ind-th-group", "分组");
    gth.rowSpan = 2;
    hr1.appendChild(gth);
    var nth = el("th", "ind-th-name", "行业");
    nth.rowSpan = 2;
    hr1.appendChild(nth);
    var ath = el("th", "ind-th-amt", "金额");
    ath.rowSpan = 2;
    hr1.appendChild(ath);
    GROUPS.forEach(function (g, gi) {
      var th = el("th", "ep-group" + (gi > 0 ? " ep-gstart" : ""), g.label);
      th.colSpan = 3;
      hr1.appendChild(th);
    });
    thead.appendChild(hr1);
    var hr2 = el("tr", "ep-hr2");
    var dateThs = [];
    GROUPS.forEach(function (g, gi) {
      var thCur = el("th", "num" + (gi > 0 ? " ep-gstart" : ""), "");
      var thPrev = el("th", "num", "上月");
      hr2.appendChild(thCur);
      hr2.appendChild(thPrev);
      hr2.appendChild(el("th", "", "变化"));
      dateThs.push({ cur: thCur, prev: thPrev });
    });
    thead.appendChild(hr2);
    table.appendChild(thead);
    var tbody = el("tbody");
    table.appendChild(tbody);
    wrap.appendChild(table);

    function p92(arr) {
      if (!arr.length) return 0;
      arr.sort(function (a, b) { return a - b; });
      return arr[Math.max(0, Math.floor((arr.length - 1) * 0.92))];
    }
    function fixed(v, dec) {
      var s2 = Number(v).toFixed(dec);
      return /^-0(\.0+)?$/.test(s2) ? s2.slice(1) : s2;
    }
    var HOT = [248, 105, 107], COLD = [88, 136, 196];

    function seriesOf(r, key, k) {
      var a = r[key];
      if (!a || k < 0 || k >= a.length) return null;
      var v = a[k];
      return (typeof v === "number" && isFinite(v)) ? v : null;
    }
    function shareOf(amt, k) {
      if (amt === null || k < 0) return null;
      var tot = t.total && t.total.amt ? t.total.amt[k] : null;
      if (tot === null || tot === undefined || tot === 0) return null;
      return amt / tot * 100;
    }

    function render(idx) {
      if (idx < 0 || idx >= months.length) return;
      var date = months[idx];
      var prevIdx = idx - 1;
      var prevDate = prevIdx >= 0 ? months[prevIdx] : null;
      capLeft.textContent = "分行业明细 · " + date + "（累计值，亿元）" +
        (prevDate ? " · 较上月 " + prevDate : "");
      var totAmt = t.total && t.total.amt ? t.total.amt[idx] : null;
      var totYoy = t.total && t.total.yoy ? t.total.yoy[idx] : null;
      capRight.textContent = "规上工业利润总额 " +
        (totAmt != null ? fmt(totAmt, 0) + " 亿" : "—") + " · 累计同比 " +
        (totYoy != null ? fmt(totYoy, 1) + "%" : "—");
      dateThs.forEach(function (d) {
        d.cur.textContent = date;
        d.prev.textContent = prevDate || "上月";
      });

      var viewRows = t.rows.map(function (r) {
        var amtCur = seriesOf(r, "amt", idx);
        var amtPrev = prevIdx >= 0 ? seriesOf(r, "amt", prevIdx) : null;
        var item = {
          short: r.short || r.name, group: r.group, amt: amtCur,
          yoy: [seriesOf(r, "yoy", idx), seriesOf(r, "yoy", prevIdx)],
          pull: [seriesOf(r, "pull", idx), seriesOf(r, "pull", prevIdx)],
          share: [shareOf(amtCur, idx), shareOf(amtPrev, prevIdx)]
        };
        return item;
      });

      var heatCap = GROUPS.map(function (g) {
        var pos = [], neg = [];
        viewRows.forEach(function (r) {
          (r[g.key] || []).forEach(function (v) {
            if (typeof v === "number" && isFinite(v)) { if (v >= 0) pos.push(v); else neg.push(-v); }
          });
        });
        return {
          pos: Math.max(g.heatLim.pos[0], Math.min(g.heatLim.pos[1], p92(pos) || g.heatLim.pos[0])),
          neg: Math.max(g.heatLim.neg[0], Math.min(g.heatLim.neg[1], p92(neg) || g.heatLim.neg[0]))
        };
      });
      var barCap = GROUPS.map(function (g) {
        var arr = [];
        viewRows.forEach(function (r) {
          var a = r[g.key] || [];
          if (typeof a[0] === "number" && typeof a[1] === "number") arr.push(Math.abs(a[0] - a[1]));
        });
        var v = (p92(arr) || 0) * 1.5;
        return Math.max(g.barLim[0], Math.min(g.barLim[1], v || g.barLim[0]));
      });

      function paintHeat(td, v, gi) {
        if (v === null || v === undefined || !isFinite(v)) return;
        var c = heatCap[gi];
        var t2 = Math.pow(Math.min(1, Math.abs(v) / (v >= 0 ? c.pos : c.neg)), 0.9);
        var col = v >= 0 ? HOT : COLD;
        var r = Math.round(255 + (col[0] - 255) * t2);
        var g2 = Math.round(255 + (col[1] - 255) * t2);
        var b = Math.round(255 + (col[2] - 255) * t2);
        td.style.cssText = "background:rgb(" + r + "," + g2 + "," + b + ");" + (t2 >= 0.72 ? "color:#fff;" : "");
      }
      function valCell(v, gi, g, gstart) {
        var cls = "num ep-v" + (gstart ? " ep-gstart" : "");
        if (v === null || v === undefined || !isFinite(v)) return el("td", cls, "—");
        var td = el("td", cls, fixed(v, g.dec) + g.suffix);
        paintHeat(td, v, gi);
        return td;
      }
      function chgCell(d, gi, g) {
        if (d === null || d === undefined || !isFinite(d)) return el("td", "num ep-chg", "—");
        var td = el("td", "num ep-chg");
        // 0 居中：正数向右伸出、负数向左伸出，满格各占半格
        var w = Math.max(1, Math.min(100, Math.abs(d) / (barCap[gi] || 1) * 100));
        var bar = el("span", "ep-bar " + (d >= 0 ? "ep-bar-pos" : "ep-bar-neg"));
        bar.style.width = (w / 2).toFixed(2) + "%";
        td.appendChild(bar);
        td.appendChild(el("span", "ep-bar-txt", fixed(d, 1) + g.barSuffix));
        td.title = g.label + "变化：" + (d > 0 ? "+" : "") + d.toFixed(2) + g.barSuffix;
        return td;
      }

      tbody.innerHTML = "";
      var groups = [];
      viewRows.forEach(function (r) { if (groups.indexOf(r.group) < 0) groups.push(r.group); });
      groups.forEach(function (gp) {
        var rows = viewRows.filter(function (r) { return r.group === gp; });
        rows.forEach(function (r, ri) {
          var tr = el("tr");
          // 分组列：每组只在首行输出一次，纵向合并整个分组
          if (ri === 0) {
            var gc = el("td", "it-group", gp);
            gc.rowSpan = rows.length;
            tr.appendChild(gc);
          }
          tr.appendChild(el("td", "it-name", r.short || r.name));
          tr.appendChild(el("td", "num it-amt", r.amt == null ? "—" : fmt(r.amt, 0)));
          GROUPS.forEach(function (g, gi) {
            var a = r[g.key] || [];
            var cur = a[0], prev = a[1];
            var gs = gi > 0;
            tr.appendChild(valCell(cur, gi, g, gs));
            tr.appendChild(valCell(prev, gi, g, false));
            var d = (typeof cur === "number" && isFinite(cur) &&
                     typeof prev === "number" && isFinite(prev)) ? cur - prev : null;
            tr.appendChild(chgCell(d, gi, g));
          });
          tbody.appendChild(tr);
        });
      });
    }

    sel.addEventListener("change", function () {
      var idx = months.indexOf(sel.value);
      if (idx >= 0) render(idx);
    });
    render(months.length - 1);
    return wrap;
  }

  /* 中国通胀 · CPI 分项表（图 22）：指标 | 当月环比（所选月份）。
     上方下拉切换月份；环比热力底色正红负蓝（按当月中位数幅度定色阶上限），
     分组行（一、食品烟酒…八、）加粗带底色，细项缩进。 */
  function buildCpiTable(t) {
    var wrap = el("div", "ind-table-wrap cpi-table-wrap");
    var months = t.months || [];
    if (!months.length) return wrap;

    var cap = el("div", "ind-table-cap");
    var capLeft = el("span", "");
    var capRight = el("span", "ind-total");
    cap.appendChild(capLeft);
    cap.appendChild(capRight);
    wrap.appendChild(cap);

    var lg = el("div", "em-toolbar ind-toolbar");
    var mlab = el("label", "em-month-label");
    mlab.appendChild(el("span", "", "月份"));
    var sel = el("select", "pmi-select em-month-select");
    for (var mi = months.length - 1; mi >= 0; mi--) {
      var opt = el("option");
      opt.value = months[mi];
      opt.textContent = months[mi];
      sel.appendChild(opt);
    }
    var curMonth = cpiMonthOf(t);
    CPI_MONTH.value = curMonth;
    sel.value = curMonth;
    mlab.appendChild(sel);
    lg.appendChild(mlab);
    lg.appendChild(el("span", "em-unit", "单位：% · 底色越深幅度越大（红=上涨，蓝=下降）"));
    wrap.appendChild(lg);

    var table = el("table", "ep-table ind-ep-table cpi-ep-table");
    var thead = el("thead");
    var hr = el("tr", "ep-hr1");
    hr.appendChild(el("th", "ind-th-name", "指标"));
    var valTh = el("th", "ind-th-amt", "环比");
    hr.appendChild(valTh);
    thead.appendChild(hr);
    table.appendChild(thead);
    var tbody = el("tbody");
    table.appendChild(tbody);
    wrap.appendChild(table);

    var HOT = [248, 105, 107], COLD = [88, 136, 196];
    function fixed(v, dec) {
      var s2 = Number(v).toFixed(dec);
      return /^-0(\.0+)?$/.test(s2) ? s2.slice(1) : s2;
    }
    function p92(arr) {
      if (!arr.length) return 0;
      arr.sort(function (a, b) { return a - b; });
      return arr[Math.max(0, Math.floor((arr.length - 1) * 0.92))];
    }
    function signed(v) { return (v > 0 ? "+" : "") + Number(v).toFixed(1) + "%"; }

    function render(idx) {
      if (idx < 0 || idx >= months.length) return;
      var date = months[idx];
      capLeft.textContent = "CPI 分项 · " + date + " 当月环比";
      valTh.textContent = "环比（" + date + "）";
      var head = t.rows[0] || {};
      var hv = head.mom ? head.mom[idx] : null;
      var hy = head.yoy ? head.yoy[idx] : null;
      capRight.textContent = "CPI 环比 " + (hv == null ? "—" : signed(hv)) +
        " · 同比 " + (hy == null ? "—" : signed(hy));

      var pos = [], neg = [];
      t.rows.forEach(function (r) {
        var v = r.mom ? r.mom[idx] : null;
        if (typeof v === "number" && isFinite(v)) {
          if (v > 0) pos.push(v); else if (v < 0) neg.push(-v);
        }
      });
      var capP = Math.max(0.2, Math.min(3, p92(pos) || 0.5));
      var capN = Math.max(0.2, Math.min(3, p92(neg) || 0.5));

      tbody.innerHTML = "";
      t.rows.forEach(function (r) {
        var tr = el("tr");
        tr.appendChild(el("td", "it-name cpi-name cpi-lv-" + (r.level || "item"), r.name));
        var v = r.mom ? r.mom[idx] : null;
        var vc = el("td", "num ep-v cpi-val");
        if (typeof v === "number" && isFinite(v)) {
          vc.textContent = fixed(v, 1) + "%";
          if (v !== 0) {
            var t2 = Math.pow(Math.min(1, Math.abs(v) / (v > 0 ? capP : capN)), 0.7);
            var col = v >= 0 ? HOT : COLD;
            var rr = Math.round(255 + (col[0] - 255) * t2);
            var gg = Math.round(255 + (col[1] - 255) * t2);
            var bb = Math.round(255 + (col[2] - 255) * t2);
            vc.style.cssText = "background:rgb(" + rr + "," + gg + "," + bb + ");" +
              (t2 >= 0.72 ? "color:#fff;" : "");
          } else {
            vc.style.color = "#8a919e";
          }
          vc.title = r.name + " " + date + " 环比：" + signed(v);
        } else {
          vc.textContent = "—";
        }
        tr.appendChild(vc);
        tbody.appendChild(tr);
      });
    }

    sel.addEventListener("change", function () {
      setCpiMonth(sel.value);
    });
    onCpiMonth(function (m) {
      if (sel.value !== m) sel.value = m;
      var i2 = months.indexOf(m);
      if (i2 >= 0) render(i2);
    });
    render(months.indexOf(curMonth));
    return wrap;
  }

  function buildCpiTableCard(chart) {
    var card = el("section", "card ind-card cpi-card");
    card.dataset.chartId = chart.id;

    var head = el("div", "card-head");
    head.appendChild(el("div", "card-id", chart.id));
    var tw = el("div", "card-title-wrap");
    tw.appendChild(el("h2", "card-title", chart.title));
    tw.appendChild(el("div", "card-sub", chart.subtitle || ""));
    head.appendChild(tw);
    card.appendChild(head);

    if (CPI_TABLE && CPI_TABLE.rows) {
      var scroll = el("div", "ind-table-scroll");
      scroll.appendChild(buildCpiTable(CPI_TABLE));
      card.appendChild(scroll);
    } else {
      var empty = el("div", "placeholder-body");
      empty.appendChild(el("div", "placeholder-text", "暂无 CPI 数据，请先运行 build_data.py"));
      card.appendChild(empty);
    }

    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "src", "数据来源：" + (chart.source || "—")));
    if (chart.note) foot.appendChild(el("span", "note", chart.note));
    if (chart.channel) foot.appendChild(el("span", "channel", chart.channel));
    var last = CPI_TABLE ? CPI_TABLE.date : "";
    foot.appendChild(el("span", "latest num", "最新 " + last));
    card.dataset.latest = last;
    card.appendChild(foot);
    return card;
  }

  /* 中国通胀 · CPI 分项同比表（图 24）：指标 | 当月同比 | 上月同比 | 变化。
     与图 22 共用所选月份；当月/上月用红蓝热力（同一色阶），变化用 0 居中数据条。 */
  function buildCpiYoyTable(t) {
    var wrap = el("div", "ind-table-wrap cpi-yoy-wrap");
    var months = t.months || [];
    if (!months.length) return wrap;

    var cap = el("div", "ind-table-cap");
    var capLeft = el("span", "");
    var capRight = el("span", "ind-total");
    cap.appendChild(capLeft);
    cap.appendChild(capRight);
    wrap.appendChild(cap);

    var lg = el("div", "em-toolbar ind-toolbar");
    var mlab = el("label", "em-month-label");
    mlab.appendChild(el("span", "", "月份"));
    var sel = el("select", "pmi-select em-month-select");
    for (var mi = months.length - 1; mi >= 0; mi--) {
      var opt = el("option");
      opt.value = months[mi];
      opt.textContent = months[mi];
      sel.appendChild(opt);
    }
    var curMonth = cpiMonthOf(t);
    CPI_MONTH.value = curMonth;
    sel.value = curMonth;
    mlab.appendChild(sel);
    lg.appendChild(mlab);

    var lgx = el("span", "em-legend ind-legend");
    lgx.appendChild(el("span", "ep-lg-cap", "负"));
    lgx.appendChild(el("span", "em-lg-bar ep-lg-bar"));
    lgx.appendChild(el("span", "ep-lg-cap", "正"));
    lgx.appendChild(el("span", "ep-bar-sample"));
    lgx.appendChild(el("span", "ep-lg-cap", "变化（当月−上月）"));
    lg.appendChild(lgx);
    lg.appendChild(el("span", "em-unit", "单位：% · 底色=同比 · 条=变化"));
    wrap.appendChild(lg);

    var table = el("table", "ep-table ind-ep-table cpi-ep-table cpi-yoy-table");
    var thead = el("thead");
    var hr = el("tr", "ep-hr1");
    hr.appendChild(el("th", "ind-th-name", "指标"));
    var thCur = el("th", "ind-th-amt", "当月");
    var thPrev = el("th", "ind-th-amt", "上月");
    var thChg = el("th", "ind-th-amt ind-th-chg", "变化");
    hr.appendChild(thCur);
    hr.appendChild(thPrev);
    hr.appendChild(thChg);
    thead.appendChild(hr);
    table.appendChild(thead);
    var tbody = el("tbody");
    table.appendChild(tbody);
    wrap.appendChild(table);

    var HOT = [248, 105, 107], COLD = [88, 136, 196];
    function fixed(v, dec) {
      var s2 = Number(v).toFixed(dec);
      return /^-0(\.0+)?$/.test(s2) ? s2.slice(1) : s2;
    }
    function p92(arr) {
      if (!arr.length) return 0;
      arr.sort(function (a, b) { return a - b; });
      return arr[Math.max(0, Math.floor((arr.length - 1) * 0.92))];
    }
    function signed(v) { return (v > 0 ? "+" : "") + Number(v).toFixed(1) + "%"; }

    function render(idx) {
      if (idx < 0 || idx >= months.length) return;
      var date = months[idx];
      var prev = idx > 0 ? months[idx - 1] : null;
      capLeft.textContent = "CPI 分项 · " + date + " 同比";
      thCur.textContent = "当月（" + date + "）";
      thPrev.textContent = "上月（" + (prev || "—") + "）";
      var head = t.rows[0] || {};
      var hv = head.yoy ? head.yoy[idx] : null;
      var hp = (idx > 0 && head.yoy) ? head.yoy[idx - 1] : null;
      capRight.textContent = "CPI 同比 " + (hv == null ? "—" : signed(hv)) +
        " · 上月 " + (hp == null ? "—" : signed(hp));

      // 热力色阶：当月与上月共用（按正、负幅度各自 92 分位），上下两列的冷暖可直接比较
      var pos = [], neg = [];
      t.rows.forEach(function (r) {
        if (!r.yoy) return;
        [r.yoy[idx], idx > 0 ? r.yoy[idx - 1] : null].forEach(function (v) {
          if (typeof v === "number" && isFinite(v)) {
            if (v > 0) pos.push(v); else if (v < 0) neg.push(-v);
          }
        });
      });
      var capP = Math.max(0.5, Math.min(10, p92(pos) || 1));
      var capN = Math.max(0.5, Math.min(10, p92(neg) || 1));

      var chgAbs = [];
      t.rows.forEach(function (r) {
        if (!r.yoy) return;
        var c = r.yoy[idx], p2 = idx > 0 ? r.yoy[idx - 1] : null;
        if (typeof c === "number" && typeof p2 === "number" && isFinite(c) && isFinite(p2)) {
          chgAbs.push(Math.abs(c - p2));
        }
      });
      var chgCap = Math.max(0.2, Math.min(3, p92(chgAbs) || 0.5));

      function yoyCell(v, tip) {
        var td = el("td", "num ep-v cpi-yoy-val");
        if (typeof v !== "number" || !isFinite(v)) {
          td.textContent = "—";
          td.title = tip + "：—";
          return td;
        }
        td.textContent = fixed(v, 1) + "%";
        if (v !== 0) {
          var t2 = Math.pow(Math.min(1, Math.abs(v) / (v > 0 ? capP : capN)), 0.7);
          var col = v >= 0 ? HOT : COLD;
          var rr = Math.round(255 + (col[0] - 255) * t2);
          var gg = Math.round(255 + (col[1] - 255) * t2);
          var bb = Math.round(255 + (col[2] - 255) * t2);
          td.style.cssText = "background:rgb(" + rr + "," + gg + "," + bb + ");" +
            (t2 >= 0.72 ? "color:#fff;" : "");
        } else {
          td.style.color = "#8a919e";
        }
        td.title = tip + "：" + signed(v);
        return td;
      }

      function chgCell(d, tip) {
        if (d === null || d === undefined || !isFinite(d)) {
          var td0 = el("td", "num ep-chg", "—");
          td0.title = tip + "：—";
          return td0;
        }
        var td = el("td", "num ep-chg");
        var w = Math.max(1, Math.min(100, Math.abs(d) / chgCap * 100));
        var bar = el("span", "ep-bar " + (d >= 0 ? "ep-bar-pos" : "ep-bar-neg"));
        bar.style.width = (w / 2).toFixed(2) + "%";
        td.appendChild(bar);
        td.appendChild(el("span", "ep-bar-txt", fixed(d, 1) + "%"));
        td.title = tip + "：" + (d > 0 ? "+" : "") + d.toFixed(2) + "pp";
        return td;
      }

      tbody.innerHTML = "";
      t.rows.forEach(function (r) {
        var tr = el("tr");
        tr.appendChild(el("td", "it-name cpi-name cpi-lv-" + (r.level || "item"), r.name));
        var cur = r.yoy ? r.yoy[idx] : null;
        var prv = (idx > 0 && r.yoy) ? r.yoy[idx - 1] : null;
        tr.appendChild(yoyCell(cur, r.name + " · " + date + " 同比"));
        tr.appendChild(yoyCell(prv, r.name + " · " + (prev || "上月") + " 同比"));
        var d = (typeof cur === "number" && typeof prv === "number" &&
                 isFinite(cur) && isFinite(prv)) ? cur - prv : null;
        tr.appendChild(chgCell(d, r.name + " · 同比变化"));
        tbody.appendChild(tr);
      });
    }

    sel.addEventListener("change", function () { setCpiMonth(sel.value); });
    onCpiMonth(function (m) {
      if (sel.value !== m) sel.value = m;
      var i2 = months.indexOf(m);
      if (i2 >= 0) render(i2);
    });
    render(months.indexOf(curMonth));
    return wrap;
  }

  function buildCpiYoyTableCard(chart) {
    var card = el("section", "card ind-card cpi-card cpi-yoy-card");
    card.dataset.chartId = chart.id;

    var head = el("div", "card-head");
    head.appendChild(el("div", "card-id", chart.id));
    var tw = el("div", "card-title-wrap");
    tw.appendChild(el("h2", "card-title", chart.title));
    tw.appendChild(el("div", "card-sub", chart.subtitle || ""));
    head.appendChild(tw);
    card.appendChild(head);

    if (CPI_TABLE && CPI_TABLE.rows) {
      var scroll = el("div", "ind-table-scroll");
      scroll.appendChild(buildCpiYoyTable(CPI_TABLE));
      card.appendChild(scroll);
    } else {
      var empty = el("div", "placeholder-body");
      empty.appendChild(el("div", "placeholder-text", "暂无 CPI 数据，请先运行 build_data.py"));
      card.appendChild(empty);
    }

    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "src", "数据来源：" + (chart.source || "—")));
    if (chart.note) foot.appendChild(el("span", "note", chart.note));
    if (chart.channel) foot.appendChild(el("span", "channel", chart.channel));
    var last = CPI_TABLE ? CPI_TABLE.date : "";
    foot.appendChild(el("span", "latest num", "最新 " + last));
    card.dataset.latest = last;
    card.appendChild(foot);
    return card;
  }

  /* 中国通胀 · 单一分项同比历史走势（图 25）：下拉选择 41 项中的任一项，画其同比历史曲线。 */
  function buildCpiYoyHistoryOption(chart) {
    var t = CPI_TABLE;
    if (!t || !t.rows || !t.months || !t.months.length) {
      return { title: { text: "暂无 CPI 数据", left: "center", top: "middle",
        textStyle: { color: "#949ba6", fontSize: 12, fontWeight: "normal" } } };
    }
    var key = cpiYoyKeyOf(chart);
    var row = null;
    t.rows.forEach(function (r) { if (r.key === key) row = r; });
    if (!row) row = t.rows[0];
    var months = t.months, yoy = row.yoy || [];
    var start = 0;
    while (start < months.length && (typeof yoy[start] !== "number" || !isFinite(yoy[start]))) start++;
    if (start >= months.length) start = 0;
    var xs = [], ys = [];
    for (var i = start; i < months.length; i++) {
      xs.push(months[i]);
      ys.push(typeof yoy[i] === "number" && isFinite(yoy[i]) ? yoy[i] : null);
    }
    var LINE = "#c8362f";
    return {
      animationDuration: 480,
      textStyle: { fontFamily: FONT },
      grid: { left: 8, right: 20, top: 26, bottom: 44, containLabel: true },
      tooltip: {
        trigger: "axis",
        position: tooltipPos,
        backgroundColor: "rgba(255,255,255,.98)",
        borderColor: "#e2e5ea", borderWidth: 1, padding: [9, 12],
        textStyle: { color: "#1a1f29", fontSize: 12 },
        extraCssText: "box-shadow:0 6px 20px rgba(20,28,45,.10);border-radius:8px;",
        axisPointer: { type: "line", lineStyle: { color: "#c3cbd8", width: 1, type: "dashed" } },
        formatter: function (params) {
          if (!params || !params.length) return "";
          var p0 = params[0];
          if (p0.value === null || p0.value === undefined) return "";
          return '<div style="font-size:12px;font-weight:600;color:#1a1f29">' + p0.axisValue + "</div>" +
            '<div style="display:flex;gap:16px;justify-content:space-between;margin-top:3px">' +
            '<span style="color:#5f6773">' + p0.marker + row.name + " 同比</span>" +
            '<span style="font-weight:600;font-variant-numeric:tabular-nums">' + fmt(p0.value, 1) +
            '<span style="color:#949ba6;font-weight:400;font-size:11px"> %</span></span></div>';
        }
      },
      xAxis: {
        type: "category", data: xs, boundaryGap: false,
        axisLine: { lineStyle: { color: "#e2e5ea" } }, axisTick: { show: false },
        axisLabel: { color: "#949ba6", fontSize: 11, margin: 10 },
        splitLine: { show: false }
      },
      yAxis: {
        type: "value", scale: true,
        axisLine: { show: false }, axisTick: { show: false },
        axisLabel: { color: "#949ba6", fontSize: 11,
          formatter: function (v) { return (v > 0 ? "+" : "") + v + "%"; } },
        splitLine: { lineStyle: { color: "#eef0f4" } }
      },
      dataZoom: [
        { type: "inside", start: 0, end: 100, throttle: 60 },
        { type: "slider", start: 0, end: 100, height: 16, bottom: 4,
          borderColor: "transparent", backgroundColor: "#f6f7fa",
          fillerColor: "rgba(30,75,143,.13)", handleSize: "90%",
          handleStyle: { color: "#fff", borderColor: "#aab4c4", borderWidth: 1 },
          moveHandleSize: 5, moveHandleStyle: { color: "#c9d1de" },
          dataBackground: { lineStyle: { color: "#c2cad6", width: 1 }, areaStyle: { color: "#eceff5" } },
          selectedDataBackground: { lineStyle: { color: "#6f8ab5", width: 1 }, areaStyle: { color: "rgba(30,75,143,.14)" } },
          textStyle: { color: "#a4abb6", fontSize: 10 }, brushSelect: false }
      ],
      series: [{
        name: row.name + " 同比",
        type: "line", data: ys,
        symbol: "circle", symbolSize: 5, showSymbol: false,
        smooth: 0.15, connectNulls: false,
        lineStyle: { color: LINE, width: 2.2 },
        itemStyle: { color: LINE },
        areaStyle: {
          color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [{ offset: 0, color: "rgba(200,54,47,.16)" },
                         { offset: 1, color: "rgba(200,54,47,.01)" }] }
        },
        markLine: {
          silent: true, symbol: "none", animation: false,
          lineStyle: { color: "#c3cbd8", type: "dashed", width: 1 },
          label: { show: false }, data: [{ yAxis: 0 }]
        }
      }]
    };
  }

  function buildCpiYoyHistoryCard(chart) {
    var card = el("section", "card cpi-yoy-hist-card");
    card.dataset.chartId = chart.id;

    var head = el("div", "card-head");
    head.appendChild(el("div", "card-id", chart.id));
    var tw = el("div", "card-title-wrap");
    tw.appendChild(el("h2", "card-title", chart.title));
    tw.appendChild(el("div", "card-sub", chart.subtitle || ""));
    head.appendChild(tw);
    card.appendChild(head);

    var t = CPI_TABLE;
    var rows = (t && t.rows) || [];
    var curKey = cpiYoyKeyOf(chart);

    var bar = el("div", "em-toolbar cpi-yoy-toolbar");
    var mlab = el("label", "em-month-label");
    mlab.appendChild(el("span", "", "分项"));
    var sel = el("select", "pmi-select em-month-select cpi-yoy-select");
    var grp = null;
    rows.forEach(function (r) {
      if (r.level === "group") {
        grp = document.createElement("optgroup");
        grp.label = r.name;
        sel.appendChild(grp);
        var og = document.createElement("option");
        og.value = r.key;
        og.textContent = r.name;
        grp.appendChild(og);
      } else {
        if (!grp) {
          grp = document.createElement("optgroup");
          grp.label = "总量与主要分类";
          sel.appendChild(grp);
        }
        var o = document.createElement("option");
        o.value = r.key;
        o.textContent = r.name;
        grp.appendChild(o);
      }
    });
    if (!rows.some(function (r) { return r.key === curKey; })) curKey = rows.length ? rows[0].key : "";
    sel.value = curKey;
    mlab.appendChild(sel);
    bar.appendChild(mlab);
    bar.appendChild(el("span", "em-unit", "单位：% · 同比走势（自该项有数据的首月起）"));
    card.appendChild(bar);

    var chartDiv = el("div", "chart cpi-yoy-hist-chart");
    chartDiv.id = "chart-" + chart.id;
    card.appendChild(chartDiv);

    sel.addEventListener("change", function () {
      CPI_YOY_ITEM.set(chart.id, sel.value);
      var inst = instances.get(chart.id);
      if (inst) inst.setOption(buildCpiYoyHistoryOption(chart), true);
    });

    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "src", "数据来源：" + (chart.source || "—")));
    if (chart.note) foot.appendChild(el("span", "note", chart.note));
    if (chart.channel) foot.appendChild(el("span", "channel", chart.channel));
    var last = t ? t.date : "";
    foot.appendChild(el("span", "latest num", "最新 " + last));
    card.dataset.latest = last;
    card.appendChild(foot);
    return card;
  }

  /* 中国通胀 · CPI 分项环比季节性（图 23）：与图 22 并排、共用所选月份。
     每行一个分项：柱=当月环比（红涨蓝跌），圆点=过去 10 年同月环比，看当月值在历史同期中的位置。 */
  function buildCpiSeasonOption(chart) {
    var t = CPI_TABLE;
    if (!t || !t.rows || !t.months || !t.months.length) {
      return { title: { text: "暂无 CPI 数据", left: "center", top: "middle",
        textStyle: { color: "#949ba6", fontSize: 12, fontWeight: "normal" } } };
    }
    var rows = t.rows, months = t.months;
    var cur = cpiMonthOf(t);
    var idx = months.indexOf(cur);
    if (idx < 0) idx = months.length - 1;
    var mnum = parseInt(cur.slice(5, 7), 10);
    var HOT = "#ef6a6c", COLD = "#5888c4", NIL = "#b8c0cc";

    function rawDot(name, pv, ri, yr, ym) {
      return { name: name, value: [pv, ri, yr, pv], year: yr, month: ym, real: pv };
    }
    var barData = [], dots = [], all = [];
    rows.forEach(function (r, ri) {
      var v = r.mom ? r.mom[idx] : null;
      var ok = (typeof v === "number" && isFinite(v));
      if (ok) all.push(v);
      barData.push({
        name: r.name, value: [ok ? v : null, ri],
        itemStyle: { color: ok ? "#1a1f29" : NIL }
      });
      for (var k = 1; k <= 10; k++) {
        var j = idx - k * 12;
        if (j < 0) break;
        var pv = r.mom ? r.mom[j] : null;
        if (typeof pv !== "number" || !isFinite(pv)) continue;
        all.push(pv);
        dots.push(rawDot(r.name, pv, ri, parseInt(months[j].slice(0, 4), 10), months[j]));
      }
    });

    // 稳健横轴：按 |值| 的 96 分位定对称范围（至少覆盖当月最大幅度），
    // 避免个别年份的极端值（如鲜菜 -13%）把主体尺度压扁；超范围的点折叠成边缘三角。
    var absv = all.map(function (x) { return Math.abs(x); }).sort(function (a2, b2) { return a2 - b2; });
    var p96 = absv.length ? absv[Math.min(absv.length - 1, Math.floor((absv.length - 1) * 0.96))] : 1;
    var maxCur = 0;
    barData.forEach(function (d) {
      if (typeof d.value[0] === "number") maxCur = Math.max(maxCur, Math.abs(d.value[0]));
    });
    var cap = Math.max(2, Math.ceil(Math.max(p96, maxCur + 0.35)));
    if (cap > 6) cap = Math.ceil(cap / 2) * 2;      // 大跨度取偶数，刻度步长 2
    var xstep = cap > 6 ? 2 : 1;
    var xmin = -cap, xmax = cap;
    dots.forEach(function (d) {
      var rv = d.real !== undefined ? d.real : d.value[0];
      if (rv > cap) {
        d.value[0] = cap; d.ov = 1; d.symbol = "triangle"; d.symbolRotate = 90; d.symbolSize = 8;
        d.itemStyle = { color: "rgba(120,137,163,.66)" };
      } else if (rv < -cap) {
        d.value[0] = -cap; d.ov = -1; d.symbol = "triangle"; d.symbolRotate = -90; d.symbolSize = 8;
        d.itemStyle = { color: "rgba(120,137,163,.66)" };
      }
    });

    function pct(v) {
      var s2 = Number(v).toFixed(1);
      if (/^-0(\.0+)?$/.test(s2)) s2 = s2.slice(1);
      return (v > 0 ? "+" : "") + s2 + "%";
    }
    function colOf(v) { return v > 0 ? HOT : (v < 0 ? COLD : "#8a919e"); }

    return {
      animationDuration: 420,
      textStyle: { fontFamily: FONT },
      grid: { left: 10, right: 26, top: 10, bottom: 28, containLabel: true },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow", shadowStyle: { color: "rgba(30,75,143,.055)" } },
        position: tooltipPos,
        backgroundColor: "rgba(255,255,255,.98)",
        borderColor: "#e2e5ea", borderWidth: 1, padding: [9, 12],
        textStyle: { color: "#1a1f29", fontSize: 12 },
        extraCssText: "box-shadow:0 6px 20px rgba(20,28,45,.10);border-radius:8px;max-width:330px;",
        formatter: function (params) {
          if (!params || !params.length) return "";
          var ri = -1;
          params.forEach(function (pp) {
            if (pp.seriesName === "当月环比" && pp.value && typeof pp.value[1] === "number") ri = pp.value[1];
          });
          if (ri < 0 && params[0].value && typeof params[0].value[1] === "number") ri = params[0].value[1];
          var r = rows[ri];
          if (!r) return "";
          var v = r.mom ? r.mom[idx] : null;
          var ok = (typeof v === "number" && isFinite(v));
          var head = '<div style="font-size:12px;font-weight:600;color:#1a1f29">' + r.name +
            '<span style="font-weight:400;color:#949ba6"> · ' + cur + "</span></div>";
          var now = '<div style="display:flex;gap:16px;justify-content:space-between;align-items:baseline;margin-top:5px">' +
            '<span style="color:#5f6773"><span style="display:inline-block;width:3px;height:11px;vertical-align:-1px;margin-right:6px;background:' +
            (ok ? "#1a1f29" : NIL) + '"></span>当月环比</span>' +
            '<span style="font-weight:700;font-size:14px;color:' + (ok ? colOf(v) : "#8a919e") + '">' +
            (ok ? pct(v) : "—") + "</span></div>";
          var hist = [];
          for (var k = 1; k <= 10; k++) {
            var j = idx - k * 12;
            if (j < 0) break;
            var pv = r.mom ? r.mom[j] : null;
            if (typeof pv !== "number" || !isFinite(pv)) continue;
            hist.push({ year: parseInt(months[j].slice(0, 4), 10), v: pv });
          }
          var body = "";
          if (hist.length) {
            var vs = hist.map(function (x) { return x.v; });
            var avg = vs.reduce(function (a, b) { return a + b; }, 0) / vs.length;
            var mn = Math.min.apply(null, vs), mx = Math.max.apply(null, vs);
            body = '<div style="margin-top:7px;padding-top:6px;border-top:1px solid #eef0f4">' +
              '<div style="font-size:11px;color:#949ba6;margin-bottom:3px">过去 ' + hist.length +
              " 年同期（" + mnum + " 月）</div>" +
              '<div style="display:grid;grid-template-columns:repeat(2,auto);column-gap:18px;row-gap:2px;font-size:11.5px">' +
              hist.map(function (x) {
                return '<span style="display:flex;justify-content:space-between;gap:10px">' +
                  '<span style="color:#949ba6">' + x.year + "</span>" +
                  '<span style="font-variant-numeric:tabular-nums;font-weight:600;color:' + colOf(x.v) + '">' + pct(x.v) + "</span></span>";
              }).join("") + "</div>" +
              '<div style="margin-top:5px;font-size:11px;color:#949ba6">区间 ' + pct(mn) + " ~ " + pct(mx) +
              " · 均值 " + pct(avg) + "</div></div>";
          }
          return head + now + body;
        }
      },
      xAxis: {
        type: "value", min: xmin, max: xmax, interval: xstep,
        axisLine: { show: false }, axisTick: { show: false },
        axisLabel: { color: "#949ba6", fontSize: 10.5,
          formatter: function (v) { return (v > 0 ? "+" : "") + v + "%"; } },
        splitLine: { lineStyle: { color: "#eef0f4" } }
      },
      yAxis: {
        type: "category", inverse: true,
        data: rows.map(function (r) { return r.name; }),
        axisLine: { show: false }, axisTick: { show: false },
        splitLine: { show: true, lineStyle: { color: "#f4f6f9" } },
        axisLabel: {
          interval: 0, margin: 10,
          formatter: function (name, i) {
            var r = rows[i] || {};
            if (r.level === "total") return "{t|" + name + "}";
            if (r.level === "group") return "{g|" + name + "}";
            return "{i|　" + name + "}";
          },
          rich: {
            t: { color: "#141a24", fontWeight: 700, fontSize: 12 },
            g: { color: "#2a3240", fontWeight: 600, fontSize: 11.5 },
            i: { color: "#4a5361", fontWeight: 400, fontSize: 11 }
          }
        }
      },
      series: [
        {
          name: "当月环比", type: "scatter", z: 10,
          symbol: "rect", symbolSize: [3, 13],
          itemStyle: { color: "#1a1f29" },
          data: barData,
          emphasis: { scale: 1.15 },
          markLine: {
            silent: true, symbol: "none", animation: false,
            lineStyle: { color: "#c3cbd8", type: "dashed", width: 1 },
            label: { show: false }, data: [{ xAxis: 0 }]
          }
        },
        {
          name: "过去10年同期", type: "scatter", z: 3,
          symbol: "circle", symbolSize: 8,
          itemStyle: { color: "rgba(118,135,161,.56)", borderColor: "rgba(255,255,255,.92)", borderWidth: 1 },
          data: dots,
          emphasis: { scale: 1.5, itemStyle: { color: "#6d7f9b", opacity: 1 } }
        }
      ]
    };
  }

  function buildCpiSeasonCard(chart) {
    var card = el("section", "card cpi-season-card");
    card.dataset.chartId = chart.id;

    var head = el("div", "card-head");
    head.appendChild(el("div", "card-id", chart.id));
    var tw = el("div", "card-title-wrap");
    tw.appendChild(el("h2", "card-title", chart.title));
    tw.appendChild(el("div", "card-sub", chart.subtitle || ""));
    head.appendChild(tw);
    card.appendChild(head);

    var t = CPI_TABLE;
    var months = (t && t.months) || [];
    var cur = cpiMonthOf(t) || "";

    var bar = el("div", "em-toolbar cpi-sea-toolbar");
    var mlab = el("label", "em-month-label");
    mlab.appendChild(el("span", "", "月份"));
    var sel = el("select", "pmi-select em-month-select");
    for (var i = months.length - 1; i >= 0; i--) {
      var opt = el("option");
      opt.value = months[i];
      opt.textContent = months[i];
      sel.appendChild(opt);
    }
    sel.value = cur;
    mlab.appendChild(sel);
    bar.appendChild(mlab);

    var legend = el("span", "cpi-sea-legend");
    legend.innerHTML =
      '<span class="cpi-lg-item"><span class="cpi-lg-tick"></span>当月环比</span>' +
      '<span class="cpi-lg-item"><span class="cpi-lg-dot"></span>过去10年同期（同月）</span>';
    bar.appendChild(legend);
    bar.appendChild(el("span", "em-unit", "单位：% · 竖杠=当月环比，圆点=过去10年同月"));
    card.appendChild(bar);

    var chartDiv = el("div", "chart cpi-season-chart");
    chartDiv.id = "chart-" + chart.id;
    card.appendChild(chartDiv);

    sel.addEventListener("change", function () { setCpiMonth(sel.value); });
    onCpiMonth(function (m) {
      if (sel.value !== m) sel.value = m;
      var inst = instances.get(chart.id);
      if (inst) inst.setOption(buildCpiSeasonOption(chart), true);
    });

    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "src", "数据来源：" + (chart.source || "—")));
    if (chart.note) foot.appendChild(el("span", "note", chart.note));
    if (chart.channel) foot.appendChild(el("span", "channel", chart.channel));
    var last = t ? t.date : "";
    foot.appendChild(el("span", "latest num", "最新 " + last));
    card.dataset.latest = last;
    card.appendChild(foot);
    return card;
  }

  /* 纯表格卡：与图 13 并排的独立卡片，自己有标题/脚注，不渲染 ECharts。
     表格区限高并内部滚动，避免 36 行把整行网格撑得过高。 */
  /* 出口看板占位卡：框架已注册，数据未接入时显示占位说明，
     不创建 ECharts 实例（与纯表格卡同样跳过图表初始化）。 */
  /* 出口看板 图18：产品×国别交叉矩阵。
     行=产品、列=国别，单元格为当月出口金额同比（%，由 build_export.py 从 DB 计算）。
     纯表格卡，不创建 ECharts 实例；表格上方下拉可切换月份，默认最新月。 */
  function buildExportMatrixCard(chart) {
    var card = el("section", "card em-card");
    card.dataset.chartId = chart.id;

    var head = el("div", "card-head");
    head.appendChild(el("div", "card-id", chart.id));
    var tw = el("div", "card-title-wrap");
    tw.appendChild(el("h2", "card-title", chart.title));
    tw.appendChild(el("div", "card-sub", chart.subtitle || ""));
    head.appendChild(tw);
    card.appendChild(head);

    if (!EXPORT || !EXPORT.months || !EXPORT.months.length) {
      var empty = el("div", "placeholder-body");
      empty.appendChild(el("div", "placeholder-text", "暂无出口矩阵数据，请先运行 build_export.py"));
      card.appendChild(empty);
      return card;
    }

    var months = EXPORT.months;
    var latest = (EXPORT.meta && EXPORT.meta.latestMonth) || months[months.length - 1];
    var regions = EXPORT.regions || [];
    var products = EXPORT.products || [];

    var bar = el("div", "em-toolbar");
    var mLab = el("label", "em-month-label");
    mLab.appendChild(el("span", "", "口径"));
    var mSel = el("select", "pmi-select em-month-select em-mode-select");
    [["cur", "当月"], ["cum", "累计"]].forEach(function (kv) {
      var o = el("option");
      o.value = kv[0];
      o.textContent = kv[1];
      mSel.appendChild(o);
    });
    mSel.value = "cur";
    mLab.appendChild(mSel);
    bar.appendChild(mLab);
    var lab = el("label", "em-month-label");
    lab.appendChild(el("span", "", "月份"));
    var sel = el("select", "pmi-select em-month-select");
    for (var i = months.length - 1; i >= 0; i--) {
      var opt = el("option");
      opt.value = months[i];
      opt.textContent = months[i];
      sel.appendChild(opt);
    }
    sel.value = latest;
    lab.appendChild(sel);
    bar.appendChild(lab);
    var periodEl = el("span", "em-period", latest + " 当月同比");
    bar.appendChild(periodEl);

    // 热力图图例：绿(负)→浅→红(正)，刻度随当月分位上限动态更新
    var legend = el("span", "em-legend");
    var lgMin = el("span", "num", "-");
    var lgBar = el("span", "em-lg-bar");
    var lgMax = el("span", "num", "+");
    legend.appendChild(lgMin);
    legend.appendChild(lgBar);
    legend.appendChild(lgMax);
    bar.appendChild(legend);
    var unitEl = el("span", "em-unit", "单位：% · 当月出口额同比（冷蓝=下降，暖红=增长，底色越深幅度越大）");
    bar.appendChild(unitEl);
    card.appendChild(bar);

    var scroll = el("div", "em-table-scroll");
    var table = el("table", "em-table");
    var thead = el("thead");
    var hr = el("tr");
    hr.appendChild(el("th", "em-th-prod", "产品 \\ 国别"));
    hr.appendChild(el("th", "em-th-total", "总出口"));
    regions.forEach(function (r) { hr.appendChild(el("th", "", r)); });
    thead.appendChild(hr);
    table.appendChild(thead);
    var tbody = el("tbody");
    table.appendChild(tbody);
    scroll.appendChild(table);
    card.appendChild(scroll);

    function renderMonth(m, mode) {
      tbody.innerHTML = "";
      var isCum = mode === "cum";
      var src = (isCum ? EXPORT.matrixCum : EXPORT.matrix) || {};
      var md = src[m] || {};
      var modeTxt = isCum ? "累计同比" : "当月同比";
      if (unitEl) unitEl.textContent = "单位：% · " + (isCum ? "年初至当月累计出口额同比" : "当月出口额同比") +
        "（冷蓝=下降，暖红=增长，底色越深幅度越大）";
      // 参考 Excel 热力图：正负两侧各自取 92 分位作为色阶饱和点（不对称，贴合出口增速右偏分布），
      // 中位幅值即可呈现清晰粉/蓝，极端值封顶为纯红/纯蓝；0.9 次幂轻提小幅值辨识度。
      var posVals = [], negVals = [];
      function pushV(v) {
        if (typeof v !== "number" || !isFinite(v)) return;
        if (v >= 0) posVals.push(v); else negVals.push(-v);
      }
      pushV(md.total);
      (md.regions || []).forEach(pushV);
      (md.products || []).forEach(pushV);
      (md.cells || []).forEach(function (row) { if (row) row.forEach(pushV); });
      posVals.sort(function (a, b) { return a - b; });
      negVals.sort(function (a, b) { return a - b; });
      function p92(arr, dft) {
        if (!arr.length) return dft;
        return arr[Math.max(0, Math.floor((arr.length - 1) * 0.92))];
      }
      var posCap = Math.max(50, Math.min(160, p92(posVals, 110)));
      var negCap = Math.max(30, Math.min(90, p92(negVals, 50)));
      if (lgMin) lgMin.textContent = "-" + Math.round(negCap) + "%";
      if (lgMax) lgMax.textContent = "+" + Math.round(posCap) + "%";

      // 冷热色阶：白 → 冷蓝(负值) / 白 → 珊瑚红(正值)，取 Excel 红蓝双色阶观感。
      // 色阶对所有单元格统一，总出口行/列不额外加深，仅靠边框（行上下、列左右）突出十字
      var HOT = [248, 105, 107], COLD = [88, 136, 196];
      function heatPaint(v) {
        if (typeof v !== "number" || !isFinite(v)) return null;
        var cap = v >= 0 ? posCap : negCap;
        var t = Math.pow(Math.min(1, Math.abs(v) / cap), 0.9);
        var c = v >= 0 ? HOT : COLD;
        var r = Math.round(255 + (c[0] - 255) * t);
        var g = Math.round(255 + (c[1] - 255) * t);
        var b = Math.round(255 + (c[2] - 255) * t);
        return { bg: "background:rgb(" + r + "," + g + "," + b + ");", white: t >= 0.72 };
      }
      function valCell(v, tip, extraCls, boost) {
        if (v === null || v === undefined) return el("td", "num em-na" + (extraCls ? " " + extraCls : ""), "—");
        var cls = v > 0 ? "up" : (v < 0 ? "down" : "");
        var txt = (v > 0 ? "+" : "") + Number(v).toFixed(1);
        var td = el("td", "num em-val " + cls + (extraCls ? " " + extraCls : ""), txt);
        var paint = heatPaint(v);
        if (paint) td.style.cssText = paint.bg + (paint.white ? "color:#fff;" : "");
        td.title = tip + " · " + m + " " + modeTxt + "：" + txt + "%";
        return td;
      }
      // 第二行：各地区「全部产品合计」出口同比（总出口）
      var trTot = el("tr", "em-total-row");
      trTot.appendChild(el("td", "em-prod em-row-total", "总出口"));
      trTot.appendChild(valCell(md.total, "总出口 · 全部目的地", "em-total-col", 2));
      (md.regions || []).forEach(function (v, ri) {
        trTot.appendChild(valCell(v, "总出口 · " + regions[ri], "", 1));
      });
      tbody.appendChild(trTot);
      // 其余行：各产品「全部目的地合计」+ 各产品分地区
      products.forEach(function (prod, pi) {
        var tr = el("tr");
        tr.appendChild(el("td", "em-prod", prod));
        tr.appendChild(valCell((md.products || [])[pi], prod + " · 总出口", "em-total-col", 1));
        var row = ((md.cells || [])[pi]) || [];
        regions.forEach(function (reg, ri) {
          tr.appendChild(valCell(row[ri], prod + " · " + reg, ""));
        });
        tbody.appendChild(tr);
      });
      if (periodEl) periodEl.textContent = m + " " + modeTxt;
    }
    function refreshMatrix() { renderMonth(sel.value, mSel.value); }
    sel.addEventListener("change", refreshMatrix);
    mSel.addEventListener("change", refreshMatrix);
    refreshMatrix();

    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "src", "数据来源：" + (chart.source || "—")));
    if (chart.note) foot.appendChild(el("span", "note", chart.note));
    if (chart.channel) foot.appendChild(el("span", "channel", chart.channel));
    foot.appendChild(el("span", "latest num", "最新 " + latest));
    card.dataset.latest = latest;
    card.appendChild(foot);
    return card;
  }

  /* 出口看板 图19：分产品表。
     行=38产品+其他+总出口；列=当月同比(当月/上月/变化) + 同比拉动(3列) + 占比(3列：最新月占比/上月占比/变化)。
     纯表格卡，不创建 ECharts 实例；上方月份下拉默认最新月，切换后「变化」自动对应该月与上月。 */
  function buildExportProductTableCard(chart) {
    var card = el("section", "card em-card ep-card");
    card.dataset.chartId = chart.id;

    var head = el("div", "card-head");
    head.appendChild(el("div", "card-id", chart.id));
    var tw = el("div", "card-title-wrap");
    tw.appendChild(el("h2", "card-title", chart.title));
    tw.appendChild(el("div", "card-sub", chart.subtitle || ""));
    head.appendChild(tw);
    card.appendChild(head);

    var PT = EXPORT && EXPORT.productTable;
    if (!PT || !EXPORT.months || !EXPORT.months.length || !EXPORT.productNames) {
      var empty = el("div", "placeholder-body");
      empty.appendChild(el("div", "placeholder-text", "暂无分产品数据，请先运行 build_export.py"));
      card.appendChild(empty);
      return card;
    }

    var months = EXPORT.months;
    var latest = (EXPORT.meta && EXPORT.meta.latestMonth) || months[months.length - 1];
    var names = EXPORT.productNames;

    var bar = el("div", "em-toolbar");
    var lab = el("label", "em-month-label");
    lab.appendChild(el("span", "", "月份"));
    var sel = el("select", "pmi-select em-month-select");
    for (var i = months.length - 1; i >= 0; i--) {
      var opt = el("option");
      opt.value = months[i];
      opt.textContent = months[i];
      sel.appendChild(opt);
    }
    sel.value = latest;
    lab.appendChild(sel);
    bar.appendChild(lab);
    var periodEl = el("span", "em-period", "—");
    bar.appendChild(periodEl);

    var legend = el("span", "em-legend");
    legend.appendChild(el("span", "ep-lg-cap", "负"));
    legend.appendChild(el("span", "em-lg-bar ep-lg-bar"));
    legend.appendChild(el("span", "ep-lg-cap", "正"));
    legend.appendChild(el("span", "ep-bar-sample"));
    legend.appendChild(el("span", "ep-lg-cap", "变化"));
    bar.appendChild(legend);
    bar.appendChild(el("span", "em-unit", "单位：% · 6 列数值为热力底色（正红负蓝，越深幅度越大）· 3 列变化为数据条（较上月差值，百分点）"));
    card.appendChild(bar);

    var scroll = el("div", "ep-table-scroll");
    var table = el("table", "ep-table");
    var thead = el("thead");
    var hr1 = el("tr", "ep-hr1");
    var thName = el("th", "ep-th-name", "产品");
    thName.rowSpan = 2;
    hr1.appendChild(thName);
    var groups = [
      { label: "当月同比", key: "yoy" },
      { label: "同比拉动", key: "pull" },
      { label: "占比", key: "share" }
    ];
    groups.forEach(function (g, gi) {
      var th = el("th", "ep-group" + (gi > 0 ? " ep-gstart" : ""), g.label);
      th.colSpan = 3;
      hr1.appendChild(th);
    });
    thead.appendChild(hr1);
    var hr2 = el("tr", "ep-hr2");
    var curThs = [], prevThs = [];
    groups.forEach(function (g, gi) {
      var thCur = el("th", "num" + (gi > 0 ? " ep-gstart" : ""), latest);
      var thPrev = el("th", "num", "—");
      var thChg = el("th", "", "变化");
      hr2.appendChild(thCur);
      hr2.appendChild(thPrev);
      hr2.appendChild(thChg);
      curThs.push(thCur);
      prevThs.push(thPrev);
    });
    thead.appendChild(hr2);
    table.appendChild(thead);
    var tbody = el("tbody");
    table.appendChild(tbody);
    scroll.appendChild(table);
    card.appendChild(scroll);

    function chgOf(a, b) {
      if (a === null || a === undefined || b === null || b === undefined) return null;
      return a - b;
    }

    function renderMonth(m) {
      tbody.innerHTML = "";
      var idx = months.indexOf(m);
      var prevM = idx > 0 ? months[idx - 1] : null;
      var cur = PT[m] || {};
      var prev = prevM ? (PT[prevM] || {}) : {};
      curThs.forEach(function (th) { th.textContent = m; });
      prevThs.forEach(function (th) { th.textContent = prevM || "—"; });
      if (periodEl) periodEl.textContent = prevM ? (m + " vs " + prevM) : m;

      // 6 列数值（每组当月+上月）按组分别计算热力色阶：正负两侧取 92 分位并夹在合理区间，
      // 避免不同量纲（% / pp / 占比）互相干扰；极端值封顶不影响整体色块。
      function p92(arr) {
        if (!arr.length) return 0;
        arr.sort(function (a, b) { return a - b; });
        return arr[Math.max(0, Math.floor((arr.length - 1) * 0.92))];
      }
      var HEAT_LIM = [
        { pos: [20, 150], neg: [15, 90] },   // 当月同比(%)
        { pos: [1, 8], neg: [0.8, 6] },      // 同比拉动(pp)
        { pos: [5, 40], neg: [5, 40] }       // 占比(%)
      ];
      var heatCap = groups.map(function (g, gi) {
        var pos = [], neg = [];
        names.forEach(function (nm, i) {
          [cur[g.key], prev[g.key]].forEach(function (arr) {
            var v = arr && arr[i];
            if (typeof v === "number" && isFinite(v)) { if (v >= 0) pos.push(v); else neg.push(-v); }
          });
        });
        var lim = HEAT_LIM[gi] || HEAT_LIM[0];
        var pc = Math.max(lim.pos[0], Math.min(lim.pos[1], p92(pos) || lim.pos[0]));
        var nc = Math.max(lim.neg[0], Math.min(lim.neg[1], p92(neg) || lim.neg[0]));
        return { pos: pc, neg: nc };
      });

      // 3 列变化分别计算数据条上限（该组变化绝对值 92 分位 ×1.5）
      var BAR_LIM = [
        [15, 60],   // 同比变化(pp)
        [0.8, 6],   // 拉动变化(pp)
        [0.5, 6]    // 占比变化(pp)
      ];
      var barCap = groups.map(function (g, gi) {
        var arr = [];
        names.forEach(function (nm, i) {
          var c = (cur[g.key] || [])[i], p = (prev[g.key] || [])[i];
          var d = chgOf(c, p);
          if (d !== null && isFinite(d)) arr.push(Math.abs(d));
        });
        var lim = BAR_LIM[gi] || BAR_LIM[0];
        var v = (p92(arr) || 0) * 1.5;
        return Math.max(lim[0], Math.min(lim[1], v || lim[0]));
      });

      var HOT = [248, 105, 107], COLD = [88, 136, 196];
      function paintHeat(td, v, gi) {
        if (v === null || v === undefined || !isFinite(v)) return;
        var cap = heatCap[gi] || { pos: 100, neg: 100 };
        var ref = v >= 0 ? cap.pos : cap.neg;
        var t = Math.pow(Math.min(1, Math.abs(v) / ref), 0.9);
        var c = v >= 0 ? HOT : COLD;
        var r = Math.round(255 + (c[0] - 255) * t);
        var g = Math.round(255 + (c[1] - 255) * t);
        var b = Math.round(255 + (c[2] - 255) * t);
        td.style.cssText = "background:rgb(" + r + "," + g + "," + b + ");" + (t >= 0.72 ? "color:#fff;" : "");
      }
      function valCell(v, tip, gi, gstart) {
        var cls = "num ep-v" + (gstart ? " ep-gstart" : "");
        if (v === null || v === undefined) {
          var td0 = el("td", cls, "—");
          td0.title = tip;
          return td0;
        }
        var td = el("td", cls, v.toFixed(1) + "%");
        paintHeat(td, v, gi);
        td.title = tip + "：" + v.toFixed(1) + "%";
        return td;
      }
      function chgCell(d, tip, gi) {
        if (d === null || d === undefined || !isFinite(d)) {
          var td0 = el("td", "num ep-chg", "—");
          td0.title = tip + "：—";
          return td0;
        }
        var td = el("td", "num ep-chg");
        var cap = barCap[gi] || 1;
        // 0 居中：正数向右伸出、负数向左伸出，最大各占半格
        var w = Math.max(1, Math.min(100, Math.abs(d) / cap * 100));
        var bar = el("span", "ep-bar " + (d >= 0 ? "ep-bar-pos" : "ep-bar-neg"));
        bar.style.width = (w / 2).toFixed(2) + "%";
        td.appendChild(bar);
        td.appendChild(el("span", "ep-bar-txt", d.toFixed(1) + "%"));
        td.title = tip + "：" + (d > 0 ? "+" : "") + d.toFixed(2) + "pp";
        return td;
      }

      names.forEach(function (nm, ri) {
        var tr = el("tr", nm === "总出口" ? "ep-total-row" : "");
        tr.appendChild(el("td", "ep-name", nm));
        groups.forEach(function (g, gi) {
          var c = (cur[g.key] || [])[ri];
          var p = (prev[g.key] || [])[ri];
          var d = chgOf(c, p);
          var gs = gi > 0;
          tr.appendChild(valCell(c, nm + " · " + g.label + " · " + m, gi, gs));
          tr.appendChild(valCell(p, nm + " · " + g.label + (prevM ? " · " + prevM : " · 上月"), gi, false));
          tr.appendChild(chgCell(d, nm + " · " + g.label + "变化", gi));
        });
        tbody.appendChild(tr);
      });
      if (card.dataset) card.dataset.latest = latest;
    }
    sel.addEventListener("change", function () { renderMonth(sel.value); });
    renderMonth(latest);

    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "src", "数据来源：" + (chart.source || "—")));
    if (chart.note) foot.appendChild(el("span", "note", chart.note));
    if (chart.channel) foot.appendChild(el("span", "channel", chart.channel));
    foot.appendChild(el("span", "latest num", "最新 " + latest));
    card.dataset.latest = latest;
    card.appendChild(foot);
    return card;
  }

  /* 出口看板 图19B：分产品拉动瀑布（单月，可在上方切换月份）。
     横向瀑布：每个产品一行，红色=正拉动、蓝色=负拉动；按当月拉动降序逐项累加，
     末尾「总出口」为当月出口同比（累计拉动终点）。 */
  var wfMonths = new Map();
  var wfModes = new Map();
  function wfMonthOf(chart) {
    var months = (EXPORT && EXPORT.months) || [];
    var latest = (EXPORT && EXPORT.meta && EXPORT.meta.latestMonth) || months[months.length - 1];
    if (!wfMonths.has(chart.id)) wfMonths.set(chart.id, latest);
    return wfMonths.get(chart.id);
  }
  function wfModeOf(chart) {
    if (!wfModes.has(chart.id)) wfModes.set(chart.id, "cur");
    return wfModes.get(chart.id);
  }

  function exportWfRows(month, mode) {
    var isCum = mode === "cum";
    var PT = EXPORT && ((isCum ? EXPORT.productTableCum : EXPORT.productTable) || EXPORT.productTable);
    var names = (EXPORT && EXPORT.productNames) || [];
    if (!PT || !names.length || !month || !PT[month]) return null;
    var cur = PT[month] || {};
    var totIdx = names.indexOf("总出口");
    var items = [];
    names.forEach(function (nm, i) {
      if (i === totIdx) return;
      var v = (cur.pull || [])[i];
      if (typeof v !== "number" || !isFinite(v)) return;
      items.push({ nm: nm, v: v });
    });
    items.sort(function (a, b) { return b.v - a.v; });
    var cum = 0, rows = [];
    items.forEach(function (it) {
      var s = cum, e = cum + it.v;
      cum = e;
      rows.push({ nm: it.nm, v: it.v, s: s, e: e, type: "item" });
    });
    var tot = (cur.yoy || [])[totIdx];
    tot = typeof tot === "number" && isFinite(tot) ? tot : cum;
    if (totIdx >= 0) rows.push({ nm: "总出口", v: tot, s: 0, e: tot, type: "total" });
    return { month: month, mode: isCum ? "cum" : "cur", rows: rows, cum: cum, total: tot };
  }

  function buildExportPullWaterfallOption(chart) {
    var month = wfMonthOf(chart);
    var mode = wfModeOf(chart);
    var isCum = mode === "cum";
    var modeTxt = isCum ? "累计" : "当月";
    var d = exportWfRows(month, mode);
    if (!d) {
      return { title: { text: "暂无分产品拉动数据", left: "center", top: "middle",
        textStyle: { color: "#949ba6", fontSize: 13, fontWeight: 500 } } };
    }
    var rows = d.rows, cats = rows.map(function (r) { return r.nm; });
    function colorFor(r) {
      if (r.type === "total") return "#2b3240";
      return r.v >= 0 ? "#d2433b" : "#3f74b9";
    }
    function fnum(v, dp) {
      return (v > 0 ? "+" : "") + Number(v).toFixed(dp);
    }
    var series = {
      type: "custom",
      name: month + " " + modeTxt + "同比拉动",
      encode: { x: [0, 1], y: 2 },
      data: rows.map(function (r, idx) {
        return { name: r.nm, value: [r.s, r.e, idx], idx: idx };
      }),
      renderItem: function (params, api) {
        var idx = api.value(2);
        var p0 = api.coord([api.value(0), idx]);
        var p1 = api.coord([api.value(1), idx]);
        var band = api.size([0, 1])[1];
        var h = Math.max(4, band * 0.60);
        var x = Math.min(p0[0], p1[0]);
        var w = Math.max(1, Math.abs(p1[0] - p0[0]));
        var r = rows[idx];
        return {
          type: "rect",
          shape: { x: x, y: p0[1] - h / 2, width: w, height: h, r: 1 },
          style: { fill: colorFor(r) }
        };
      },
      z: 5
    };
    return {
      animationDuration: 500,
      grid: { left: 88, right: 26, top: 14, bottom: 28, containLabel: false },
      tooltip: {
        trigger: "item",
        confine: true,
        backgroundColor: "rgba(255,255,255,.97)",
        borderColor: "#dfe3ea",
        borderWidth: 1,
        padding: [8, 10],
        textStyle: { color: "#2b3240", fontSize: 12 },
        formatter: function (p) {
          var idx = p.data && p.data.idx;
          if (idx === undefined || idx === null) return "";
          var r = rows[idx];
          var html = '<div style="font-weight:600;margin-bottom:4px;">' + r.nm + " · " + month + " " + modeTxt + "</div>";
          html += '<div><span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:' +
            colorFor(r) + ';margin-right:5px;"></span>' +
            (r.type === "total" ? (isCum ? "累计出口同比 " : "出口同比 ") : (isCum ? "累计拉动 " : "同比拉动 ")) +
            fnum(r.v, 2) + " pp";
          if (r.type !== "total") {
            html += ' · 累计 ' + fnum(r.e, 1) + "%";
          }
          html += "</div>";
          return html;
        }
      },
      xAxis: {
        type: "value",
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: "#949ba6", fontSize: 10.5, formatter: function (v) { return v + "%"; } },
        splitLine: { lineStyle: { color: "#eef1f5" } }
      },
      yAxis: {
        type: "category",
        inverse: true,
        data: cats,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: {
          color: "#4e5766", fontSize: 10.5, interval: 0, margin: 10,
          formatter: function (v) { return v === "总出口" ? "{tot|" + v + "}" : v; },
          rich: { tot: { color: "#1a2230", fontWeight: 700, fontSize: 11 } }
        }
      },
      series: [series]
    };
  }

  function buildExportPullWaterfallCard(chart) {
    var card = el("section", "card em-card wf-card");
    card.dataset.chartId = chart.id;

    var head = el("div", "card-head");
    head.appendChild(el("div", "card-id", chart.id));
    var tw = el("div", "card-title-wrap");
    tw.appendChild(el("h2", "card-title", chart.title));
    tw.appendChild(el("div", "card-sub", chart.subtitle || ""));
    head.appendChild(tw);
    card.appendChild(head);

    var months = (EXPORT && EXPORT.months) || [];
    var latest = (EXPORT && EXPORT.meta && EXPORT.meta.latestMonth) || months[months.length - 1];
    var curMonth = wfMonthOf(chart);

    var curMode = wfModeOf(chart);
    var bar = el("div", "em-toolbar");
    var mLab = el("label", "em-month-label");
    mLab.appendChild(el("span", "", "口径"));
    var mSel = el("select", "pmi-select em-month-select em-mode-select");
    [["cur", "当月"], ["cum", "累计"]].forEach(function (kv) {
      var o = el("option");
      o.value = kv[0];
      o.textContent = kv[1];
      mSel.appendChild(o);
    });
    mSel.value = curMode;
    mLab.appendChild(mSel);
    bar.appendChild(mLab);
    var lab = el("label", "em-month-label");
    lab.appendChild(el("span", "", "月份"));
    var sel = el("select", "pmi-select em-month-select");
    for (var i = months.length - 1; i >= 0; i--) {
      var opt = el("option");
      opt.value = months[i];
      opt.textContent = months[i];
      sel.appendChild(opt);
    }
    sel.value = curMonth || latest || "";
    var periodEl = el("span", "em-period", "排序按当月拉动降序");
    var unitEl = el("span", "em-unit", "单位：百分点(pp) · 逐项累加至总出口同比");
    function refreshWf() {
      wfMonths.set(chart.id, sel.value);
      wfModes.set(chart.id, mSel.value);
      var isCum = mSel.value === "cum";
      if (periodEl) periodEl.textContent = "排序按" + (isCum ? "累计" : "当月") + "拉动降序";
      if (unitEl) unitEl.textContent = "单位：百分点(pp) · 逐项累加至" +
        (isCum ? "累计出口同比" : "出口同比");
      var inst = instances.get(chart.id);
      if (inst) inst.setOption(buildExportPullWaterfallOption(chart), true);
    }
    sel.addEventListener("change", refreshWf);
    mSel.addEventListener("change", refreshWf);
    lab.appendChild(sel);
    bar.appendChild(lab);
    bar.appendChild(periodEl);

    var legend = el("span", "em-legend wf-legend");
    function item(color, label) {
      var s = el("span", "wf-lg-item");
      var dot = el("span", "wf-lg-dot");
      dot.style.background = color;
      s.appendChild(dot);
      s.appendChild(el("span", "wf-lg-txt", label));
      return s;
    }
    legend.appendChild(item("#d2433b", "正拉动"));
    legend.appendChild(item("#3f74b9", "负拉动"));
    legend.appendChild(item("#2b3240", "总出口同比"));
    bar.appendChild(legend);
    bar.appendChild(unitEl);
    card.appendChild(bar);

    var chartDiv = el("div", "chart wf-chart");
    card.appendChild(chartDiv);

    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "src", "数据来源：" + (chart.source || "—")));
    if (chart.note) foot.appendChild(el("span", "note", chart.note));
    if (chart.channel) foot.appendChild(el("span", "channel", chart.channel));
    foot.appendChild(el("span", "latest num", "最新 " + latest));
    if (latest) card.dataset.latest = latest;
    card.appendChild(foot);
    return card;
  }

  /* 出口看板 图20：分国别表（左=当月表，右=累计表）。
     行=17 地区 + 总出口；每张表列=同比(当月/上月/变化) + 同比拉动(3列) + 占比(3列)。
     数值热力底色、变化列数据条，与图19 一致；顶部月份下拉同时控制两张表。 */
  function buildExportCountryTableCard(chart) {
    var card = el("section", "card em-card ec-card");
    card.dataset.chartId = chart.id;

    var head = el("div", "card-head");
    head.appendChild(el("div", "card-id", chart.id));
    var tw = el("div", "card-title-wrap");
    tw.appendChild(el("h2", "card-title", chart.title));
    tw.appendChild(el("div", "card-sub", chart.subtitle || ""));
    head.appendChild(tw);
    card.appendChild(head);

    var CT = EXPORT && EXPORT.countryTable;
    var names = (EXPORT && EXPORT.countryNames) || [];
    var months = (EXPORT && EXPORT.months) || [];
    if (!CT || !names.length || !months.length) {
      var empty = el("div", "placeholder-body");
      empty.appendChild(el("div", "placeholder-text", "暂无分国别数据，请先运行 build_export.py"));
      card.appendChild(empty);
      return card;
    }
    var latest = (EXPORT.meta && EXPORT.meta.latestMonth) || months[months.length - 1];

    var bar = el("div", "em-toolbar");
    var lab = el("label", "em-month-label");
    lab.appendChild(el("span", "", "月份"));
    var sel = el("select", "pmi-select em-month-select");
    for (var i = months.length - 1; i >= 0; i--) {
      var opt = el("option");
      opt.value = months[i];
      opt.textContent = months[i];
      sel.appendChild(opt);
    }
    sel.value = latest;
    lab.appendChild(sel);
    bar.appendChild(lab);
    var periodEl = el("span", "em-period", "—");
    bar.appendChild(periodEl);

    var legend = el("span", "em-legend");
    legend.appendChild(el("span", "ep-lg-cap", "负"));
    legend.appendChild(el("span", "em-lg-bar ep-lg-bar"));
    legend.appendChild(el("span", "ep-lg-cap", "正"));
    legend.appendChild(el("span", "ep-bar-sample"));
    legend.appendChild(el("span", "ep-lg-cap", "变化"));
    bar.appendChild(legend);
    bar.appendChild(el("span", "em-unit", "单位：% · 数值为热力底色（正红负蓝，越深幅度越大）· 变化列为数据条（较上月差值，百分点）"));
    card.appendChild(bar);

    var panes = el("div", "ec-tables");
    card.appendChild(panes);

    var GROUP_KEYS = ["yoy", "pull", "share"];
    var HEAT_LIM = [
      { pos: [20, 150], neg: [15, 90] },
      { pos: [1, 8], neg: [0.8, 6] },
      { pos: [5, 40], neg: [5, 40] }
    ];
    var BAR_LIM = [[15, 60], [0.8, 6], [0.5, 6]];
    var HOT = [248, 105, 107], COLD = [88, 136, 196];

    function chgOf(a, b) {
      if (a === null || a === undefined || b === null || b === undefined) return null;
      return a - b;
    }
    function p92(arr) {
      if (!arr.length) return 0;
      arr.sort(function (a, b) { return a - b; });
      return arr[Math.max(0, Math.floor((arr.length - 1) * 0.92))];
    }

    function createPane(kind, title) {
      var pane = el("div", "ec-pane");
      var ph = el("div", "ec-pane-head");
      ph.appendChild(el("span", "ec-pane-title", title));
      var sub = el("span", "ec-pane-sub", "");
      ph.appendChild(sub);
      pane.appendChild(ph);
      var scroll = el("div", "ep-table-scroll ec-scroll");
      var table = el("table", "ep-table ec-table");
      var thead = el("thead");
      var hr1 = el("tr", "ep-hr1");
      var thName = el("th", "ep-th-name", kind === "cur" ? "国别" : "国别");
      thName.rowSpan = 2;
      hr1.appendChild(thName);
      var groupLabels = kind === "cur"
        ? ["当月同比", "同比拉动", "占比"]
        : ["累计同比", "累计拉动", "占比"];
      groupLabels.forEach(function (lb, gi) {
        var th = el("th", "ep-group" + (gi > 0 ? " ep-gstart" : ""), lb);
        th.colSpan = 3;
        hr1.appendChild(th);
      });
      thead.appendChild(hr1);
      var hr2 = el("tr", "ep-hr2");
      var curThs = [], prevThs = [];
      groupLabels.forEach(function (lb, gi) {
        var thCur = el("th", "num" + (gi > 0 ? " ep-gstart" : ""), latest);
        var thPrev = el("th", "num", "—");
        var thChg = el("th", "", "变化");
        hr2.appendChild(thCur);
        hr2.appendChild(thPrev);
        hr2.appendChild(thChg);
        curThs.push(thCur);
        prevThs.push(thPrev);
      });
      thead.appendChild(hr2);
      table.appendChild(thead);
      var tbody = el("tbody");
      table.appendChild(tbody);
      scroll.appendChild(table);
      pane.appendChild(scroll);
      panes.appendChild(pane);
      return { kind: kind, tbody: tbody, curThs: curThs, prevThs: prevThs, sub: sub };
    }

    var paneCtxs = [
      createPane("cur", "当月出口表"),
      createPane("cum", "累计出口表（年初至当月）")
    ];

    function renderMonth(m) {
      var idx = months.indexOf(m);
      var prevM = idx > 0 ? months[idx - 1] : null;
      var curAll = CT[m] || {};
      var prevAll = prevM ? (CT[prevM] || {}) : {};
      if (periodEl) periodEl.textContent = prevM ? (m + " vs " + prevM) : m;

      paneCtxs.forEach(function (ctx) {
        var cur = curAll[ctx.kind] || {};
        var prev = prevAll[ctx.kind] || {};
        ctx.curThs.forEach(function (th) { th.textContent = m; });
        ctx.prevThs.forEach(function (th) { th.textContent = prevM || "—"; });
        ctx.sub.textContent = (prevM ? m + " vs " + prevM : m) +
          (ctx.kind === "cur" ? " · 单月金额" : " · 年初至当月累计");

        var heatCap = GROUP_KEYS.map(function (k, gi) {
          var pos = [], neg = [];
          names.forEach(function (nm, i) {
            [cur[k], prev[k]].forEach(function (arr) {
              var v = arr && arr[i];
              if (typeof v === "number" && isFinite(v)) { if (v >= 0) pos.push(v); else neg.push(-v); }
            });
          });
          var lim = HEAT_LIM[gi];
          return {
            pos: Math.max(lim.pos[0], Math.min(lim.pos[1], p92(pos) || lim.pos[0])),
            neg: Math.max(lim.neg[0], Math.min(lim.neg[1], p92(neg) || lim.neg[0]))
          };
        });
        var barCap = GROUP_KEYS.map(function (k, gi) {
          var arr = [];
          names.forEach(function (nm, i) {
            var d = chgOf((cur[k] || [])[i], (prev[k] || [])[i]);
            if (d !== null && isFinite(d)) arr.push(Math.abs(d));
          });
          var lim = BAR_LIM[gi];
          var v = (p92(arr) || 0) * 1.5;
          return Math.max(lim[0], Math.min(lim[1], v || lim[0]));
        });

        function paintHeat(td, v, gi) {
          if (v === null || v === undefined || !isFinite(v)) return;
          var cap = heatCap[gi];
          var ref = v >= 0 ? cap.pos : cap.neg;
          var t = Math.pow(Math.min(1, Math.abs(v) / ref), 0.9);
          var c = v >= 0 ? HOT : COLD;
          var r = Math.round(255 + (c[0] - 255) * t);
          var g = Math.round(255 + (c[1] - 255) * t);
          var b = Math.round(255 + (c[2] - 255) * t);
          td.style.cssText = "background:rgb(" + r + "," + g + "," + b + ");" + (t >= 0.72 ? "color:#fff;" : "");
        }
        function valCell(v, tip, gi, gstart) {
          var cls = "num ep-v" + (gstart ? " ep-gstart" : "");
          if (v === null || v === undefined) {
            var td0 = el("td", cls, "—");
            td0.title = tip;
            return td0;
          }
          var td = el("td", cls, v.toFixed(1) + "%");
          paintHeat(td, v, gi);
          td.title = tip + "：" + v.toFixed(1) + "%";
          return td;
        }
        function chgCell(d, tip, gi) {
          if (d === null || d === undefined || !isFinite(d)) {
            var td0 = el("td", "num ep-chg", "—");
            td0.title = tip + "：—";
            return td0;
          }
          var td = el("td", "num ep-chg");
          var cap = barCap[gi] || 1;
          var w = Math.max(1, Math.min(100, Math.abs(d) / cap * 100));
          var b = el("span", "ep-bar " + (d >= 0 ? "ep-bar-pos" : "ep-bar-neg"));
          b.style.width = (w / 2).toFixed(2) + "%";
          td.appendChild(b);
          td.appendChild(el("span", "ep-bar-txt", d.toFixed(1) + "%"));
          td.title = tip + "：" + (d > 0 ? "+" : "") + d.toFixed(2) + "pp";
          return td;
        }

        var tbody = ctx.tbody;
        tbody.innerHTML = "";
        var gLabels = ctx.kind === "cur"
          ? ["当月同比", "同比拉动", "占比"]
          : ["累计同比", "累计拉动", "占比"];
        names.forEach(function (nm, ri) {
          var tr = el("tr", nm === "总出口" ? "ep-total-row" : "");
          tr.appendChild(el("td", "ep-name", nm));
          GROUP_KEYS.forEach(function (k, gi) {
            var c = (cur[k] || [])[ri];
            var p = (prev[k] || [])[ri];
            var d = chgOf(c, p);
            tr.appendChild(valCell(c, nm + " · " + gLabels[gi] + " · " + m, gi, gi > 0));
            tr.appendChild(valCell(p, nm + " · " + gLabels[gi] + (prevM ? " · " + prevM : " · 上月"), gi, false));
            tr.appendChild(chgCell(d, nm + " · " + gLabels[gi] + "变化", gi));
          });
          tbody.appendChild(tr);
        });
      });
      if (card.dataset) card.dataset.latest = latest;
    }
    sel.addEventListener("change", function () { renderMonth(sel.value); });
    renderMonth(latest);

    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "src", "数据来源：" + (chart.source || "—")));
    if (chart.note) foot.appendChild(el("span", "note", chart.note));
    if (chart.channel) foot.appendChild(el("span", "channel", chart.channel));
    foot.appendChild(el("span", "latest num", "最新 " + latest));
    card.dataset.latest = latest;
    card.appendChild(foot);
    return card;
  }

  /* 出口看板 图19C / 图20B：交叉筛选表（左=当月表，右=累计表）。
     19C：选产品，行=17 地区 + 总出口；
     20B：选国别，行=38 产品 + 总出口（国别选项含 17 地区 + 总出口）。
     列=同比(当月/上月/变化) + 同比拉动(3列) + 占比(3列)；数值热力、变化数据条。 */
  function buildExportProductCountryCard(chart) {
    var card = el("section", "card em-card ec-card");
    card.dataset.chartId = chart.id;

    var head = el("div", "card-head");
    head.appendChild(el("div", "card-id", chart.id));
    var tw = el("div", "card-title-wrap");
    tw.appendChild(el("h2", "card-title", chart.title));
    tw.appendChild(el("div", "card-sub", chart.subtitle || ""));
    head.appendChild(tw);
    card.appendChild(head);

    // 两种模式共用：19C=选产品看各国（行=国别）；20B=选国别看各产品（行=产品）
    var byCountry = isExportCountryProductTable(chart);
    var PTC = byCountry
      ? (EXPORT && EXPORT.countryProductTable)
      : (EXPORT && EXPORT.productCountryTable);
    var names = byCountry
      ? ((EXPORT && EXPORT.products) || []).concat(["其他", "总出口"])
      : ((EXPORT && EXPORT.countryNames) || []);
    var products = byCountry
      ? ((EXPORT && EXPORT.regions) || []).concat(["总出口"])
      : ((EXPORT && EXPORT.products) || []);
    var selLabel = byCountry ? "国别" : "产品";
    var rowLabel = byCountry ? "产品" : "国别";
    var months = (EXPORT && EXPORT.months) || [];
    if (!PTC || !names.length || !products.length || !months.length) {
      var empty = el("div", "placeholder-body");
      empty.appendChild(el("div", "placeholder-text",
        "暂无" + (byCountry ? "分国别分产品" : "分产品分国别") + "数据，请先运行 build_export.py"));
      card.appendChild(empty);
      return card;
    }
    var latest = (EXPORT.meta && EXPORT.meta.latestMonth) || months[months.length - 1];

    var bar = el("div", "em-toolbar");
    var pLab = el("label", "em-month-label");
    pLab.appendChild(el("span", "", selLabel));
    var pSel = el("select", "pmi-select em-month-select ec-prod-select");
    products.forEach(function (p) {
      var opt = el("option");
      opt.value = p;
      opt.textContent = p;
      pSel.appendChild(opt);
    });
    pLab.appendChild(pSel);
    bar.appendChild(pLab);

    var lab = el("label", "em-month-label");
    lab.appendChild(el("span", "", "月份"));
    var sel = el("select", "pmi-select em-month-select");
    for (var i = months.length - 1; i >= 0; i--) {
      var opt = el("option");
      opt.value = months[i];
      opt.textContent = months[i];
      sel.appendChild(opt);
    }
    sel.value = latest;
    lab.appendChild(sel);
    bar.appendChild(lab);
    var periodEl = el("span", "em-period", "—");
    bar.appendChild(periodEl);

    var legend = el("span", "em-legend");
    legend.appendChild(el("span", "ep-lg-cap", "负"));
    legend.appendChild(el("span", "em-lg-bar ep-lg-bar"));
    legend.appendChild(el("span", "ep-lg-cap", "正"));
    legend.appendChild(el("span", "ep-bar-sample"));
    legend.appendChild(el("span", "ep-lg-cap", "变化"));
    bar.appendChild(legend);
    bar.appendChild(el("span", "em-unit", "单位：% · 数值为热力底色（正红负蓝，越深幅度越大）· 变化列为数据条（较上月差值，百分点）"));
    card.appendChild(bar);

    var panes = el("div", "ec-tables");
    card.appendChild(panes);

    var GROUP_KEYS = ["yoy", "pull", "share"];
    var HEAT_LIM = [
      { pos: [20, 150], neg: [15, 90] },
      { pos: [1, 8], neg: [0.8, 6] },
      { pos: [5, 40], neg: [5, 40] }
    ];
    var BAR_LIM = [[15, 60], [0.8, 6], [0.5, 6]];
    var HOT = [248, 105, 107], COLD = [88, 136, 196];

    function chgOf(a, b) {
      if (a === null || a === undefined || b === null || b === undefined) return null;
      return a - b;
    }
    function p92(arr) {
      if (!arr.length) return 0;
      arr.sort(function (a, b) { return a - b; });
      return arr[Math.max(0, Math.floor((arr.length - 1) * 0.92))];
    }

    function createPane(kind, title) {
      var pane = el("div", "ec-pane");
      var ph = el("div", "ec-pane-head");
      ph.appendChild(el("span", "ec-pane-title", title));
      var sub = el("span", "ec-pane-sub", "");
      ph.appendChild(sub);
      pane.appendChild(ph);
      var scroll = el("div", "ep-table-scroll ec-scroll");
      var table = el("table", "ep-table ec-table");
      var thead = el("thead");
      var hr1 = el("tr", "ep-hr1");
      var thName = el("th", "ep-th-name", rowLabel);
      thName.rowSpan = 2;
      hr1.appendChild(thName);
      var groupLabels = kind === "cur"
        ? ["当月同比", "同比拉动", "占比"]
        : ["累计同比", "累计拉动", "占比"];
      groupLabels.forEach(function (lb, gi) {
        var th = el("th", "ep-group" + (gi > 0 ? " ep-gstart" : ""), lb);
        th.colSpan = 3;
        hr1.appendChild(th);
      });
      thead.appendChild(hr1);
      var hr2 = el("tr", "ep-hr2");
      var curThs = [], prevThs = [];
      groupLabels.forEach(function (lb, gi) {
        var thCur = el("th", "num" + (gi > 0 ? " ep-gstart" : ""), latest);
        var thPrev = el("th", "num", "—");
        var thChg = el("th", "", "变化");
        hr2.appendChild(thCur);
        hr2.appendChild(thPrev);
        hr2.appendChild(thChg);
        curThs.push(thCur);
        prevThs.push(thPrev);
      });
      thead.appendChild(hr2);
      table.appendChild(thead);
      var tbody = el("tbody");
      table.appendChild(tbody);
      scroll.appendChild(table);
      pane.appendChild(scroll);
      panes.appendChild(pane);
      return { kind: kind, tbody: tbody, curThs: curThs, prevThs: prevThs, sub: sub };
    }

    var paneCtxs = [
      createPane("cur", "当月出口表"),
      createPane("cum", "累计出口表（年初至当月）")
    ];

    function renderMonth(m, prod) {
      var idx = months.indexOf(m);
      var prevM = idx > 0 ? months[idx - 1] : null;
      var curPkg = (PTC[m] && PTC[m][prod]) || {};
      var prevPkg = (prevM && PTC[prevM] && PTC[prevM][prod]) || {};
      if (periodEl) periodEl.textContent = prod + " · " + (prevM ? (m + " vs " + prevM) : m);

      paneCtxs.forEach(function (ctx) {
        var cur = curPkg[ctx.kind] || {};
        var prev = prevPkg[ctx.kind] || {};
        ctx.curThs.forEach(function (th) { th.textContent = m; });
        ctx.prevThs.forEach(function (th) { th.textContent = prevM || "—"; });
        ctx.sub.textContent = prod + " · " + (prevM ? m + " vs " + prevM : m) +
          (ctx.kind === "cur" ? " · 单月金额" : " · 年初至当月累计");

        var heatCap = GROUP_KEYS.map(function (k, gi) {
          var pos = [], neg = [];
          names.forEach(function (nm, i) {
            [cur[k], prev[k]].forEach(function (arr) {
              var v = arr && arr[i];
              if (typeof v === "number" && isFinite(v)) { if (v >= 0) pos.push(v); else neg.push(-v); }
            });
          });
          var lim = HEAT_LIM[gi];
          return {
            pos: Math.max(lim.pos[0], Math.min(lim.pos[1], p92(pos) || lim.pos[0])),
            neg: Math.max(lim.neg[0], Math.min(lim.neg[1], p92(neg) || lim.neg[0]))
          };
        });
        var barCap = GROUP_KEYS.map(function (k, gi) {
          var arr = [];
          names.forEach(function (nm, i) {
            var d = chgOf((cur[k] || [])[i], (prev[k] || [])[i]);
            if (d !== null && isFinite(d)) arr.push(Math.abs(d));
          });
          var lim = BAR_LIM[gi];
          var v = (p92(arr) || 0) * 1.5;
          return Math.max(lim[0], Math.min(lim[1], v || lim[0]));
        });

        function paintHeat(td, v, gi) {
          if (v === null || v === undefined || !isFinite(v)) return;
          var cap = heatCap[gi];
          var ref = v >= 0 ? cap.pos : cap.neg;
          var t = Math.pow(Math.min(1, Math.abs(v) / ref), 0.9);
          var c = v >= 0 ? HOT : COLD;
          var r = Math.round(255 + (c[0] - 255) * t);
          var g = Math.round(255 + (c[1] - 255) * t);
          var b = Math.round(255 + (c[2] - 255) * t);
          td.style.cssText = "background:rgb(" + r + "," + g + "," + b + ");" + (t >= 0.72 ? "color:#fff;" : "");
        }
        function valCell(v, tip, gi, gstart) {
          var cls = "num ep-v" + (gstart ? " ep-gstart" : "");
          if (v === null || v === undefined) {
            var td0 = el("td", cls, "—");
            td0.title = tip;
            return td0;
          }
          var td = el("td", cls, v.toFixed(1) + "%");
          paintHeat(td, v, gi);
          td.title = tip + "：" + v.toFixed(1) + "%";
          return td;
        }
        function chgCell(d, tip, gi) {
          if (d === null || d === undefined || !isFinite(d)) {
            var td0 = el("td", "num ep-chg", "—");
            td0.title = tip + "：—";
            return td0;
          }
          var td = el("td", "num ep-chg");
          var cap = barCap[gi] || 1;
          var w = Math.max(1, Math.min(100, Math.abs(d) / cap * 100));
          var b = el("span", "ep-bar " + (d >= 0 ? "ep-bar-pos" : "ep-bar-neg"));
          b.style.width = (w / 2).toFixed(2) + "%";
          td.appendChild(b);
          td.appendChild(el("span", "ep-bar-txt", d.toFixed(1) + "%"));
          td.title = tip + "：" + (d > 0 ? "+" : "") + d.toFixed(2) + "pp";
          return td;
        }

        var tbody = ctx.tbody;
        tbody.innerHTML = "";
        var gLabels = ctx.kind === "cur"
          ? ["当月同比", "同比拉动", "占比"]
          : ["累计同比", "累计拉动", "占比"];
        names.forEach(function (nm, ri) {
          var tr = el("tr", nm === "总出口" ? "ep-total-row" : "");
          tr.appendChild(el("td", "ep-name", nm));
          GROUP_KEYS.forEach(function (k, gi) {
            var c = (cur[k] || [])[ri];
            var p = (prev[k] || [])[ri];
            var d = chgOf(c, p);
            tr.appendChild(valCell(c, nm + " · " + gLabels[gi] + " · " + m, gi, gi > 0));
            tr.appendChild(valCell(p, nm + " · " + gLabels[gi] + (prevM ? " · " + prevM : " · 上月"), gi, false));
            tr.appendChild(chgCell(d, nm + " · " + gLabels[gi] + "变化", gi));
          });
          tbody.appendChild(tr);
        });
      });
      if (card.dataset) card.dataset.latest = latest;
    }
    function refresh() { renderMonth(sel.value, pSel.value); }
    sel.addEventListener("change", refresh);
    pSel.addEventListener("change", refresh);
    pSel.value = products[0];
    refresh();

    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "src", "数据来源：" + (chart.source || "—")));
    if (chart.note) foot.appendChild(el("span", "note", chart.note));
    if (chart.channel) foot.appendChild(el("span", "channel", chart.channel));
    foot.appendChild(el("span", "latest num", "最新 " + latest));
    card.dataset.latest = latest;
    card.appendChild(foot);
    return card;
  }

  /* 出口看板 图21：全球出口增速地图。
     说明表 84 个国家/地区按 17 个地区分组映射到底图（区域值来自矩阵 matrix / matrixCum）；
     冷蓝=下降、暖红=增长；顶部可切换月份与当月/累计口径；
     中国台湾、中国香港在底图中作为中国右下角的标注区域叠加于中国地图之上（不单独列示）。 */
  var mpMonths = new Map();
  var mpModes = new Map();
  var mpLabelModes = new Map(); // group=地区汇总 / all=各国数值 / off=隐藏
  var MAP_ANCHORS = {
    "美国": "United States", "欧盟": "Germany", "东盟": "Indonesia", "中东17国": "Saudi Arabia",
    "日本": "Japan", "韩国": "Korea", "印度": "India", "俄罗斯": "Russia", "澳新": "Australia",
    "墨西哥": "Mexico", "英国": "United Kingdom", "中亚5国": "Kazakhstan", "加拿大": "Canada",
    "拉美6国": "Brazil", "非洲8国": "Tanzania",
    "中国台湾": "中国台湾", "中国香港": "中国香港"
  };
  var MAP_ANCHOR_OFFSET = {
    "Germany": [16, 10],
    "Japan": [20, 6],
    "Korea": [-6, -2],
    "United Kingdom": [-8, 2],
    "中国台湾": [48, 8],
    "中国香港": [-24, -18]
  };
  var worldMapReady = false;

  function ensureWorldMap() {
    if (worldMapReady) return true;
    if (!window.WORLD_GEO || !window.echarts || !echarts.registerMap) return false;
    echarts.registerMap("world", window.WORLD_GEO);
    worldMapReady = true;
    return true;
  }
  function mpMonthOf(chart) {
    var months = (EXPORT && EXPORT.months) || [];
    var latest = (EXPORT && EXPORT.meta && EXPORT.meta.latestMonth) || months[months.length - 1];
    if (!mpMonths.has(chart.id)) mpMonths.set(chart.id, latest);
    return mpMonths.get(chart.id);
  }
  function mpModeOf(chart) {
    if (!mpModes.has(chart.id)) mpModes.set(chart.id, "cur");
    return mpModes.get(chart.id);
  }
  function mpLabelOf(chart) {
    if (!mpLabelModes.has(chart.id)) mpLabelModes.set(chart.id, "group");
    return mpLabelModes.get(chart.id);
  }
  function exportMapMd(month, mode) {
    var src = (EXPORT && (mode === "cum" ? EXPORT.matrixCum : EXPORT.matrix)) || {};
    return src[month] || {};
  }
  function exportMapCaps(md) {
    var pos = 0, neg = 0;
    (md.regions || []).forEach(function (v) {
      if (typeof v !== "number" || !isFinite(v)) return;
      if (v >= 0) pos = Math.max(pos, v); else neg = Math.max(neg, -v);
    });
    return {
      pos: Math.max(15, Math.min(60, pos * 0.6 || 30)),
      neg: Math.max(10, Math.min(50, neg * 0.7 || 20))
    };
  }
  function exportMapRgb(v, caps) {
    var cap = v >= 0 ? caps.pos : caps.neg;
    var t = Math.pow(Math.min(1, Math.abs(v) / cap), 0.7);
    var c = v >= 0 ? [198, 45, 40] : [40, 95, 175];
    var base = [243, 246, 250];
    return [
      Math.round(base[0] + (c[0] - base[0]) * t),
      Math.round(base[1] + (c[1] - base[1]) * t),
      Math.round(base[2] + (c[2] - base[2]) * t)
    ];
  }
  function exportMapColor(v, caps) {
    if (typeof v !== "number" || !isFinite(v)) return "#e8ecf2";
    var rgb = exportMapRgb(v, caps);
    return "rgb(" + rgb[0] + "," + rgb[1] + "," + rgb[2] + ")";
  }
  function exportMapLabelStyle(v, caps) {
    var rgb = exportMapRgb(v, caps);
    var lum = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2];
    if (lum < 150) return { color: "#ffffff", textBorderColor: "rgba(80,0,0,.35)" };
    return { color: "#1b2432", textBorderColor: "rgba(255,255,255,.88)" };
  }
  function exportMapData(chart) {
    var month = mpMonthOf(chart), mode = mpModeOf(chart);
    var md = exportMapMd(month, mode);
    var regions = (EXPORT && EXPORT.regions) || [];
    var groupVal = {};
    regions.forEach(function (reg, i) {
      var v = (md.regions || [])[i];
      if (typeof v === "number" && isFinite(v)) groupVal[reg] = v;
    });
    var caps = exportMapCaps(md);
    var lmode = mpLabelOf(chart);
    var countries = (EXPORT && EXPORT.mapCountries) || [];
    var data = [];
    countries.forEach(function (c) {
      var v = groupVal[c.group];
      if (typeof v !== "number" || !isFinite(v)) return;
      var en = c.en || c.zh; // 中国台湾/中国香港：底图叠加要素名直接用中文名
      var anchor = MAP_ANCHORS[c.group] === en;
      var lab;
      if (lmode === "group") {
        if (anchor) {
          lab = { show: true };
          if (MAP_ANCHOR_OFFSET[en]) lab.offset = MAP_ANCHOR_OFFSET[en];
        } else lab = null;
      }
      else if (lmode === "all") lab = exportMapLabelStyle(v, caps);
      var item = {
        name: en, value: Number(v.toFixed(2)), zh: c.zh, group: c.group, anchor: anchor,
        itemStyle: { areaColor: exportMapColor(v, caps), borderColor: "#ffffff", borderWidth: 0.5 }
      };
      if (lab) item.label = lab;
      data.push(item);
    });
    return { month: month, mode: mode, lmode: lmode, md: md, caps: caps, data: data };
  }

  function buildExportMapOption(chart) {
    if (!ensureWorldMap()) {
      return { title: { text: "缺少世界地图底图数据（data/world-geo.js）", left: "center", top: "middle",
        textStyle: { color: "#949ba6", fontSize: 13, fontWeight: 500 } } };
    }
    var d = exportMapData(chart);
    var isCum = d.mode === "cum";
    var modeTxt = isCum ? "累计" : "当月";
    return {
      animationDuration: 400,
      tooltip: {
        trigger: "item",
        confine: true,
        backgroundColor: "rgba(255,255,255,.97)",
        borderColor: "#dfe3ea",
        borderWidth: 1,
        padding: [8, 10],
        textStyle: { color: "#2b3240", fontSize: 12 },
        formatter: function (p) {
          var it = p.data;
          if (!it || it.zh === undefined) return p.name || "";
          var html = '<div style="font-weight:600;margin-bottom:3px;">' + it.zh + "</div>";
          if (it.group && it.group !== it.zh) {
            html += '<div style="color:#7a8391;">所属分组：' + it.group + "</div>";
          }
          html += "<div>" + d.month + " " + modeTxt + "同比：" +
            (it.value > 0 ? "+" : "") + Number(it.value).toFixed(1) + "%</div>";
          return html;
        }
      },
      series: [{
        type: "map",
        map: "world",
        roam: true,
        zoom: 1.18,
        layoutCenter: ["50%", "53%"],
        layoutSize: "172%",
        selectedMode: false,
        itemStyle: { areaColor: "#e8ecf2", borderColor: "#ffffff", borderWidth: 0.4 },
        emphasis: { disabled: true },
        select: { disabled: true },
        label: d.lmode === "group" ? {
          show: false,
          formatter: function (p) {
            var it = p.data;
            if (!it || it.zh === undefined) return "";
            var v = Number(it.value);
            return (it.group || it.zh) + "\n" + (v > 0 ? "+" : "") + v.toFixed(1) + "%";
          },
          color: "#1b2432",
          fontSize: 11,
          fontWeight: 600,
          lineHeight: 13,
          backgroundColor: "rgba(255,255,255,.88)",
          borderColor: "rgba(255,255,255,.96)",
          borderWidth: 1,
          borderRadius: 3,
          padding: [2, 5],
          textBorderWidth: 0,
          shadowBlur: 4,
          shadowColor: "rgba(20,40,70,.22)"
        } : d.lmode === "all" ? {
          show: true,
          formatter: function (p) {
            var it = p.data;
            if (!it || it.zh === undefined) return "";
            var v = Number(it.value);
            return "{n|" + it.zh + "}\n{v|" + (v > 0 ? "+" : "") + v.toFixed(1) + "%}";
          },
          fontSize: 9,
          lineHeight: 11,
          padding: [0, 1],
          rich: {
            n: { fontSize: 8.5, fontWeight: 500, lineHeight: 10 },
            v: { fontSize: 9.5, fontWeight: 700, lineHeight: 11 }
          }
        } : { show: false },
        data: d.data
      }]
    };
  }

  function buildExportMapCard(chart) {
    var card = el("section", "card em-card map-card");
    card.dataset.chartId = chart.id;

    var head = el("div", "card-head");
    head.appendChild(el("div", "card-id", chart.id));
    var tw = el("div", "card-title-wrap");
    tw.appendChild(el("h2", "card-title", chart.title));
    tw.appendChild(el("div", "card-sub", chart.subtitle || ""));
    head.appendChild(tw);
    card.appendChild(head);

    var months = (EXPORT && EXPORT.months) || [];
    var latest = (EXPORT && EXPORT.meta && EXPORT.meta.latestMonth) || months[months.length - 1];
    var curMonth = mpMonthOf(chart);
    var curMode = mpModeOf(chart);

    var bar = el("div", "em-toolbar");
    var mLab = el("label", "em-month-label");
    mLab.appendChild(el("span", "", "口径"));
    var mSel = el("select", "pmi-select em-month-select em-mode-select");
    [["cur", "当月"], ["cum", "累计"]].forEach(function (kv) {
      var o = el("option");
      o.value = kv[0];
      o.textContent = kv[1];
      mSel.appendChild(o);
    });
    mSel.value = curMode;
    mLab.appendChild(mSel);
    bar.appendChild(mLab);

    var lab = el("label", "em-month-label");
    lab.appendChild(el("span", "", "月份"));
    var sel = el("select", "pmi-select em-month-select");
    for (var i = months.length - 1; i >= 0; i--) {
      var opt = el("option");
      opt.value = months[i];
      opt.textContent = months[i];
      sel.appendChild(opt);
    }
    sel.value = curMonth || latest || "";
    lab.appendChild(sel);
    bar.appendChild(lab);

    var swLab = el("label", "em-month-label map-switch");
    swLab.appendChild(el("span", "", "标注"));
    var swSel = el("select", "pmi-select em-label-select");
    [["group", "地区汇总"], ["all", "各国数值"], ["off", "隐藏"]].forEach(function (kv) {
      var o = el("option");
      o.value = kv[0];
      o.textContent = kv[1];
      swSel.appendChild(o);
    });
    swSel.value = mpLabelOf(chart);
    swLab.appendChild(swSel);
    bar.appendChild(swLab);
    swSel.addEventListener("change", function () {
      mpLabelModes.set(chart.id, swSel.value);
      var inst = instances.get(chart.id);
      if (inst) inst.setOption(buildExportMapOption(chart), true);
    });

    var periodEl = el("span", "em-period", "—");
    bar.appendChild(periodEl);

    var legend = el("span", "em-legend");
    var lgMin = el("span", "num", "-");
    var lgBar = el("span", "em-lg-bar");
    var lgMax = el("span", "num", "+");
    legend.appendChild(lgMin);
    legend.appendChild(lgBar);
    legend.appendChild(lgMax);
    bar.appendChild(legend);
    var unitEl = el("span", "em-unit", "单位：% · 冷蓝=下降，暖红=增长");
    bar.appendChild(unitEl);
    card.appendChild(bar);

    var chartDiv = el("div", "chart map-chart");
    card.appendChild(chartDiv);

    function renderMetaOnly() {
      var d = exportMapData(chart);
      var isCum = d.mode === "cum";
      if (periodEl) periodEl.textContent = d.month + (isCum ? " 累计同比" : " 当月同比");
      if (lgMin) lgMin.textContent = "-" + Math.round(d.caps.neg) + "%";
      if (lgMax) lgMax.textContent = "+" + Math.round(d.caps.pos) + "%";
      if (unitEl) unitEl.textContent = "单位：% · " + (isCum ? "年初至当月累计出口额同比" : "当月出口额同比") +
        " · 冷蓝=下降，暖红=增长";
    }

    function refreshMap() {
      mpMonths.set(chart.id, sel.value);
      mpModes.set(chart.id, mSel.value);
      renderMetaOnly();
      var inst = instances.get(chart.id);
      if (inst) inst.setOption(buildExportMapOption(chart), true);
    }
    sel.addEventListener("change", refreshMap);
    mSel.addEventListener("change", refreshMap);
    renderMetaOnly();

    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "src", "数据来源：" + (chart.source || "—")));
    if (chart.note) foot.appendChild(el("span", "note", chart.note));
    if (chart.channel) foot.appendChild(el("span", "channel", chart.channel));
    foot.appendChild(el("span", "latest num", "最新 " + latest));
    card.dataset.latest = latest;
    card.appendChild(foot);
    return card;
  }

  function buildPlaceholderCard(chart) {
    var card = el("section", "card placeholder-card");
    card.dataset.chartId = chart.id;

    var head = el("div", "card-head");
    head.appendChild(el("div", "card-id", chart.id));
    var tw = el("div", "card-title-wrap");
    tw.appendChild(el("h2", "card-title", chart.title));
    tw.appendChild(el("div", "card-sub", chart.subtitle || ""));
    head.appendChild(tw);
    card.appendChild(head);

    var body = el("div", "placeholder-body");
    body.appendChild(el("div", "placeholder-mark", "⊞"));
    body.appendChild(el("div", "placeholder-text", chart.placeholderTip || "待接入数据"));
    card.appendChild(body);

    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "src", "数据来源：" + (chart.source || "—")));
    if (chart.channel) foot.appendChild(el("span", "channel", chart.channel));
    card.appendChild(foot);
    return card;
  }

  function buildTableCard(chart) {
    var card = el("section", "card ind-card");
    card.dataset.chartId = chart.id;

    var head = el("div", "card-head");
    head.appendChild(el("div", "card-id", chart.id));
    var tw = el("div", "card-title-wrap");
    tw.appendChild(el("h2", "card-title", chart.title));
    tw.appendChild(el("div", "card-sub", chart.subtitle || ""));
    head.appendChild(tw);
    card.appendChild(head);

    if (IND_TABLE && IND_TABLE.rows) {
      var scroll = el("div", "ind-table-scroll");
      scroll.appendChild(buildIndTable(IND_TABLE));
      card.appendChild(scroll);
    }

    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "src", "数据来源：" + (chart.source || "—")));
    if (chart.note) foot.appendChild(el("span", "note", chart.note));
    if (chart.channel) foot.appendChild(el("span", "channel", chart.channel));
    var last = IND_TABLE ? IND_TABLE.date : "";
    foot.appendChild(el("span", "latest num", "最新 " + last));
    card.dataset.latest = last;
    card.appendChild(foot);
    return card;
  }

  /* 经济预测明细表：覆盖 Excel 全部预测项（28 指标行 + 2 分组标题行），
     列序与原表一致：指标 | 中位数 | 12 家机构；中位数列高亮，数值正红负绿。
     B 列实际值全空、C 列按要求排除；单位随行不同（% / 万亿 / 美元每桶等）。 */
  function buildForecastTable() {
    if (!FCST || !FCST.rows) return null;
    var rows = FCST.rows, insts = FCST.meta.institutions;
    var wrap = el("div", "fcst-table-wrap");
    var cap = el("div", "ind-table-cap");
    cap.appendChild(el("span", "", "机构预测明细 · " + FCST.meta.forecast_year +
      " · 预测时间" + FCST.meta.vintage + "（单位随指标）"));
    cap.appendChild(el("span", "ind-total", "中位数取原表 D 列原值"));
    wrap.appendChild(cap);

    var table = el("table", "ind-table fcst-table");
    var thead = el("thead"), hr = el("tr");
    hr.appendChild(el("th", "fcst-th-name", "指标"));
    hr.appendChild(el("th", "fcst-th-med", "中位数"));
    insts.forEach(function (name) { hr.appendChild(el("th", "", name)); });
    thead.appendChild(hr);
    table.appendChild(thead);

    var tbody = el("tbody");
    rows.forEach(function (r) {
      if (r.type === "group") {
        var gr = el("tr", "fcst-group-row");
        var gc = el("td", "fcst-group-cell", r.name);
        gc.colSpan = insts.length + 2;
        gr.appendChild(gc);
        tbody.appendChild(gr);
        return;
      }
      var tr = el("tr");
      tr.appendChild(el("td", "it-name fcst-name" + (r.indent ? " fcst-indent" : ""), r.name));
      tr.appendChild(el("td", "fcst-med num " + (r.median >= 0 ? "up" : "down"), fmt(r.median, 1)));
      insts.forEach(function (name) {
        var v = r.values[name];
        tr.appendChild(el("td", "num " + (v >= 0 ? "up" : "down"),
          (v === null || v === undefined) ? "—" : fmt(v, 1)));
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    wrap.appendChild(table);
    return wrap;
  }

  function buildForecastTableCard(chart) {
    var card = el("section", "card");
    card.dataset.chartId = chart.id;

    var head = el("div", "card-head");
    head.appendChild(el("div", "card-id", chart.id));
    var tw = el("div", "card-title-wrap");
    tw.appendChild(el("h2", "card-title", chart.title));
    tw.appendChild(el("div", "card-sub", chart.subtitle || ""));
    head.appendChild(tw);
    card.appendChild(head);

    var t = buildForecastTable();
    if (t) {
      var scroll = el("div", "fcst-table-scroll");
      scroll.appendChild(t);
      card.appendChild(scroll);
    }

    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "src", "数据来源：" + (chart.source || "—")));
    if (chart.note) foot.appendChild(el("span", "note", chart.note));
    if (chart.channel) foot.appendChild(el("span", "channel", chart.channel));
    var last = chart.fixedLatest || (FCST && FCST.meta ? FCST.meta.vintage : "");
    foot.appendChild(el("span", "latest num", "最新 " + last));
    card.dataset.latest = last;
    card.appendChild(foot);
    return card;
  }

  /* ---------------------------- card render ---------------------------- */
  function buildCard(chart) {
    if (isExportMap(chart)) return buildExportMapCard(chart);
    if (isExportMatrix(chart)) return buildExportMatrixCard(chart);
    if (isExportProductTable(chart)) return buildExportProductTableCard(chart);
    if (isExportPullWaterfall(chart)) return buildExportPullWaterfallCard(chart);
    if (isExportCountryTable(chart)) return buildExportCountryTableCard(chart);
    if (isExportProductCountryTable(chart) || isExportCountryProductTable(chart)) return buildExportProductCountryCard(chart);
    if (isPlaceholder(chart)) return buildPlaceholderCard(chart);
    if (isForecastTable(chart)) return buildForecastTableCard(chart);
    if (isCpiTable(chart)) return buildCpiTableCard(chart);
    if (isCpiSeason(chart)) return buildCpiSeasonCard(chart);
    if (isCpiYoyTable(chart)) return buildCpiYoyTableCard(chart);
    if (isCpiYoyHistory(chart)) return buildCpiYoyHistoryCard(chart);
    if (isTableCard(chart)) return buildTableCard(chart);
    var card = el("section", "card");
    card.dataset.chartId = chart.id;
    if (isForecastChart(chart)) card.classList.add("forecast-card");

    var head = el("div", "card-head");
    head.appendChild(el("div", "card-id", chart.id));
    var tw = el("div", "card-title-wrap");
    tw.appendChild(el("h2", "card-title", chart.title));
    tw.appendChild(el("div", "card-sub", chart.subtitle || ""));
    head.appendChild(tw);

    // 主数值
    var statKey = chart.statKey || (chart.series && chart.series[0] && chart.series[0].key);
    var statSrc = isPmi(chart) ? null : (isSent(chart) ? sentSeries(chart) : seriesOf(statKey));
    var stat = el("div", "card-stat");
    if (statSrc) {
      var lt = lastTwo(statSrc.values);
      var statUnit = isSent(chart) ? (statSrc.unit || "") : (chart.unit || "");
      var va = el("div", "stat-value num", fmt(lt.last, isSent(chart) ? (statSrc.digits || 2) : 2) +
        '<span class="stat-unit">' + statUnit + "</span>");
      stat.appendChild(va);
      if (lt.prev !== null) {
        var diff = lt.last - lt.prev;
        var txt;
        if (chart.deltaMode === "bp") {
          txt = "较前值 " + (diff >= 0 ? "+" : "") + (diff * 100).toFixed(1) + " bp";
        } else {
          txt = (isSent(chart) ? "较上日 " : "较上期 ") + (diff >= 0 ? "+" : "") + diff.toFixed(2);
        }
        var dcls = "stat-delta num " + (diff >= 0 ? "up" : "down");
        stat.appendChild(el("div", dcls, txt));
      }
    }
    head.appendChild(stat);
    card.appendChild(head);

    // 区间按钮
    if (chart.ranges && chart.ranges.length) {
      var bar = el("div", "ranges");
      chart.ranges.forEach(function (r) {
        var btn = el("button", "range-btn" + (r.label === chart.default ? " active" : ""), r.label);
        btn.dataset.periods = r.periods === null ? "" : r.periods;
        btn.addEventListener("click", function () {
          bar.querySelectorAll(".range-btn").forEach(function (b) { b.classList.remove("active"); });
          btn.classList.add("active");
          applyRange(chart, r.periods);
        });
        bar.appendChild(btn);
      });
      // 放在标题行右侧
      var head2 = card.querySelector(".card-head");
      head2.appendChild(bar);
    }

    // PMI 控件行：视图切换 + 时间范围下拉 + 指标勾选框
    if (isPmi(chart)) {
      var pbar = el("div", "pmi-checks");
      // 视图切换：时间序列 / 季节性
      var vsw = el("div", "pmi-view-switch");
      [{ k: "series", t: "走势图" }, { k: "seasonal", t: "季节性" }].forEach(function (o) {
        var vb = el("button", "pmi-view-btn" + (pmiView(chart) === o.k ? " active" : ""), o.t);
        vb.addEventListener("click", function () {
          vsw.querySelectorAll(".pmi-view-btn").forEach(function (b) { b.classList.remove("active"); });
          vb.classList.add("active");
          pmiViews.set(chart.id, o.k);
          var inst = instances.get(chart.id);
          if (inst) inst.setOption(buildPmiOption(chart), true);
        });
        vsw.appendChild(vb);
      });
      pbar.appendChild(vsw);
      // 时间范围下拉
      var rngLab = el("label", "pmi-range-label", "时间范围");
      var sel = document.createElement("select");
      sel.className = "pmi-select";
      [{ v: 5, t: "最近5年" }, { v: 7, t: "最近7年" }, { v: 10, t: "最近10年" }, { v: 0, t: "全部" }].forEach(function (o) {
        var opt = document.createElement("option");
        opt.value = String(o.v);
        opt.textContent = o.t;
        if (o.v === pmiYears(chart)) opt.selected = true;
        sel.appendChild(opt);
      });
      sel.addEventListener("change", function () {
        pmiRange.set(chart.id, parseInt(sel.value, 10));
        var inst = instances.get(chart.id);
        if (inst) inst.setOption(buildPmiOption(chart), true);
      });
      rngLab.appendChild(sel);
      pbar.appendChild(rngLab);
      // 指标勾选框
      var state = pmiState(chart);
      Object.keys(PMI || {}).forEach(function (k) {
        var lab = el("label", "pmi-check");
        var cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = !!state[k];
        cb.addEventListener("change", function () {
          state[k] = cb.checked;
          var inst = instances.get(chart.id);
          if (inst) inst.setOption(buildPmiOption(chart), true);
        });
        lab.appendChild(cb);
        lab.appendChild(el("span", "", " " + (PMI[k].name || k)));
        pbar.appendChild(lab);
      });
      card.appendChild(pbar);
    }

    // 值 / 分位 切换
    if (chart.modeToggle) {
      var sw = el("div", "modes");
      [{ k: "raw", t: "值" }, { k: "pctl", t: "分位" }].forEach(function (o) {
        var b = el("button", "mode-btn" + (modeOf(chart) === o.k ? " active" : ""), o.t);
        b.addEventListener("click", function () {
          sw.querySelectorAll(".mode-btn").forEach(function (x) { x.classList.remove("active"); });
          b.classList.add("active");
          switchMode(chart, o.k);
        });
        sw.appendChild(b);
      });
      card.querySelector(".card-head").appendChild(sw);
    }

    var chartEl = el("div", "chart");
    chartEl.id = "chart-" + chart.id;
    card.appendChild(chartEl);

    var foot = el("div", "card-foot");
    var src = (isSent(chart) || isPmi(chart) || !chart.series || !chart.series[0])
      ? null : seriesOf(chart.series[0].key);
    // 每张图按自己的最后一个有效点标日期，不用全局 meta.end
    // （日期轴以成交额为准到 11-25，但换手率/两融/ERP 等滞后，统一标 11-25 会误导）
    var lastLabel = chart.fixedLatest || "";
    if (isPmi(chart)) {
      // PMI 取制造业最后一年最后一个有效月
      var mg = PMI && PMI.pmi_manufacturing;
      if (mg && mg.years.length) {
        var ly = mg.years[mg.years.length - 1], lv = mg.byYear[ly];
        for (var mi = 11; mi >= 0; mi--) {
          if (lv[mi] !== null && lv[mi] !== undefined) {
            lastLabel = ly + "-" + ("0" + (mi + 1)).slice(-2);
            break;
          }
        }
      }
    } else if (isSent(chart)) {
      var ss = sentSeries(chart);
      if (ss && SENT && ss.values) {
        for (var li = ss.values.length - 1; li >= 0; li--) {
          if (ss.values[li] !== null && ss.values[li] !== undefined) {
            lastLabel = SENT.dates[li];
            break;
          }
        }
      }
      if (!lastLabel && SENT && SENT.meta) lastLabel = SENT.meta.end;
    } else if (src) {
      lastLabel = src.labels ? src.labels[src.labels.length - 1] : src.dates[src.dates.length - 1];
    }
    foot.appendChild(el("span", "src", "数据来源：" + (chart.source || "—")));
    if (chart.note) foot.appendChild(el("span", "note", chart.note));
    if (chart.channel) foot.appendChild(el("span", "channel", chart.channel));
    foot.appendChild(el("span", "latest num", "最新 " + lastLabel));
    card.dataset.latest = lastLabel;   // 供顶栏按板块汇总日期
    card.appendChild(foot);

    return card;
  }

  function applyRange(chart, periods) {
    var inst = instances.get(chart.id);
    if (!inst) return;
    var n = xData(chart).length;
    var start = (!periods || periods >= n) ? 0 : ((n - periods) / n) * 100;
    inst.dispatchAction({ type: "dataZoom", start: start, end: 100 });
  }

  function switchMode(chart, mode) {
    var inst = instances.get(chart.id);
    if (!inst) { modes.set(chart.id, mode); return; }
    var dz = inst.getOption().dataZoom || [];
    var start = dz.length ? dz[0].start : 0;
    var end = dz.length ? dz[0].end : 100;
    modes.set(chart.id, mode);
    inst.setOption(buildOption(chart, mode), true);
    inst.dispatchAction({ type: "dataZoom", start: start, end: end });
  }

  /* --------------------------- 情绪总览面板 --------------------------- */
  function heatText(v) {
    if (v === null || v === undefined) return { label: "—", cls: "" };
    if (v >= 80) return { label: "过热", cls: "hot" };
    if (v >= 60) return { label: "偏热", cls: "warm" };
    if (v >= 40) return { label: "中性", cls: "mid" };
    if (v >= 20) return { label: "偏冷", cls: "cool" };
    return { label: "过冷", cls: "cold" };
  }

  var overviewInst = null;

  function tempOption() {
    var dates = (SENT && SENT.dates) || [];
    var vals = (SENT && SENT.summary && SENT.summary.temp) || [];
    var idx = (SENT && SENT.index && SENT.index.values) || [];
    var data = [], indexData = [];
    for (var i = 0; i < dates.length; i++) {
      if (vals[i] !== null && vals[i] !== undefined) data.push([dates[i], vals[i]]);
      if (idx[i] !== null && idx[i] !== undefined) indexData.push([dates[i], idx[i]]);
    }
    return {
      animationDuration: 480,
      animationEasing: "cubicOut",
      textStyle: { fontFamily: FONT },
      grid: { left: 6, right: 20, top: 28, bottom: 46, containLabel: true },
      legend: {
        top: 0, left: 0, icon: "roundRect", itemWidth: 9, itemHeight: 9, itemGap: 16,
        textStyle: { color: "#5f6773", fontSize: 11.5 }
      },
      tooltip: {
        trigger: "axis",
        position: tooltipPos,
        backgroundColor: "rgba(255,255,255,.98)",
        borderColor: "#e2e5ea", borderWidth: 1, padding: [9, 12],
        textStyle: { color: "#1a1f29", fontSize: 12 },
        extraCssText: "box-shadow:0 6px 20px rgba(20,28,45,.10);border-radius:8px;",
        axisPointer: { type: "line", lineStyle: { color: "#c3cbd8", width: 1, type: "dashed" } },
        formatter: function (params) {
          if (!params.length) return "";
          var head = params[0].axisValueLabel || params[0].axisValue;
          var rows = params.map(function (p) {
            var v = Array.isArray(p.value) ? p.value[1] : p.value;
            var isTemp = p.seriesName === "情绪温度";
            return '<div style="display:flex;align-items:center;gap:14px;justify-content:space-between;margin-top:5px">' +
              '<span style="color:#5f6773">' + p.marker + p.seriesName + "</span>" +
              '<span style="font-variant-numeric:tabular-nums;font-weight:600">' + fmt(v, isTemp ? 1 : 0) +
              '<span style="color:#949ba6;font-weight:400;font-size:11px"> ' + (isTemp ? "分位" : "点") + "</span></span></div>";
          }).join("");
          return '<div style="font-size:12px;font-weight:600;color:#1a1f29">' + head + "</div>" + rows;
        }
      },
      visualMap: {
        show: false, seriesIndex: 0, dimension: 1, min: 0, max: 100,
        inRange: { color: ["#17835b", "#3d8ea8", "#8a919e", "#e0913a", "#c8362f"] }
      },
      xAxis: {
        type: "time", boundaryGap: false,
        axisLine: { lineStyle: { color: "#e2e5ea" } }, axisTick: { show: false },
        axisLabel: {
          color: "#949ba6", fontSize: 11, hideOverlap: true, margin: 10,
          formatter: function (val) {
            var d = new Date(val);
            return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2);
          }
        },
        splitLine: { show: false }
      },
      yAxis: [
        {
          type: "value", min: 0, max: 100,
          axisLine: { show: false }, axisTick: { show: false },
          axisLabel: { color: "#949ba6", fontSize: 11, margin: 10 },
          splitLine: { lineStyle: { color: "#f0f2f6", type: "dashed" } }
        },
        {
          type: "value", scale: true,
          axisLine: { show: false }, axisTick: { show: false },
          axisLabel: {
            color: "#949ba6", fontSize: 11, margin: 10,
            formatter: function (v) { return v >= 1000 ? (v / 1000).toFixed(1) + "k" : v; }
          },
          splitLine: { show: false }
        }
      ],
      dataZoom: [
        { type: "inside", start: 0, end: 100, throttle: 60 },
        {
          type: "slider", start: 0, end: 100, height: 18, bottom: 4,
          borderColor: "transparent", backgroundColor: "#f6f7fa",
          fillerColor: "rgba(30,75,143,.13)", handleSize: "90%",
          handleStyle: { color: "#fff", borderColor: "#aab4c4", borderWidth: 1 },
          moveHandleSize: 5, moveHandleStyle: { color: "#c9d1de" },
          dataBackground: { lineStyle: { color: "#c2cad6", width: 1 }, areaStyle: { color: "#eceff5" } },
          selectedDataBackground: { lineStyle: { color: "#6f8ab5", width: 1 }, areaStyle: { color: "rgba(30,75,143,.14)" } },
          textStyle: { color: "#a4abb6", fontSize: 10 }, brushSelect: false
        }
      ],
      series: [
        {
          name: "情绪温度", type: "line", yAxisIndex: 0, showSymbol: false, sampling: "lttb",
          emphasis: { focus: "series" },
          lineStyle: { width: 2 },
          markLine: {
            silent: true, symbol: "none", animation: false,
            lineStyle: { color: "#c9d1de", type: "dashed", width: 1 }, label: { show: false },
            data: [{ yAxis: 20 }, { yAxis: 80 }]
          },
          data: data
        },
        {
          name: "万得全A", type: "line", yAxisIndex: 1, showSymbol: false, sampling: "lttb",
          emphasis: { focus: "series" },
          lineStyle: { width: 1.4, color: PALETTE.gray },
          itemStyle: { color: PALETTE.gray },
          data: indexData
        }
      ]
    };
  }

  function renderOverviewChart() {
    if (!SENT || !SENT.summary || !SENT.summary.temp) return;
    var elc = document.getElementById("overview-chart");
    if (!elc) return;
    if (!overviewInst) {
      overviewInst = echarts.init(elc, null, { renderer: "canvas" });
      if (window.ResizeObserver) {
        var ro = new ResizeObserver(function () {
          if (elc.clientWidth > 0) overviewInst.resize();
        });
        ro.observe(elc);
      }
    }
    overviewInst.setOption(tempOption(), true);
  }

  function buildOvTable() {
    var table = el("table", "ov-table");
    var thead = el("thead");
    var hr = el("tr");
    hr.appendChild(el("th", null, "维度"));
    hr.appendChild(el("th", null, "指标"));
    hr.appendChild(el("th", "ov-th-r", "最新值"));
    hr.appendChild(el("th", "ov-th-r", "历史分位"));
    thead.appendChild(hr);
    table.appendChild(thead);

    var tbody = el("tbody");
    var order = ["量", "价", "资金", "估值", "风险溢价"];
    var byGroup = {};
    SENT.summary.items.forEach(function (it) {
      var g = it.group || "其他";
      (byGroup[g] = byGroup[g] || []).push(it);
    });
    var groups = order.filter(function (g) { return byGroup[g]; });
    Object.keys(byGroup).forEach(function (g) {
      if (order.indexOf(g) < 0) groups.push(g);
    });

    groups.forEach(function (g) {
      var items = byGroup[g];
      items.forEach(function (it, idx) {
        var tr = el("tr");
        if (idx === 0) {
          var dim = el("td", "ov-dim");
          dim.rowSpan = items.length;
          var dot = el("span", "gd");
          dot.style.background = PALETTE[GROUP_COLOR[g]] || PALETTE.blue;
          var nm = el("span", "gd-name");
          nm.textContent = g;
          dim.appendChild(dot);
          dim.appendChild(nm);
          tr.appendChild(dim);
        }
        tr.appendChild(el("td", "ov-name", it.label));
        tr.appendChild(el("td", "ov-val num",
          (it.value === null || it.value === undefined)
            ? "—"
            : Number(it.value).toFixed(it.digits || 2) + '<span class="u">' + (it.unit || "") + "</span>"));
        var p = it.pctl;
        var tt = heatText(p);
        var pcell = el("td", "ov-pctl");
        var prow = el("div", "ov-prow");
        var bar = el("i", "ov-bar");
        var fill = el("i", "ov-bar-fill " + tt.cls);
        fill.style.width = (p === null ? 0 : Math.max(2, Math.min(100, p))) + "%";
        bar.appendChild(fill);
        prow.appendChild(bar);
        prow.appendChild(el("span", "ov-pnum num " + tt.cls,
          p === null ? "—" : p.toFixed(0)));
        pcell.appendChild(prow);
        tr.appendChild(pcell);
        tbody.appendChild(tr);
      });
    });
    table.appendChild(tbody);
    return table;
  }

  function buildOverview() {
    if (!SENT || !SENT.summary || !SENT.summary.items || !SENT.summary.items.length) return null;
    var sum = SENT.summary;
    var box = el("section", "overview");
    if (SENT.meta && SENT.meta.demo) {
      box.appendChild(el("div", "ov-demo", "示例数据 · 仅用于版式预览，不代表真实行情"));
    }

    // 左：情绪温度 · 分位均值 图
    var left = el("div", "ov-left");
    var h = heatText(sum.avg);
    var head = el("div", "ov-head");
    head.appendChild(el("div", "ov-k", "情绪温度 · 分位均值"));
    var vr = el("div", "ov-vrow");
    vr.appendChild(el("div", "ov-v num " + h.cls,
      (sum.avg === null ? "—" : sum.avg) + '<span class="ov-unit">分位</span>'));
    vr.appendChild(el("div", "ov-tag " + h.cls, h.label));
    head.appendChild(vr);
    left.appendChild(head);
    var chartEl = el("div", "ov-chart");
    chartEl.id = "overview-chart";
    left.appendChild(chartEl);
    left.appendChild(el("div", "ov-note",
      (SENT.meta ? SENT.meta.windowNote + " · 样本 " + SENT.meta.start + " 起" : "")));
    box.appendChild(left);

    // 右：按维度（量 / 价 / 资金 / 估值 / 风险溢价）分组的细分数据表格
    var right = el("div", "ov-right");
    right.appendChild(buildOvTable());
    box.appendChild(right);
    return box;
  }

  /* ------------------------------- pages ------------------------------- */
  function watchSize(card, inst, id) {
    if (!window.ResizeObserver) return;
    var target = card.querySelector(".chart");
    var raf = null;
    var ro = new ResizeObserver(function () {
      if (target.clientWidth <= 0) return;
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(function () { inst.resize(); });
    });
    ro.observe(target);
    observers.set(id, ro);
  }

  function renderPages() {
    var content = document.getElementById("content");
    var nav = document.getElementById("nav");

    CFG.pages.forEach(function (page, idx) {
      // parent 子页由父页 children 统一渲染导航按钮，这里仍生成页面 section
      var sec = el("div", "page");
      sec.id = "page-" + page.id;
      if (page.single) sec.classList.add("single");

      if (page.overview === "sentiment") {
        var ov = buildOverview();
        if (ov) sec.appendChild(ov);
      }

      var cards = CFG.charts.filter(function (c) { return c.page === page.id; })
        .sort(function (a, b) { return (a.order || a.id) - (b.order || b.id); });

      // 两列布局：先算每组卡片数，落单的最后一张占满整行，避免右半留空
      var groupTotal = {}, groupSeen = {};
      cards.forEach(function (c) {
        var g = c.group || "__page__";
        groupTotal[g] = (groupTotal[g] || 0) + 1;
      });

      var lastGroup = null;
      var rowWraps = {};
      cards.forEach(function (c) {
        var g = c.group || "__page__";
        if (c.group && c.group !== lastGroup) {
          lastGroup = c.group;
          sec.appendChild(el("div", "group-head",
            '<span class="gh-name">' + c.group + "</span>"));
        }
        groupSeen[g] = (groupSeen[g] || 0) + 1;
        var card = buildCard(c);
        if (!page.single && c.span2) card.classList.add("span-2");
        if (!page.single && !c.rowKey && !c.span2 && groupTotal[g] % 2 === 1 && groupSeen[g] === groupTotal[g]) {
          card.classList.add("span-2");
        }
        if (c.rowKey) {
          // 同一 rowKey 的卡片放进同一行容器（如 60/40 分栏）
          if (!rowWraps[c.rowKey]) {
            var wrapCls = "card-row";
            if (c.rowKey === "export19") wrapCls += " card-row-60-40";
            if (c.rowKey === "cpi22") wrapCls += " card-row-cpi";
            if (c.rowKey === "cpi24") wrapCls += " card-row-cpi";
            var wrap = el("div", wrapCls);
            rowWraps[c.rowKey] = wrap;
            sec.appendChild(wrap);
          }
          rowWraps[c.rowKey].appendChild(card);
        } else {
          sec.appendChild(card);
        }
      });

      content.appendChild(sec);

      // 带 parent 的页：导航按钮缩进挂在父页下，不单独占顶层
      if (page.parent) return;
      var btn = makeNavBtn(page, countNavCards(sec), false);
      nav.appendChild(btn);
      (page.children || []).forEach(function (childPage) {
        var childCfg = CFG.pages.filter(function (p) { return p.id === childPage.id; })[0];
        if (!childCfg) return;
        var childSec = document.getElementById("page-" + childCfg.id);
        var childBtn = makeNavBtn(childCfg, childSec ? countNavCards(childSec) : 0, true);
        nav.appendChild(childBtn);
      });
    });
  }

  // 卡片计数：占位卡不算有效图表，避免导航显示误导性的数字
  function countNavCards(sec) {
    return sec.querySelectorAll(".card:not(.placeholder-card)").length;
  }

  function makeNavBtn(page, count, isChild) {
    var btn = el("button", "nav-item" + (isChild ? " nav-child" : ""));
    btn.dataset.page = page.id;
    btn.innerHTML = '<span class="nav-label">' + (isChild ? "└ " : "") + page.name + "</span>" +
      (count > 0 ? '<span class="nav-count">' + count + "</span>" : "");
    btn.addEventListener("click", function () { location.hash = "#/" + page.id; });
    return btn;
  }

  function activate(pageId) {
    if (!CFG.pages.some(function (p) { return p.id === pageId; })) {
      pageId = CFG.pages[0].id;
    }
    currentPage = pageId;

    document.querySelectorAll(".page").forEach(function (p) {
      p.classList.toggle("active", p.id === "page-" + pageId);
    });
    document.querySelectorAll(".nav-item").forEach(function (b) {
      b.classList.toggle("active", b.dataset.page === pageId);
    });

    var page = CFG.pages.filter(function (p) { return p.id === pageId; })[0];
    document.getElementById("pageTitle").textContent = page.name;
    document.getElementById("pageDesc").textContent = page.desc || "";
    refreshTopDate(pageId);

    if (pageId === "sentiment") renderOverviewChart();

    requestAnimationFrame(function () {
      CFG.charts.filter(function (c) { return c.page === pageId; }).forEach(function (c) {
        if (isTableCard(c) || isCpiTable(c) || isCpiYoyTable(c) || isPlaceholder(c) || isExportMatrix(c) || isExportProductTable(c) || isExportProductCountryTable(c) || isExportCountryProductTable(c) || isExportCountryTable(c)) return;  // 纯表格卡/占位卡没有图表实例
        var card = document.querySelector('.card[data-chart-id="' + c.id + '"]');
        if (!card) return;
        var inst = instances.get(c.id);
        if (!inst) {
          inst = echarts.init(card.querySelector(".chart"), null, { renderer: "canvas" });
          inst.setOption(buildOption(c));
          instances.set(c.id, inst);
          if (isPmi(c)) {
            inst.on("legendselectchanged", function (p) {
              var st = pmiLegendState(c);
              Object.keys(p.selected || {}).forEach(function (nm) { st[nm] = p.selected[nm]; });
            });
          }
          watchSize(card, inst, c.id);
        } else {
          inst.resize();
        }
      });
    });
  }

  // 顶栏日期按板块取：该板块所有图最新有效日的最小值（最保守，保证每图都有数据）
  function refreshTopDate(pageId) {
    var updEl = document.getElementById("updatedAt");
    if (!updEl) return;
    var cards = document.querySelectorAll('#page-' + pageId + ' .card[data-latest]');
    var dates = [];
    cards.forEach(function (c) {
      var d = c.getAttribute("data-latest");
      if (d) dates.push(d);
    });
    dates.sort();
    var lastDate = dates.length ? dates[0] : "";
    var stale = false;
    if (lastDate) {
      // 只对 YYYY-MM-DD 日频日期判断新鲜度；季度标签（2026Q3 / 2026-09）跳过
      if (/^\d{4}-\d{2}-\d{2}$/.test(lastDate)) {
        var ts = new Date(lastDate + "T00:00:00").getTime();
        if (!isNaN(ts)) stale = (Date.now() - ts) / 86400000 > 7;
      }
      updEl.textContent = "数据至 " + lastDate + (stale ? " · 待更新" : "");
    } else {
      updEl.textContent = "—";
    }
    var upd = updEl.parentElement;
    if (upd) upd.classList.toggle("stale", stale);
  }

  /* ------------------------- 侧边栏收起/展开 ------------------------- */
  function initNavToggle() {
    var app = document.querySelector(".app");
    var btn = document.getElementById("navToggle");
    if (!app || !btn) return;
    var KEY = "board.navCollapsed";
    function apply(collapsed, persist) {
      app.classList.toggle("nav-collapsed", collapsed);
      var tip = collapsed ? "展开菜单" : "收起菜单";
      btn.title = tip;
      if (btn.setAttribute) {
        btn.setAttribute("aria-label", tip);
        btn.setAttribute("aria-expanded", collapsed ? "false" : "true");
      }
      if (persist) {
        try { localStorage.setItem(KEY, collapsed ? "1" : "0"); } catch (e) {}
      }
    }
    var saved = false;
    try { saved = localStorage.getItem(KEY) === "1"; } catch (e) {}
    apply(saved, false);
    btn.addEventListener("click", function () {
      apply(!app.classList.contains("nav-collapsed"), true);
      // 过渡结束后主动 resize 一次（ResizeObserver 也会随宽度变化触发）
      setTimeout(function () {
        instances.forEach(function (inst) {
          if (inst && inst.resize) inst.resize();
        });
      }, 260);
    });
  }

  /* ------------------------------- boot ------------------------------- */
  function boot() {
    if (!window.echarts || (!window.ECONOMIC_DATA && !window.ASSETS_DATA)) {
      document.getElementById("content").innerHTML =
        '<div style="padding:40px;color:#c8362f">脚本或数据加载失败，请确认 assets/vendor/echarts.min.js 与 data/economic-data.js / data/assets-data.js 是否存在。</div>';
      return;
    }

    document.title = CFG.title;

    initNavToggle();
    renderPages();

    window.addEventListener("hashchange", function () {
      activate(location.hash.replace("#/", "") || CFG.pages[0].id);
    });
    activate(location.hash.replace("#/", "") || CFG.pages[0].id);
  }

  boot();
})();
