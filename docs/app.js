/* ==========================================================================
   China Macroeconomic & Recession Forecasting Dashboard — Interactive Logic
   Apache ECharts 5 + Real-Time Logistic Scenario Stress-Test Engine
   ========================================================================== */

(function () {
  "use strict";

  const PALETTE = {
    navy: "#1E3A5F",
    crimson: "#B83227",
    amber: "#C27814",
    jade: "#1F6E5C",
    bronze: "#7A4924",
    slate: "#565E6B",
    gridLine: "#EAE5DC",
    axisText: "#6C7482",
    recessionFill: "rgba(184, 50, 39, 0.10)",
    pillarColors: {
      credit: "#1E3A5F",
      property: "#B83227",
      activity: "#1F6E5C",
      deflation: "#C27814",
      trade_fx: "#7A4924",
      markets: "#4D648D",
    },
  };

  let DATA = null;
  let timelineChart = null;
  let timelineYears = 20;
  let timelineMode = "composite";
  let activePillarFilter = "all";
  let pillarRangeYears = 15;
  let activeStructuralMetric = "broad_money_gdp";
  let indicatorCharts = [];
  let structuralChart = null;
  let simChart = null;

  const resizeCharts = () => {
    [timelineChart, structuralChart, simChart, ...indicatorCharts].forEach((c) => {
      if (c && !c.isDisposed()) c.resize();
    });
  };
  window.addEventListener("resize", () => requestAnimationFrame(resizeCharts));

  function formatDelta(val, suffix = "", invertGood = false) {
    if (val === null || val === undefined || Number.isNaN(val)) return { text: "—", cls: "" };
    const sign = val > 0 ? "+" : "";
    const text = `${sign}${val.toFixed(1)}${suffix} (3M)`;
    let cls = "";
    if (Math.abs(val) >= 0.2) {
      if (invertGood) {
        cls = val > 0 ? "delta-up-stress" : "delta-down-stress";
      } else {
        cls = val > 0 ? "delta-down-stress" : "delta-up-stress";
      }
    }
    return { text, cls };
  }

  function stressColor(score) {
    if (score >= 68) return PALETTE.crimson;
    if (score >= 55) return PALETTE.amber;
    if (score >= 42) return PALETTE.navy;
    return PALETTE.jade;
  }

  function classifyRegime(prob) {
    if (prob >= 65) return { label: "Recession Alert", level: "high" };
    if (prob >= 45) return { label: "Elevated Slowdown Risk", level: "elevated" };
    if (prob >= 25) return { label: "Late-Cycle Watch", level: "moderate" };
    return { label: "Expansionary / Benign", level: "low" };
  }

  function formatUtcShort(isoStr) {
    if (!isoStr) return "—";
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return isoStr;
    return d.toISOString().slice(0, 16).replace("T", " ") + " UTC";
  }

  function buildDownturnMarkAreas(datesArray, isAnnual = false, showLabel = true) {
    if (!DATA || !DATA.historical_downturns || !datesArray.length) return [];
    const minD = datesArray[0];
    const maxD = datesArray[datesArray.length - 1];
    const areas = [];

    for (const ep of DATA.historical_downturns) {
      const sKey = isAnnual ? ep.start.slice(0, 4) : ep.start.slice(0, 7);
      const eKey = isAnnual ? ep.end.slice(0, 4) : ep.end.slice(0, 7);
      if (eKey < minD || sKey > maxD) continue;
      const clampedStart = sKey < minD ? minD : sKey;
      const clampedEnd = eKey > maxD ? maxD : eKey;
      areas.push([
        {
          xAxis: clampedStart,
          itemStyle: { color: PALETTE.recessionFill },
          label: {
            show: showLabel,
            position: "insideTop",
            formatter: ep.short,
            color: "#8F2A21",
            fontSize: 10,
            fontFamily: "IBM Plex Mono, monospace",
            distance: 4,
          },
        },
        { xAxis: clampedEnd },
      ]);
    }
    return areas;
  }

  /* ---------- Render Header & Overview ---------- */

  function renderHeader() {
    const m = DATA.metadata;
    document.getElementById("meta-as-of").textContent = m.as_of_month || "—";
    document.getElementById("meta-updated").textContent = formatUtcShort(m.generated_at_utc);
    document.getElementById("meta-next-run").textContent = formatUtcShort(m.next_scheduled_update_utc);
    const s = m.sources_summary;
    document.getElementById("meta-sources").textContent = `${s.live} live / ${s.cached} cached (${s.total})`;
  }

  function renderOverview() {
    const h = DATA.headline;
    const prob = h.recession_prob_12m;
    const arcLen = 361.3;
    const arcEl = document.getElementById("gauge-arc");
    const offset = arcLen * (1 - Math.max(0, Math.min(100, prob)) / 100);
    arcEl.style.transition = "stroke-dashoffset 0.9s cubic-bezier(0.22, 1, 0.36, 1), stroke 0.4s ease";
    arcEl.style.stroke = prob >= 65 ? PALETTE.crimson : prob >= 45 ? PALETTE.amber : prob >= 25 ? PALETTE.navy : PALETTE.jade;
    requestAnimationFrame(() => {
      arcEl.style.strokeDashoffset = offset.toFixed(1);
    });

    document.getElementById("headline-prob").textContent = `${prob.toFixed(1)}%`;
    const badge = document.getElementById("regime-badge");
    badge.textContent = h.regime.label;
    badge.className = `regime-badge regime-${h.regime.level}`;

    const dProb = formatDelta(h.recession_prob_delta_3m, " pp", true);
    const dEl = document.getElementById("headline-prob-delta");
    dEl.textContent = dProb.text;
    dEl.className = `delta-chip ${dProb.cls}`;

    document.getElementById("regime-summary").textContent = h.regime.summary;

    const metrics = DATA.model.metrics;
    document.getElementById("model-auc").textContent = metrics.roc_auc.toFixed(3);
    document.getElementById("model-brier").textContent = metrics.brier_score.toFixed(3);
    document.getElementById("model-sample").textContent = `${metrics.train_months} mos`;

    // Composite & 6-pillar scorecard
    document.getElementById("headline-composite").textContent = h.composite_stress.toFixed(1);
    const dComp = formatDelta(h.composite_delta_3m, " pts", true);
    const dcEl = document.getElementById("headline-composite-delta");
    dcEl.textContent = dComp.text;
    dcEl.className = `delta-chip ${dComp.cls}`;

    const scorecard = document.getElementById("pillar-scorecard");
    scorecard.innerHTML = "";
    DATA.pillars.forEach((p) => {
      const delta = formatDelta(p.delta_3m, "", true);
      const color = stressColor(p.score);
      const row = document.createElement("div");
      row.className = "pillar-row";
      row.title = `${p.description} (Click to inspect charts)`;
      row.innerHTML = `
        <div class="pillar-name-col">
          <span class="pillar-name">${p.name}</span>
          <span class="pillar-meta">Wt ${p.weight_pct}% · Lead ${p.lead_months}</span>
        </div>
        <div class="meter-track">
          <div class="meter-fill" style="width:${Math.min(100, Math.max(0, p.score))}%; background:${color};"></div>
          <div class="meter-neutral-mark" title="Neutral (50)"></div>
        </div>
        <div class="pillar-score" style="color:${color};">${p.score.toFixed(1)}</div>
        <div class="pillar-delta ${delta.cls}">${delta.text.replace(" (3M)", "")}</div>
      `;
      row.addEventListener("click", () => {
        activePillarFilter = p.id;
        syncButtonGroup("#pillar-filter-tabs", "pillar", p.id);
        renderIndicatorGrid();
        document.getElementById("pillars-section").scrollIntoView({ behavior: "smooth" });
      });
      scorecard.appendChild(row);
    });

    // KPI ticker strip
    const kpis = [
      {
        label: "Real GDP / Deflator (Latest Yr)",
        val:
          h.latest_real_gdp_pct !== null
            ? `${h.latest_real_gdp_pct.toFixed(2)}%`
            : "—",
        sub:
          h.latest_gdp_deflator_pct !== null
            ? `GDP Deflator: ${h.latest_gdp_deflator_pct >= 0 ? "+" : ""}${h.latest_gdp_deflator_pct.toFixed(2)}%`
            : "World Bank WDI",
      },
      {
        label: "OECD Leading Indicator (CLI)",
        val: h.latest_oecd_cli.value !== null ? h.latest_oecd_cli.value.toFixed(2) : "—",
        sub: `Trend = 100 · ${h.latest_oecd_cli.date || ""}`,
      },
      {
        label: "NBS vs. Caixin Mfg PMI",
        val:
          h.latest_nbs_pmi.value !== null
            ? `${h.latest_nbs_pmi.value.toFixed(1)} / ${h.latest_caixin_pmi.value !== null ? h.latest_caixin_pmi.value.toFixed(1) : "—"}`
            : "—",
        sub: `50 = neutral · ${h.latest_nbs_pmi.date || ""}`,
      },
      {
        label: "National Home Prices (YoY)",
        val:
          h.latest_property_yoy.value !== null
            ? `${h.latest_property_yoy.value >= 0 ? "+" : ""}${h.latest_property_yoy.value.toFixed(2)}%`
            : "—",
        sub: `BIS Residential · ${h.latest_property_yoy.date || ""}`,
      },
      {
        label: "10-Year CGB Sovereign Yield",
        val: h.latest_cgb_10y.value !== null ? `${h.latest_cgb_10y.value.toFixed(2)}%` : "—",
        sub: `ChinaBond · ${h.latest_cgb_10y.date || ""}`,
      },
    ];

    const strip = document.getElementById("kpi-strip");
    strip.innerHTML = kpis
      .map(
        (k) => `
      <div class="kpi-tile">
        <div class="kpi-label">${k.label}</div>
        <div class="kpi-val">${k.val}</div>
        <div class="kpi-sub">${k.sub}</div>
      </div>`
      )
      .join("");
  }

  /* ---------- Render Main Risk Timeline ---------- */

  function sliceByYears(dates, arraysMap, years) {
    if (!years || years <= 0 || !dates.length) {
      return { dates, arrays: arraysMap };
    }
    const lastYear = parseInt(dates[dates.length - 1].slice(0, 4), 10);
    const cutoff = `${lastYear - years}-${dates[dates.length - 1].slice(5, 7)}`;
    const idx = dates.findIndex((d) => d >= cutoff);
    const start = idx >= 0 ? idx : 0;
    const sliced = {};
    for (const [k, arr] of Object.entries(arraysMap)) {
      sliced[k] = arr.slice(start);
    }
    return { dates: dates.slice(start), arrays: sliced };
  }

  function renderTimeline() {
    const el = document.getElementById("chart-timeline");
    if (!timelineChart) {
      timelineChart = echarts.init(el);
    }

    const tl = DATA.timeline;
    const allArrays = {
      composite: tl.composite_stress,
      prob: tl.recession_prob_12m,
      ...tl.pillar_scores,
    };
    const { dates, arrays } = sliceByYears(tl.dates, allArrays, timelineYears);
    const markAreas = buildDownturnMarkAreas(dates, false);

    let series = [];
    if (timelineMode === "composite") {
      series = [
        {
          name: "12M Growth-Recession Probability (%)",
          type: "line",
          data: arrays.prob,
          smooth: 0.2,
          showSymbol: false,
          lineStyle: { width: 2.6, color: PALETTE.crimson },
          itemStyle: { color: PALETTE.crimson },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: "rgba(184, 50, 39, 0.22)" },
              { offset: 1, color: "rgba(184, 50, 39, 0.01)" },
            ]),
          },
          markArea: { silent: true, data: markAreas },
          markLine: {
            silent: true,
            symbol: "none",
            lineStyle: { type: "dashed", color: "#9A8F80", width: 1 },
            label: {
              formatter: "50% Alert Line",
              position: "insideEndTop",
              fontFamily: "IBM Plex Mono, monospace",
              fontSize: 10,
              color: "#6C7482",
            },
            data: [{ yAxis: 50 }],
          },
        },
        {
          name: "Composite Macro Stress Index (0–100)",
          type: "line",
          data: arrays.composite,
          smooth: 0.2,
          showSymbol: false,
          lineStyle: { width: 2.1, color: PALETTE.navy },
          itemStyle: { color: PALETTE.navy },
        },
      ];
    } else {
      series = DATA.pillars.map((p, idx) => ({
        name: p.short,
        type: "line",
        data: arrays[p.id],
        smooth: 0.2,
        showSymbol: false,
        lineStyle: { width: 1.9, color: PALETTE.pillarColors[p.id] },
        itemStyle: { color: PALETTE.pillarColors[p.id] },
        markArea: idx === 0 ? { silent: true, data: markAreas } : undefined,
      }));
    }

    timelineChart.setOption(
      {
        animationDuration: 450,
        tooltip: {
          trigger: "axis",
          backgroundColor: "#FFFFFF",
          borderColor: "#DFD9CD",
          borderWidth: 1,
          textStyle: { color: "#14181F", fontFamily: "IBM Plex Mono, monospace", fontSize: 12 },
        },
        legend: {
          top: 0,
          left: 0,
          textStyle: { fontFamily: "IBM Plex Sans, sans-serif", fontSize: 12, color: "#48505D" },
        },
        grid: { left: 46, right: 20, top: 40, bottom: 62 },
        xAxis: {
          type: "category",
          data: dates,
          axisLine: { lineStyle: { color: "#C7BFB0" } },
          axisLabel: { color: PALETTE.axisText, fontFamily: "IBM Plex Mono, monospace", fontSize: 11 },
        },
        yAxis: {
          type: "value",
          min: 0,
          max: 100,
          splitLine: { lineStyle: { color: PALETTE.gridLine } },
          axisLabel: {
            color: PALETTE.axisText,
            fontFamily: "IBM Plex Mono, monospace",
            fontSize: 11,
            formatter: "{value}",
          },
        },
        dataZoom: [
          { type: "inside" },
          {
            type: "slider",
            height: 22,
            bottom: 8,
            borderColor: "#DFD9CD",
            fillerColor: "rgba(30, 58, 95, 0.12)",
            handleStyle: { color: PALETTE.navy },
            textStyle: { fontFamily: "IBM Plex Mono, monospace", fontSize: 10 },
          },
        ],
        series,
      },
      true
    );

    // Downturn regime legend
    const leg = document.getElementById("downturn-legend");
    leg.innerHTML = DATA.historical_downturns
      .map(
        (ep) =>
          `<span class="downturn-item" title="${ep.summary}"><span class="downturn-swatch"></span><strong>${ep.short}</strong> ${ep.label.replace(ep.short + " ", "")}</span>`
      )
      .join("");
  }

  /* ---------- Render 6-Pillar Indicator Explorer ---------- */

  function renderIndicatorGrid() {
    indicatorCharts.forEach((c) => {
      if (c && !c.isDisposed()) c.dispose();
    });
    indicatorCharts = [];

    const grid = document.getElementById("indicator-grid");
    grid.innerHTML = "";

    const pillarKeys =
      activePillarFilter === "all" ? DATA.pillars.map((p) => p.id) : [activePillarFilter];

    const cards = [];
    pillarKeys.forEach((pid) => {
      const list = DATA.indicators[pid] || [];
      list.forEach((cfg) => cards.push({ ...cfg, pillarId: pid }));
    });

    cards.forEach((cfg, i) => {
      const chartId = `ind-chart-${cfg.id}-${i}`;
      const latestVal =
        cfg.latest && cfg.latest.value !== null ? cfg.latest.value.toFixed(2) : "—";
      const latestDate = cfg.latest && cfg.latest.date ? cfg.latest.date : "";

      const card = document.createElement("article");
      card.className = "chart-card";
      card.innerHTML = `
        <div class="chart-card-head">
          <div>
            <h3 class="chart-card-title">${cfg.title}</h3>
            <p class="chart-card-sub">${cfg.subtitle}</p>
          </div>
          <div class="chart-latest">
            <div class="chart-latest-val">${latestVal}</div>
            <div class="chart-latest-date">${cfg.unit} · ${latestDate}</div>
          </div>
        </div>
        <div id="${chartId}" class="chart-box"></div>
        <div class="chart-foot">
          <span>${cfg.source}</span>
          <span>${cfg.threshold_label || ""}</span>
        </div>
      `;
      grid.appendChild(card);

      // Union & sort dates across series in this card
      const dateSet = new Set();
      cfg.series.forEach((s) => s.data.forEach((pt) => dateSet.add(pt[0])));
      let allDates = Array.from(dateSet).sort();

      if (pillarRangeYears > 0 && allDates.length > 0) {
        const lastY = parseInt(allDates[allDates.length - 1].slice(0, 4), 10);
        const cutoff = `${lastY - pillarRangeYears}-${allDates[allDates.length - 1].slice(5, 7)}`;
        const idx = allDates.findIndex((d) => d >= cutoff);
        if (idx > 0) allDates = allDates.slice(idx);
      }

      const markAreas = buildDownturnMarkAreas(allDates, false, false);

      const eSeries = cfg.series.map((s, sIdx) => {
        const map = new Map(s.data);
        const aligned = allDates.map((d) => (map.has(d) ? map.get(d) : null));
        const isArea = s.type === "area";
        const isBar = s.type === "bar";
        const obj = {
          name: s.name,
          type: isBar ? "bar" : "line",
          data: aligned,
          showSymbol: false,
          smooth: 0.15,
          itemStyle: { color: s.color },
          lineStyle: isBar ? undefined : { width: 2, color: s.color },
          areaStyle: isArea ? { color: s.color, opacity: 0.14 } : undefined,
        };
        if (sIdx === 0) {
          obj.markArea = { silent: true, data: markAreas };
          if (cfg.threshold !== null && cfg.threshold !== undefined) {
            obj.markLine = {
              silent: true,
              symbol: "none",
              lineStyle: { type: "dashed", color: "#8C8476", width: 1 },
              label: { show: false },
              data: [{ yAxis: cfg.threshold }],
            };
          }
        }
        return obj;
      });

      const chart = echarts.init(document.getElementById(chartId));
      chart.setOption({
        animationDuration: 350,
        tooltip: {
          trigger: "axis",
          backgroundColor: "#FFFFFF",
          borderColor: "#DFD9CD",
          borderWidth: 1,
          textStyle: { color: "#14181F", fontFamily: "IBM Plex Mono, monospace", fontSize: 11 },
        },
        legend: {
          show: cfg.series.length > 1,
          top: 0,
          left: 0,
          itemWidth: 14,
          textStyle: { fontFamily: "IBM Plex Sans, sans-serif", fontSize: 11, color: "#48505D" },
        },
        grid: { left: 48, right: 14, top: cfg.series.length > 1 ? 30 : 14, bottom: 26 },
        xAxis: {
          type: "category",
          data: allDates,
          axisLine: { lineStyle: { color: "#C7BFB0" } },
          axisLabel: { color: PALETTE.axisText, fontFamily: "IBM Plex Mono, monospace", fontSize: 10 },
        },
        yAxis: {
          type: "value",
          scale: true,
          splitLine: { lineStyle: { color: PALETTE.gridLine } },
          axisLabel: { color: PALETTE.axisText, fontFamily: "IBM Plex Mono, monospace", fontSize: 10 },
        },
        series: eSeries,
      });
      indicatorCharts.push(chart);
    });
  }

  /* ---------- Render 50-Year Structural Charts (1976-2026) ---------- */

  function render50YearCharts() {
    const s = DATA.structural_50y;
    const years = s.years.map(String);
    const annualAreas = buildDownturnMarkAreas(years, true);

    // Latest callouts
    const lastGdpIdx = s.real_gdp_growth.map((v, i) => (v !== null ? i : -1)).filter((i) => i >= 0).pop();
    if (lastGdpIdx !== undefined) {
      document.getElementById("latest-50y-gdp").innerHTML = `
        <div class="chart-latest-val">${s.real_gdp_growth[lastGdpIdx].toFixed(2)}%</div>
        <div class="chart-latest-date">Real GDP (${years[lastGdpIdx]})</div>
      `;
    }
    const lastScaleIdx = s.nominal_gdp_usd_t.map((v, i) => (v !== null ? i : -1)).filter((i) => i >= 0).pop();
    if (lastScaleIdx !== undefined) {
      document.getElementById("latest-50y-scale").innerHTML = `
        <div class="chart-latest-val">$${s.nominal_gdp_usd_t[lastScaleIdx].toFixed(2)}T</div>
        <div class="chart-latest-date">Nominal GDP (${years[lastScaleIdx]})</div>
      `;
    }

    // Chart A: Real GDP Growth vs GDP Deflator
    const cGdp = echarts.init(document.getElementById("chart-50y-gdp"));
    cGdp.setOption({
      animationDuration: 400,
      tooltip: {
        trigger: "axis",
        backgroundColor: "#FFFFFF",
        borderColor: "#DFD9CD",
        textStyle: { color: "#14181F", fontFamily: "IBM Plex Mono, monospace", fontSize: 11 },
      },
      legend: {
        top: 0,
        left: 0,
        textStyle: { fontFamily: "IBM Plex Sans, sans-serif", fontSize: 11, color: "#48505D" },
      },
      grid: { left: 46, right: 16, top: 34, bottom: 28 },
      xAxis: {
        type: "category",
        data: years,
        axisLabel: { color: PALETTE.axisText, fontFamily: "IBM Plex Mono, monospace", fontSize: 10 },
      },
      yAxis: {
        type: "value",
        splitLine: { lineStyle: { color: PALETTE.gridLine } },
        axisLabel: {
          color: PALETTE.axisText,
          fontFamily: "IBM Plex Mono, monospace",
          fontSize: 10,
          formatter: "{value}%",
        },
      },
      series: [
        {
          name: "Real GDP Growth (%)",
          type: "bar",
          data: s.real_gdp_growth,
          itemStyle: { color: "rgba(30, 58, 95, 0.72)", borderRadius: [2, 2, 0, 0] },
          markArea: { silent: true, data: annualAreas },
        },
        {
          name: "GDP Deflator (%)",
          type: "line",
          data: s.gdp_deflator,
          smooth: 0.2,
          showSymbol: false,
          lineStyle: { width: 2.3, color: PALETTE.crimson },
          itemStyle: { color: PALETTE.crimson },
          markLine: {
            silent: true,
            symbol: "none",
            lineStyle: { type: "dashed", color: "#8C8476" },
            label: { show: false },
            data: [{ yAxis: 0 }],
          },
        },
      ],
    });
    indicatorCharts.push(cGdp);

    // Chart B: 50-Year Annual Stress Index + Nominal GDP ($T)
    const cStress = echarts.init(document.getElementById("chart-50y-stress"));
    cStress.setOption({
      animationDuration: 400,
      tooltip: {
        trigger: "axis",
        backgroundColor: "#FFFFFF",
        borderColor: "#DFD9CD",
        textStyle: { color: "#14181F", fontFamily: "IBM Plex Mono, monospace", fontSize: 11 },
      },
      legend: {
        top: 0,
        left: 0,
        textStyle: { fontFamily: "IBM Plex Sans, sans-serif", fontSize: 11, color: "#48505D" },
      },
      grid: { left: 46, right: 48, top: 34, bottom: 28 },
      xAxis: {
        type: "category",
        data: years,
        axisLabel: { color: PALETTE.axisText, fontFamily: "IBM Plex Mono, monospace", fontSize: 10 },
      },
      yAxis: [
        {
          type: "value",
          min: 0,
          max: 100,
          splitLine: { lineStyle: { color: PALETTE.gridLine } },
          axisLabel: { color: PALETTE.axisText, fontFamily: "IBM Plex Mono, monospace", fontSize: 10 },
        },
        {
          type: "value",
          splitLine: { show: false },
          axisLabel: {
            color: PALETTE.axisText,
            fontFamily: "IBM Plex Mono, monospace",
            fontSize: 10,
            formatter: "${value}T",
          },
        },
      ],
      series: [
        {
          name: "50Y Macro Stress Index",
          type: "line",
          yAxisIndex: 0,
          data: s.annual_stress_index,
          smooth: 0.25,
          showSymbol: false,
          lineStyle: { width: 2.4, color: PALETTE.crimson },
          itemStyle: { color: PALETTE.crimson },
          markArea: { silent: true, data: annualAreas },
        },
        {
          name: "Nominal GDP (USD T)",
          type: "line",
          yAxisIndex: 1,
          data: s.nominal_gdp_usd_t,
          smooth: 0.2,
          showSymbol: false,
          lineStyle: { width: 2, color: PALETTE.jade },
          itemStyle: { color: PALETTE.jade },
          areaStyle: { color: PALETTE.jade, opacity: 0.08 },
        },
      ],
    });
    indicatorCharts.push(cStress);

    renderStructuralToggleChart();
  }

  function renderStructuralToggleChart() {
    const s = DATA.structural_50y;
    const years = s.years.map(String);
    const metaMap = {
      broad_money_gdp: { name: "Broad Money M2 (% of GDP)", color: PALETTE.navy },
      investment_gdp: { name: "Gross Capital Formation / Investment (% of GDP)", color: PALETTE.bronze },
      trade_gdp: { name: "Total Merchandise & Services Trade (% of GDP)", color: PALETTE.jade },
      fdi_gdp: { name: "Net Foreign Direct Investment Inflows (% of GDP)", color: PALETTE.crimson },
    };
    const m = metaMap[activeStructuralMetric];
    const el = document.getElementById("chart-50y-structural");
    if (!structuralChart) {
      structuralChart = echarts.init(el);
    }
    structuralChart.setOption(
      {
        animationDuration: 350,
        tooltip: {
          trigger: "axis",
          backgroundColor: "#FFFFFF",
          borderColor: "#DFD9CD",
          textStyle: { color: "#14181F", fontFamily: "IBM Plex Mono, monospace", fontSize: 11 },
        },
        grid: { left: 52, right: 20, top: 18, bottom: 28 },
        xAxis: {
          type: "category",
          data: years,
          axisLabel: { color: PALETTE.axisText, fontFamily: "IBM Plex Mono, monospace", fontSize: 11 },
        },
        yAxis: {
          type: "value",
          scale: true,
          splitLine: { lineStyle: { color: PALETTE.gridLine } },
          axisLabel: {
            color: PALETTE.axisText,
            fontFamily: "IBM Plex Mono, monospace",
            fontSize: 11,
            formatter: "{value}%",
          },
        },
        series: [
          {
            name: m.name,
            type: "line",
            data: s[activeStructuralMetric],
            smooth: 0.2,
            showSymbol: false,
            lineStyle: { width: 2.5, color: m.color },
            itemStyle: { color: m.color },
            areaStyle: { color: m.color, opacity: 0.11 },
            markArea: { silent: true, data: buildDownturnMarkAreas(years, true) },
          },
        ],
      },
      true
    );
  }

  /* ---------- Render Interactive Scenario Stress-Test Lab ---------- */

  function initSimulator() {
    const coeffs = DATA.model.coefficients;
    const container = document.getElementById("sim-sliders");
    container.innerHTML = "";

    coeffs.pillars.forEach((p) => {
      const row = document.createElement("div");
      row.className = "slider-item";
      const valStr = p.latest_score.toFixed(1);
      row.innerHTML = `
        <div class="slider-label">
          ${p.name}
          <small>β = ${p.beta.toFixed(2)} · Base ${valStr}</small>
        </div>
        <input
          type="range"
          min="1"
          max="99"
          step="0.1"
          value="${valStr}"
          data-pillar-sim="${p.id}"
          aria-label="${p.name} stress score"
        />
        <div class="slider-val" id="sim-val-${p.id}">${valStr}</div>
      `;
      container.appendChild(row);
    });

    container.querySelectorAll("input[type='range']").forEach((inp) => {
      inp.addEventListener("input", () => {
        document.getElementById(`sim-val-${inp.dataset.pillarSim}`).textContent = Number(inp.value).toFixed(1);
        document.querySelectorAll("#scenario-presets .btn-preset").forEach((b) => b.classList.remove("active"));
        recomputeSimulation();
      });
    });

    const presets = {
      baseline: Object.fromEntries(coeffs.pillars.map((p) => [p.id, Number(p.latest_score.toFixed(1))])),
      property_spiral: { credit: 78, property: 92, activity: 76, deflation: 84, trade_fx: 65, markets: 82 },
      tariff_shock: { credit: 62, property: 76, activity: 78, deflation: 70, trade_fx: 90, markets: 78 },
      credit_stimulus: { credit: 26, property: 48, activity: 34, deflation: 38, trade_fx: 42, markets: 32 },
    };

    document.querySelectorAll("#scenario-presets .btn-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.preset;
        const vals = presets[key];
        if (!vals) return;
        document.querySelectorAll("#scenario-presets .btn-preset").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        Object.entries(vals).forEach(([pid, v]) => {
          const slider = container.querySelector(`input[data-pillar-sim="${pid}"]`);
          if (slider) {
            slider.value = v;
            document.getElementById(`sim-val-${pid}`).textContent = Number(v).toFixed(1);
          }
        });
        recomputeSimulation();
      });
    });

    recomputeSimulation();
  }

  function recomputeSimulation() {
    const coeffs = DATA.model.coefficients;
    let logit = coeffs.intercept;
    const contribs = [];

    coeffs.pillars.forEach((p) => {
      const slider = document.querySelector(`input[data-pillar-sim="${p.id}"]`);
      const score = slider ? parseFloat(slider.value) : p.latest_score;
      const x = (score - coeffs.scale_center) / coeffs.scale_divisor;
      const c = p.beta * x;
      logit += c;
      contribs.push({ name: p.short, value: Number(c.toFixed(3)) });
    });

    const clamped = Math.max(-15, Math.min(15, logit));
    const prob = (1 / (1 + Math.exp(-clamped))) * 100;
    const reg = classifyRegime(prob);
    const baseProb = DATA.headline.recession_prob_12m;
    const diff = prob - baseProb;

    document.getElementById("sim-prob-val").textContent = `${prob.toFixed(1)}%`;
    const rBadge = document.getElementById("sim-regime-badge");
    rBadge.textContent = reg.label;
    rBadge.className = `regime-badge regime-${reg.level}`;

    const diffEl = document.getElementById("sim-delta-baseline");
    diffEl.textContent = `${diff >= 0 ? "+" : ""}${diff.toFixed(1)} pp vs. current baseline`;
    diffEl.className = `delta-chip ${Math.abs(diff) < 0.2 ? "" : diff > 0 ? "delta-up-stress" : "delta-down-stress"}`;

    const el = document.getElementById("chart-sim-contrib");
    if (!simChart) {
      simChart = echarts.init(el);
    }
    simChart.setOption(
      {
        animationDuration: 220,
        tooltip: {
          trigger: "axis",
          axisPointer: { type: "shadow" },
          backgroundColor: "#FFFFFF",
          borderColor: "#DFD9CD",
          textStyle: { color: "#14181F", fontFamily: "IBM Plex Mono, monospace", fontSize: 11 },
        },
        grid: { left: 74, right: 20, top: 14, bottom: 26 },
        xAxis: {
          type: "value",
          splitLine: { lineStyle: { color: PALETTE.gridLine } },
          axisLabel: { color: PALETTE.axisText, fontFamily: "IBM Plex Mono, monospace", fontSize: 10 },
        },
        yAxis: {
          type: "category",
          data: contribs.map((c) => c.name),
          axisLabel: { color: "#14181F", fontFamily: "IBM Plex Sans, sans-serif", fontSize: 11 },
        },
        series: [
          {
            name: "Log-Odds Contribution",
            type: "bar",
            data: contribs.map((c) => ({
              value: c.value,
              itemStyle: {
                color: c.value >= 0 ? PALETTE.crimson : PALETTE.jade,
                borderRadius: c.value >= 0 ? [0, 3, 3, 0] : [3, 0, 0, 3],
              },
            })),
          },
        ],
      },
      true
    );
  }

  /* ---------- Render Audit Table ---------- */

  function renderAuditTable() {
    const tbody = document.getElementById("audit-tbody");
    tbody.innerHTML = DATA.audit
      .map(
        (row) => `
      <tr>
        <td><strong>${row.name}</strong></td>
        <td class="mono">${row.pillar}</td>
        <td class="mono">${row.tier}</td>
        <td>${row.source} <span class="mono" style="color:#6C7482;">(${row.series_id})</span></td>
        <td class="mono">${row.freq}</td>
        <td class="mono">${row.start_date || "—"} → ${row.end_date || "—"}</td>
        <td class="mono">${row.latest_value !== null ? row.latest_value : "—"} ${row.unit}</td>
        <td><span class="status-pill status-${row.status}">${row.status}</span></td>
      </tr>`
      )
      .join("");
  }

  /* ---------- UI Event Bindings ---------- */

  function syncButtonGroup(selector, dataAttr, activeVal) {
    document.querySelectorAll(`${selector} .btn-seg`).forEach((btn) => {
      btn.classList.toggle("active", String(btn.dataset[dataAttr]) === String(activeVal));
    });
  }

  function wireControls() {
    document.querySelectorAll("#timeline-range-btns .btn-seg").forEach((btn) => {
      btn.addEventListener("click", () => {
        timelineYears = parseInt(btn.dataset.years, 10);
        syncButtonGroup("#timeline-range-btns", "years", timelineYears);
        renderTimeline();
      });
    });

    document.querySelectorAll("#timeline-mode-btns .btn-seg").forEach((btn) => {
      btn.addEventListener("click", () => {
        timelineMode = btn.dataset.mode;
        syncButtonGroup("#timeline-mode-btns", "mode", timelineMode);
        renderTimeline();
      });
    });

    document.querySelectorAll("#pillar-filter-tabs .btn-seg").forEach((btn) => {
      btn.addEventListener("click", () => {
        activePillarFilter = btn.dataset.pillar;
        syncButtonGroup("#pillar-filter-tabs", "pillar", activePillarFilter);
        renderIndicatorGrid();
      });
    });

    document.querySelectorAll("#pillar-range-btns .btn-seg").forEach((btn) => {
      btn.addEventListener("click", () => {
        pillarRangeYears = parseInt(btn.dataset.years, 10);
        syncButtonGroup("#pillar-range-btns", "years", pillarRangeYears);
        renderIndicatorGrid();
      });
    });

    document.querySelectorAll("#structural-metric-btns .btn-seg").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeStructuralMetric = btn.dataset.metric;
        syncButtonGroup("#structural-metric-btns", "metric", activeStructuralMetric);
        renderStructuralToggleChart();
      });
    });

    // Active section highlight in sticky nav
    const navLinks = Array.from(document.querySelectorAll(".nav-link"));
    const sections = navLinks.map((a) => document.querySelector(a.getAttribute("href"))).filter(Boolean);
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            navLinks.forEach((l) => l.classList.toggle("active", l.getAttribute("href") === `#${entry.target.id}`));
          }
        });
      },
      { rootMargin: "-25% 0px -65% 0px" }
    );
    sections.forEach((sec) => observer.observe(sec));
  }

  /* ---------- Boot ---------- */

  async function boot() {
    try {
      const resp = await fetch("data/dashboard_data.json", { cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      DATA = await resp.json();

      document.getElementById("loading-state").hidden = true;
      document.getElementById("dashboard-content").hidden = false;

      renderHeader();
      renderOverview();
      wireControls();
      renderTimeline();
      renderIndicatorGrid();
      render50YearCharts();
      initSimulator();
      renderAuditTable();
    } catch (err) {
      document.getElementById("loading-state").textContent =
        `Failed to load dashboard_data.json (${err.message}). Run python scripts/update_dashboard.py first.`;
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
