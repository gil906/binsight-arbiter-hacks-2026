/* BinSight Frontend Controller — Interactive Triage, Cross-Panel Hover Linking & Analytics */

(function () {
  const state = {
    municipalities: [],
    presets: [],
    activeMunicipalityId: "seattle",
    useCustomRulebook: false,
    activePresetId: "greasy_pizza_box",
    selectedCondition: "",
    showAllPresets: false,
    lastResult: null,
    activeTab: "triage",
  };

  const els = {
    tabTriage: document.getElementById("tab-triage"),
    tabDashboard: document.getElementById("tab-dashboard"),
    viewTriage: document.getElementById("view-triage"),
    viewDashboard: document.getElementById("view-dashboard"),
    activeMuniLabel: document.getElementById("active-muni-label"),
    themeToggle: document.getElementById("theme-toggle"),
    guideToggle: document.getElementById("guide-toggle-btn"),
    guideSteps: document.getElementById("guide-steps"),
    muniPills: document.getElementById("muni-pills"),
    muniNote: document.getElementById("muni-note"),
    customBox: document.getElementById("custom-rulebook-box"),
    applyCustomBtn: document.getElementById("apply-custom-btn"),
    triageForm: document.getElementById("triage-form"),
    itemTextInput: document.getElementById("item-text-input"),
    imageUploadInput: document.getElementById("image-upload-input"),
    uploadStatusText: document.getElementById("upload-status-text"),
    presetsGrid: document.getElementById("presets-grid"),
    toggleMorePresets: document.getElementById("toggle-more-presets"),
    decisionHero: document.getElementById("decision-hero"),
    decisionBinBadge: document.getElementById("decision-bin-badge"),
    decisionItemName: document.getElementById("decision-item-name"),
    decisionHeadline: document.getElementById("decision-headline"),
    riskGaugeFill: document.getElementById("risk-gauge-fill"),
    riskScoreVal: document.getElementById("risk-score-val"),
    riskLevelVal: document.getElementById("risk-level-val"),
    splitSection: document.getElementById("split-section"),
    splitGrid: document.getElementById("split-grid"),
    prepList: document.getElementById("prep-list"),
    decisionWhy: document.getElementById("decision-why"),
    decisionMrf: document.getElementById("decision-mrf"),
    impactDiverted: document.getElementById("impact-diverted"),
    impactCost: document.getElementById("impact-cost"),
    impactCo2: document.getElementById("impact-co2"),
    wishTrapBadge: document.getElementById("wish-trap-badge"),
    inspectorOpenBtn: document.getElementById("inspector-open-btn"),
    openAuditFromCard: document.getElementById("open-audit-from-card"),
    inspectorCloseBtn: document.getElementById("inspector-close-btn"),
    drawerBackdrop: document.getElementById("drawer-backdrop"),
    inspectorDrawer: document.getElementById("inspector-drawer"),
    inspectorBody: document.getElementById("inspector-body"),
    dashMuniFilter: document.getElementById("dash-muni-filter"),
    exportCsvBtn: document.getElementById("export-csv-btn"),
    exportJsonBtn: document.getElementById("export-json-btn"),
    kpiDiverted: document.getElementById("kpi-diverted"),
    kpiDiversionRate: document.getElementById("kpi-diversion-rate"),
    kpiFines: document.getElementById("kpi-fines"),
    kpiInterceptions: document.getElementById("kpi-interceptions"),
    kpiCo2: document.getElementById("kpi-co2"),
    kpiDrop: document.getElementById("kpi-drop"),
    confusionTableBody: document.getElementById("confusion-table-body"),
    streamBars: document.getElementById("stream-bars"),
  };

  function getCustomRulebookPayload() {
    return {
      zip_code: document.getElementById("custom-zip").value.trim() || "98004",
      name: document.getElementById("custom-name").value.trim() || "Custom Municipality",
      region: "Custom ZIP",
      accepts_curbside_compost: document.getElementById("custom-compost").checked,
      accepts_pla_in_compost: document.getElementById("custom-pla").checked,
      accepts_soiled_paper_in_compost: document.getElementById("custom-soiled").checked,
      accepts_glass_curbside: document.getElementById("custom-glass").checked,
      accepts_cartons_recycle: true,
      accepts_clean_foil_recycle: true,
      mrf_contamination_fee_per_ton: Number(document.getElementById("custom-fee").value || 150),
      landfill_tipping_fee_per_ton: 115,
    };
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function setTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    els.themeToggle.textContent = theme === "dark" ? "Light" : "Dark";
    try {
      localStorage.setItem("binsight_theme", theme);
    } catch (_) {}
  }

  function initTheme() {
    let saved = "dark";
    try {
      saved = localStorage.getItem("binsight_theme") || "dark";
    } catch (_) {}
    setTheme(saved);
  }

  function switchTab(tab) {
    state.activeTab = tab;
    const isTriage = tab === "triage";
    els.tabTriage.classList.toggle("active", isTriage);
    els.tabDashboard.classList.toggle("active", !isTriage);
    els.viewTriage.classList.toggle("view-hidden", !isTriage);
    els.viewDashboard.classList.toggle("view-hidden", isTriage);
    if (!isTriage) {
      loadAnalytics();
    }
  }

  function toggleDrawer(open) {
    els.inspectorDrawer.classList.toggle("open", open);
    els.drawerBackdrop.classList.toggle("open", open);
  }

  function renderMunicipalities() {
    els.muniPills.innerHTML = "";
    state.municipalities.forEach((muni) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "muni-pill" + (!state.useCustomRulebook && state.activeMunicipalityId === muni.id ? " active" : "");
      btn.textContent = muni.name;
      btn.addEventListener("click", () => {
        state.useCustomRulebook = false;
        state.activeMunicipalityId = muni.id;
        els.customBox.classList.add("hidden");
        renderMunicipalities();
        runCurrentTriage(false);
      });
      els.muniPills.appendChild(btn);
    });

    const customBtn = document.createElement("button");
    customBtn.type = "button";
    customBtn.className = "muni-pill" + (state.useCustomRulebook ? " active" : "");
    customBtn.textContent = "+ Custom ZIP";
    customBtn.addEventListener("click", () => {
      state.useCustomRulebook = true;
      els.customBox.classList.remove("hidden");
      renderMunicipalities();
      runCurrentTriage(false);
    });
    els.muniPills.appendChild(customBtn);

    if (state.useCustomRulebook) {
      const custom = getCustomRulebookPayload();
      els.activeMuniLabel.textContent = `${custom.name} (${custom.zip_code})`;
      els.muniNote.textContent = `Custom ZIP ${custom.zip_code} rulebook — Compost: ${
        custom.accepts_curbside_compost ? "Yes" : "No"
      } • PLA in Compost: ${custom.accepts_pla_in_compost ? "Yes" : "No"} • MRF Fine: $${
        custom.mrf_contamination_fee_per_ton
      }/ton.`;
    } else {
      const active = state.municipalities.find((m) => m.id === state.activeMunicipalityId);
      if (active) {
        els.activeMuniLabel.textContent = active.name;
        els.muniNote.textContent = `${active.agency}: ${active.notes} (MRF surcharge: $${active.mrf_contamination_fee_per_ton}/ton).`;
      }
    }
  }

  function renderPresets() {
    const visible = state.showAllPresets ? state.presets : state.presets.filter((p) => p.featured);
    els.presetsGrid.innerHTML = "";
    visible.forEach((item) => {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "preset-card" + (state.activePresetId === item.id ? " active" : "");
      card.innerHTML = `
        <div class="preset-top">
          <span class="preset-name">${escapeHtml(item.name)}</span>
        </div>
        <div class="preset-tag">${escapeHtml(item.material_tag)}</div>
        <div class="preset-sub">${escapeHtml(item.subtitle)}</div>
      `;
      card.addEventListener("click", () => {
        state.activePresetId = item.id;
        els.itemTextInput.value = "";
        renderPresets();
        runCurrentTriage(true);
      });
      els.presetsGrid.appendChild(card);
    });
    els.toggleMorePresets.textContent = state.showAllPresets
      ? "Show fewer items"
      : `Show ${state.presets.length - 6} more ambiguous items`;
  }

  function applyCrossHover(partId) {
    document.querySelectorAll("[data-part-id]").forEach((el) => {
      el.classList.toggle("linked-highlight", Boolean(partId) && el.dataset.partId === partId);
    });
  }

  function renderDecision(result) {
    state.lastResult = result;
    els.decisionHero.className = `decision-hero stream-${result.bin_decision}`;
    els.decisionBinBadge.textContent = result.bin_label;
    els.decisionItemName.textContent = result.item_name;
    els.decisionHeadline.textContent = result.summary_headline;

    // Animated circular contamination risk gauge
    const circumference = 2 * Math.PI * 32;
    const score = Math.max(0, Math.min(100, result.contamination_risk_score));
    const offset = circumference - (score / 100) * circumference;
    els.riskGaugeFill.style.strokeDasharray = `${circumference}`;
    els.riskGaugeFill.style.strokeDashoffset = `${offset}`;
    const gaugeColor =
      score >= 85 ? "#f87171" : score >= 60 ? "#fbbf24" : score >= 30 ? "#38bdf8" : "#34d399";
    els.riskGaugeFill.style.stroke = gaugeColor;
    els.riskScoreVal.textContent = `${score}`;
    els.riskLevelVal.textContent = result.risk_level.toUpperCase();

    // Split actions with cross-panel hover linking
    if (result.split_actions && result.split_actions.length > 0) {
      els.splitSection.classList.remove("view-hidden");
      els.splitGrid.innerHTML = "";
      result.split_actions.forEach((part) => {
        const card = document.createElement("div");
        card.className = "split-card";
        card.dataset.partId = part.part_id;
        card.innerHTML = `
          <span class="split-pill pill-${escapeHtml(part.bin_stream)}">${escapeHtml(part.bin_stream)}</span>
          <div class="split-part-name">${escapeHtml(part.part_label)}</div>
          <div class="split-part-desc">${escapeHtml(part.instruction)}</div>
        `;
        card.addEventListener("mouseenter", () => applyCrossHover(part.part_id));
        card.addEventListener("mouseleave", () => applyCrossHover(null));
        els.splitGrid.appendChild(card);
      });
    } else {
      els.splitSection.classList.add("view-hidden");
      els.splitGrid.innerHTML = "";
    }

    // Prep steps
    els.prepList.innerHTML = "";
    (result.prep_steps || []).forEach((step) => {
      const row = document.createElement("div");
      row.className = "prep-step";
      if (step.part_id) {
        row.dataset.partId = step.part_id;
        row.addEventListener("mouseenter", () => applyCrossHover(step.part_id));
        row.addEventListener("mouseleave", () => applyCrossHover(null));
      }
      row.innerHTML = `
        <span class="prep-num">${step.step_number}</span>
        <div class="prep-body">
          <strong>${escapeHtml(step.action)}</strong>
          <span>${escapeHtml(step.detail)}</span>
        </div>
      `;
      els.prepList.appendChild(row);
    });

    els.decisionWhy.textContent = result.why;
    els.decisionMrf.textContent = result.mrf_reality;
    els.impactDiverted.textContent = `${result.mrf_impact.diverted_lbs.toFixed(2)} lbs`;
    els.impactCost.textContent = `$${result.mrf_impact.avoided_contamination_cost_usd.toFixed(2)}`;
    els.impactCo2.textContent = `${result.mrf_impact.co2e_saved_kg.toFixed(2)} kg`;
    els.wishTrapBadge.textContent = result.mrf_impact.wish_cycling_trap
      ? "Wish-Cycling Trap Intercepted"
      : "Clean Stream Recovery Verified";

    renderInspector(result);
  }

  function renderInspector(result) {
    const trace = result.audit_trace;
    const rulesHtml = (trace.applied_rules || [])
      .map(
        (r) => `
      <div class="rule-trace-card">
        <div class="rule-id">${escapeHtml(r.rule_id)} · ${escapeHtml(r.source)}</div>
        <div style="margin-top:4px;font-weight:600;">${escapeHtml(r.effect)}</div>
        <div style="margin-top:3px;font-size:11.5px;color:var(--text-muted);">Signal: ${escapeHtml(r.matched_signal)}</div>
      </div>`
      )
      .join("");

    els.inspectorBody.innerHTML = `
      <div class="kv-grid">
        <div class="kv-item"><div class="kv-k">Triage ID</div><div class="kv-v">${escapeHtml(result.triage_id)}</div></div>
        <div class="kv-item"><div class="kv-k">Engine Mode</div><div class="kv-v">${escapeHtml(trace.engine_mode)}</div></div>
        <div class="kv-item"><div class="kv-k">Rulebook</div><div class="kv-v">${escapeHtml(trace.rulebook_version)}</div></div>
        <div class="kv-item"><div class="kv-k">Latency</div><div class="kv-v">${trace.latency_ms} ms</div></div>
        <div class="kv-item"><div class="kv-k">Confidence</div><div class="kv-v">${Math.round(trace.confidence * 100)}%</div></div>
        <div class="kv-item"><div class="kv-k">Resin / Material</div><div class="kv-v">${escapeHtml(trace.resin_code || trace.detected_material_id)}</div></div>
      </div>
      <div>
        <p class="section-label">Applied Municipal &amp; MRF Rules</p>
        <div style="display:flex;flex-direction:column;gap:8px;">${rulesHtml}</div>
      </div>
      <div class="rule-trace-card">
        <div class="rule-id">MRF HAZARD CATEGORY</div>
        <div style="margin-top:4px;">${escapeHtml(result.mrf_impact.mrf_hazard_category)} · Est. weight ${result.mrf_impact.estimated_weight_lbs} lbs</div>
      </div>
    `;
  }

  async function runCurrentTriage(recordToLedger) {
    const text = els.itemTextInput.value.trim();
    const payload = {
      municipality_id: state.activeMunicipalityId,
      preset_id: text ? null : state.activePresetId,
      item_text: text || null,
      condition: state.selectedCondition || null,
      custom_rulebook: state.useCustomRulebook ? getCustomRulebookPayload() : null,
      record_to_ledger: recordToLedger,
    };

    const res = await fetch("/api/triage", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) return;
    const data = await res.json();
    renderDecision(data);
  }

  async function handleImageUpload(file) {
    if (!file) return;
    els.uploadStatusText.textContent = `Analyzing ${file.name}...`;
    const formData = new FormData();
    formData.append("file", file);
    formData.append("municipality_id", state.activeMunicipalityId);
    if (els.itemTextInput.value.trim()) {
      formData.append("hint_text", els.itemTextInput.value.trim());
    }
    if (state.selectedCondition) {
      formData.append("condition", state.selectedCondition);
    }
    if (state.useCustomRulebook) {
      formData.append("custom_rulebook_json", JSON.stringify(getCustomRulebookPayload()));
    }
    const res = await fetch("/api/triage/image", {
      method: "POST",
      body: formData,
    });
    if (res.ok) {
      const data = await res.json();
      els.uploadStatusText.textContent = `Analyzed photo: ${file.name}`;
      renderDecision(data);
    } else {
      els.uploadStatusText.textContent = "Could not process photo. Try JPG, PNG, or WebP.";
    }
  }

  async function loadAnalytics() {
    const muni = els.dashMuniFilter.value || "all";
    els.exportCsvBtn.href = `/api/analytics/export.csv?municipality_id=${encodeURIComponent(muni)}`;
    els.exportJsonBtn.href = `/api/analytics/export.json?municipality_id=${encodeURIComponent(muni)}`;

    const res = await fetch(`/api/analytics?municipality_id=${encodeURIComponent(muni)}`);
    if (!res.ok) return;
    const data = await res.json();

    els.kpiDiverted.textContent = `${data.diverted_lbs.toFixed(1)} lbs`;
    els.kpiDiversionRate.textContent = `${data.diversion_rate_pct}% diversion rate (${data.total_triages} items)`;
    els.kpiFines.textContent = `$${data.avoided_contamination_fines_usd.toFixed(2)}`;
    els.kpiInterceptions.textContent = `${data.high_risk_interceptions} high-risk traps intercepted`;
    els.kpiCo2.textContent = `${data.co2e_saved_kg.toFixed(1)} kg`;
    els.kpiDrop.textContent = `-${data.estimated_contamination_reduction_pct.toFixed(1)}%`;

    els.confusionTableBody.innerHTML = (data.top_confusion_items || [])
      .map(
        (item) => `
      <tr>
        <td><strong>${escapeHtml(item.item_name)}</strong></td>
        <td>${item.triage_count}</td>
        <td>${item.avg_contamination_risk}/100</td>
        <td>$${item.avoided_cost_usd.toFixed(2)}</td>
        <td><span class="split-pill pill-${escapeHtml(item.primary_bin)}">${escapeHtml(item.primary_bin)}</span></td>
      </tr>`
      )
      .join("");

    const streamMeta = [
      { key: "recycle", label: "Recycle", color: "#38bdf8" },
      { key: "compost", label: "Compost", color: "#34d399" },
      { key: "split", label: "Split Stream", color: "#fbbf24" },
      { key: "trash", label: "Trash", color: "#94a3b8" },
      { key: "hazmat", label: "HazMat Drop-Off", color: "#f87171" },
    ];
    const total = Math.max(1, data.total_triages);
    els.streamBars.innerHTML = streamMeta
      .map((s) => {
        const count = data.stream_breakdown[s.key] || 0;
        const pct = Math.round((count / total) * 100);
        return `
        <div class="bar-row">
          <div class="bar-head"><span>${s.label}</span><span>${count} (${pct}%)</span></div>
          <div class="bar-track"><div class="bar-fill" style="width:${pct}%;background:${s.color};"></div></div>
        </div>`;
      })
      .join("");
  }

  function bindEvents() {
    els.tabTriage.addEventListener("click", () => switchTab("triage"));
    els.tabDashboard.addEventListener("click", () => switchTab("dashboard"));

    els.themeToggle.addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme") || "dark";
      setTheme(current === "dark" ? "light" : "dark");
    });

    els.guideToggle.addEventListener("click", () => {
      const collapsed = els.guideSteps.classList.toggle("collapsed");
      els.guideToggle.textContent = collapsed ? "Show guide" : "Hide guide";
      els.guideToggle.setAttribute("aria-expanded", String(!collapsed));
    });

    els.inspectorOpenBtn.addEventListener("click", () => toggleDrawer(true));
    els.openAuditFromCard.addEventListener("click", () => toggleDrawer(true));
    els.inspectorCloseBtn.addEventListener("click", () => toggleDrawer(false));
    els.drawerBackdrop.addEventListener("click", () => toggleDrawer(false));

    els.triageForm.addEventListener("submit", (e) => {
      e.preventDefault();
      runCurrentTriage(true);
    });

    els.applyCustomBtn.addEventListener("click", () => {
      renderMunicipalities();
      runCurrentTriage(true);
    });

    els.imageUploadInput.addEventListener("change", (e) => {
      if (e.target.files && e.target.files[0]) {
        handleImageUpload(e.target.files[0]);
      }
    });

    document.querySelectorAll(".chip-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedCondition = btn.dataset.condition || "";
        document.querySelectorAll(".chip-btn").forEach((b) => b.classList.toggle("active", b === btn));
        runCurrentTriage(false);
      });
    });

    els.toggleMorePresets.addEventListener("click", () => {
      state.showAllPresets = !state.showAllPresets;
      renderPresets();
    });

    els.dashMuniFilter.addEventListener("change", () => loadAnalytics());
  }

  async function bootstrap() {
    initTheme();
    bindEvents();

    const [munisRes, presetsRes] = await Promise.all([
      fetch("/api/municipalities"),
      fetch("/api/presets"),
    ]);
    state.municipalities = await munisRes.json();
    state.presets = await presetsRes.json();

    state.municipalities.forEach((m) => {
      const opt = document.createElement("option");
      opt.value = m.id;
      opt.textContent = m.name;
      els.dashMuniFilter.appendChild(opt);
    });

    renderMunicipalities();
    renderPresets();
    await runCurrentTriage(false);
  }

  bootstrap();
})();
