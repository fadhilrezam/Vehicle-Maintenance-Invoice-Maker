const state = {
  projects: [],
  currentProject: null,
  activeTab: "upload",
  selectedTermin: 1,
  selectedVehicleId: null,
  exportTermin: 1,
  transferCtx: null,
  editRabItemId: null,
  itemDistCtx: null, // { itemId, terminNo }
  projectNameModalCtx: null, // { mode: 'create' | 'rename', projectId?: number }
};

const fmtRp = (n) =>
  "Rp " + Math.round(Number(n || 0)).toLocaleString("id-ID");

const fmtNum = (n) =>
  Number(n || 0).toLocaleString("id-ID");

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function toast(msg, type = "info") {
  const wrap = document.getElementById("toastContainer");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  wrap.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      msg = data.detail || msg;
    } catch (_) {}
    throw new Error(msg);
  }
  return res.json();
}

// --- Initialization & Project List ---
async function loadProjectList(selectId = null) {
  const data = await api("/api/projects");
  state.projects = data.projects || [];
  renderSidebar();

  const targetId =
    selectId ||
    (state.currentProject ? state.currentProject.id : null) ||
    (state.projects[0] ? state.projects[0].id : null);

  if (targetId && state.projects.some((p) => p.id === targetId)) {
    await selectProject(targetId);
  } else {
    state.currentProject = null;
    renderAll();
  }
}

function renderSidebar() {
  const listEl = document.getElementById("projectList");
  if (!state.projects.length) {
    listEl.innerHTML = `<div style="padding:18px 10px;color:#94a3b8;font-size:12.5px;text-align:center;">Belum ada project tersimpan.</div>`;
    return;
  }

  listEl.innerHTML = state.projects
    .map((p) => {
      const isActive = state.currentProject && state.currentProject.id === p.id;
      const tMeta = p.termin_meta || {};
      const tBadges = Object.values(tMeta)
        .sort((a, b) => a.termin_no - b.termin_no)
        .map((tm) => {
          if (tm.locked) return `T${tm.termin_no}:Kunci`;
          if (tm.ready) return `T${tm.termin_no}:Ready`;
          return `T${tm.termin_no}:Kosong`;
        })
        .join(" · ");
      return `
        <div class="project-item ${isActive ? "active" : ""}" data-pid="${p.id}">
          <div class="project-item-title">${esc(p.name)}</div>
          <div class="project-item-meta">
            <span>${p.vehicle_count || 0} plat</span>
            <span>&bull;</span>
            <span>${fmtRp(p.rab_total || 0)}</span>
          </div>
          ${tBadges ? `<div class="project-item-meta" style="color:#cbd5e1;">${esc(tBadges)}</div>` : ""}
          <button class="project-rename-btn" data-rename-pid="${p.id}" title="Ubah Nama Project">&#9998;</button>
          <button class="project-del-btn" data-del-pid="${p.id}" title="Hapus Project">&times;</button>
        </div>
      `;
    })
    .join("");

  listEl.querySelectorAll(".project-item").forEach((el) => {
    el.addEventListener("click", (e) => {
      if (e.target.closest("[data-del-pid]") || e.target.closest("[data-rename-pid]")) return;
      selectProject(Number(el.dataset.pid));
    });
  });

  listEl.querySelectorAll("[data-rename-pid]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const pid = Number(btn.dataset.renamePid);
      const proj = state.projects.find((x) => x.id === pid);
      openProjectNameModal("rename", pid, proj ? proj.name : "");
    });
  });

  listEl.querySelectorAll("[data-del-pid]").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const pid = Number(btn.dataset.delPid);
      const proj = state.projects.find((x) => x.id === pid);
      if (!confirm(`Hapus project "${proj ? proj.name : pid}" dari database lokal?`)) return;
      await api(`/api/projects/${pid}`, { method: "DELETE" });
      toast("Project dihapus.", "info");
      if (state.currentProject && state.currentProject.id === pid) {
        state.currentProject = null;
      }
      await loadProjectList();
    });
  });
}

function openProjectNameModal(mode = "create", projectId = null, currentName = "") {
  state.projectNameModalCtx = { mode, projectId };
  document.getElementById("pmTitle").textContent =
    mode === "rename" ? "Ubah Nama Project" : "Buat Project Baru";
  document.getElementById("pmSubtitle").textContent =
    mode === "rename"
      ? "Ganti nama project ini agar mudah dikenali di daftar sebelah kiri."
      : "Beri nama project sendiri agar mudah dilacak antar kontrak atau periode servis.";
  document.getElementById("btnConfirmProjectName").textContent =
    mode === "rename" ? "Simpan Nama" : "Buat Project";
  const inp = document.getElementById("pmNameInput");
  inp.value = currentName || "";
  document.getElementById("projectNameModal").classList.add("open");
  setTimeout(() => {
    inp.focus();
    inp.select();
  }, 30);
}

async function submitProjectNameModal() {
  const ctx = state.projectNameModalCtx;
  if (!ctx) return;
  const nameVal = document.getElementById("pmNameInput").value.trim();
  if (!nameVal) {
    toast("Nama project tidak boleh kosong.", "error");
    document.getElementById("pmNameInput").focus();
    return;
  }
  try {
    if (ctx.mode === "create") {
      const p = await api("/api/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: nameVal }),
      });
      document.getElementById("projectNameModal").classList.remove("open");
      state.currentProject = p;
      state.activeTab = "upload";
      await loadProjectList(p.id);
      toast(`Project "${nameVal}" berhasil dibuat.`, "success");
    } else {
      const updated = await api(`/api/projects/${ctx.projectId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: nameVal }),
      });
      document.getElementById("projectNameModal").classList.remove("open");
      if (state.currentProject && state.currentProject.id === ctx.projectId) {
        applyProjectState(updated);
      } else {
        await loadProjectList();
      }
      toast(`Nama project diubah menjadi "${nameVal}".`, "success");
    }
  } catch (err) {
    toast(err.message, "error");
  }
}

function createNewProject() {
  openProjectNameModal("create", null, "");
}

async function selectProject(pid) {
  try {
    const proj = await api(`/api/projects/${pid}`);
    applyProjectState(proj);
  } catch (err) {
    toast(err.message, "error");
  }
}

function applyProjectState(proj) {
  state.currentProject = proj;
  const readyTermins = (proj.validation && proj.validation.ready_termins) || [];
  if (!proj.termin_meta || !proj.termin_meta[String(state.selectedTermin)]) {
    state.selectedTermin = readyTermins[0] || 1;
  }
  if (!proj.termin_meta || !proj.termin_meta[String(state.exportTermin)]) {
    state.exportTermin = readyTermins[0] || 1;
  }
  // Refresh sidebar summary lightly
  state.projects = state.projects.map((sp) =>
    sp.id === proj.id
      ? {
          ...sp,
          name: proj.name,
          termin_meta: proj.termin_meta,
          vehicle_count: (proj.vehicles || []).length,
          rab_total: (proj.items || []).reduce((acc, it) => acc + Number(it.total_amount || 0), 0),
        }
      : sp
  );
  renderSidebar();
  renderAll();
}

function setTab(tabName) {
  state.activeTab = tabName;
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((sec) => {
    sec.style.display = sec.id === `tab-${tabName}` ? "block" : "none";
  });
}

// --- Master Render ---
function renderAll() {
  const proj = state.currentProject;
  const noView = document.getElementById("noProjectView");
  const topbar = document.getElementById("topbar");
  const tabsNav = document.getElementById("tabsNav");

  if (!proj) {
    noView.style.display = "block";
    topbar.style.display = "none";
    tabsNav.style.display = "none";
    document.querySelectorAll(".tab-panel").forEach((s) => (s.style.display = "none"));
    return;
  }

  noView.style.display = "none";
  topbar.style.display = "flex";
  tabsNav.style.display = "flex";
  setTab(state.activeTab);

  // Topbar & KPI
  document.getElementById("projectTitleInput").value = proj.name || "";
  const rabTotal = (proj.items || []).reduce((acc, i) => acc + Number(i.total_amount || 0), 0);
  const vehCount = (proj.vehicles || []).length;
  const errCount = (proj.validation?.errors || []).length;
  const warnCount = (proj.validation?.warnings || []).length;

  document.getElementById("kpiStrip").innerHTML = `
    <div class="kpi-pill"><span>Total RAB:</span><strong>${fmtRp(rabTotal)}</strong></div>
    <div class="kpi-pill"><span>Unit Plat:</span><strong>${vehCount} Motor</strong></div>
    <div class="kpi-pill"><span>Termin:</span><strong>${proj.termin_count || 0} Termin</strong></div>
    <div class="kpi-pill">
      ${
        errCount === 0
          ? `<span class="badge badge-green">Validasi OK${warnCount ? ` (${warnCount} info)` : ""}</span>`
          : `<span class="badge badge-red">${errCount} Error Validasi</span>`
      }
    </div>
  `;

  const tabBadge = document.getElementById("tabValidationBadge");
  tabBadge.innerHTML =
    errCount > 0
      ? `<span class="badge badge-red">${errCount}</span>`
      : proj.items?.length && proj.vehicles?.length
      ? `<span class="badge badge-green">OK</span>`
      : "";

  renderUploadTab(proj);
  renderMappingTab(proj);
  renderPreviewTab(proj);
  renderExportTab(proj);
}

function getGroupVehicles(group, vehiclesByNorm) {
  const norms =
    group.mapped_vehicle_types && group.mapped_vehicle_types.length
      ? group.mapped_vehicle_types
      : group.mapped_vehicle_type
      ? [group.mapped_vehicle_type]
      : [];
  const out = [];
  norms.forEach((nv) => {
    const info = vehiclesByNorm[nv];
    if (info) {
      const arr = Array.isArray(info) ? info : info.list || [];
      out.push(...arr);
    }
  });
  out.sort((a, b) => (a.sort_order ?? 0) - (b.sort_order ?? 0) || a.id - b.id);
  return out;
}

// --- TAB 1: UPLOAD & SETTINGS ---
function renderUploadTab(proj) {
  const rabBadge = document.getElementById("rabFileBadge");
  if (proj.rab_filename) {
    rabBadge.className = "badge badge-green";
    rabBadge.textContent = `${proj.rab_filename} (${proj.rab_sheet_name})`;
  } else {
    rabBadge.className = "badge badge-gray";
    rabBadge.textContent = "Belum diupload";
  }

  const vehBadge = document.getElementById("vehFileBadge");
  if ((proj.vehicles || []).length > 0) {
    vehBadge.className = "badge badge-green";
    vehBadge.textContent = `${proj.vehicles.length} unit (${proj.vehicle_filename || "Tersimpan"})`;
  } else {
    vehBadge.className = "badge badge-gray";
    vehBadge.textContent = "Belum diupload";
  }

  document.getElementById("cfgInvoiceHeading").value = proj.invoice_heading ?? "INVOICE";
  document.getElementById("cfgPoLabel").value = proj.po_label ?? "No PO";
  document.getElementById("cfgCompanyName").value = proj.company_name ?? "";
  document.getElementById("cfgCompanyAddress").value = proj.company_address ?? "";
  document.getElementById("cfgSignerGreeting").value = proj.signer_greeting ?? "Hormat Kami,";
  document.getElementById("cfgSignerName").value = proj.signer_name ?? "";
  document.getElementById("cfgClientName").value = proj.client_name ?? "";
  document.getElementById("cfgClientAddress").value = proj.client_address ?? "";
  document.getElementById("cfgTaxNote").value = proj.tax_note ?? "* harga sudah termasuk pajak";
  renderDocHeaderLivePreview();
}

function renderDocHeaderLivePreview() {
  const el = document.getElementById("docHeaderLivePreview");
  if (!el) return;
  const heading = document.getElementById("cfgInvoiceHeading")?.value.trim() || "INVOICE";
  const poLabel = document.getElementById("cfgPoLabel")?.value.trim() || "No PO";
  const compName = document.getElementById("cfgCompanyName")?.value.trim() || "";
  const compAddr = document.getElementById("cfgCompanyAddress")?.value.trim() || "";
  const greeting = document.getElementById("cfgSignerGreeting")?.value.trim() || "Hormat Kami,";
  const signer = document.getElementById("cfgSignerName")?.value.trim() || "";
  const clientName = document.getElementById("cfgClientName")?.value.trim() || "";
  const clientAddr = document.getElementById("cfgClientAddress")?.value.trim() || "";
  const taxNote = document.getElementById("cfgTaxNote")?.value ?? "";

  const emptyHint = (txt) => `<span style="color:#94a3b8;font-style:italic;font-weight:400;">(${txt})</span>`;

  el.innerHTML = `
    <div class="invoice-paper invoice-paper-mini">
      <div class="inv-top" style="margin-bottom:12px;">
        <div class="inv-word">${esc(heading)}</div>
        <div class="inv-company-box">
          <div class="inv-company-name">${compName ? esc(compName) : emptyHint("Nama Perusahaan")}</div>
          <div class="inv-company-addr">${compAddr ? esc(compAddr) : emptyHint("Alamat Perusahaan")}</div>
        </div>
      </div>

      <div class="inv-meta-grid">
        <table class="inv-meta-table">
          <tr><td style="width:68px;"><strong>${esc(poLabel)}</strong></td><td class="mono">NMAX-110001-42</td></tr>
          <tr><td><strong>Tanggal</strong></td><td>07-2026</td></tr>
        </table>
        <table class="inv-meta-table">
          <tr><td style="width:92px;"><strong>Kepada Yth</strong></td><td>${clientName ? esc(clientName) : emptyHint("Kosong")}</td></tr>
          <tr><td><strong>Alamat</strong></td><td>${clientAddr ? esc(clientAddr) : emptyHint("Kosong")}</td></tr>
          <tr><td><strong>No Kendaraan</strong></td><td class="mono">110001-42</td></tr>
          <tr><td><strong>Tipe Kendaraan</strong></td><td>Yamaha Nmax</td></tr>
        </table>
      </div>

      <table class="inv-table">
        <thead>
          <tr>
            <th style="width:42px;">Qty</th>
            <th>Nama Barang</th>
            <th style="width:105px;">Harga Satuan</th>
            <th style="width:105px;">Jumlah (Rp.)</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td class="text-right">1</td>
            <td>Service Berkala</td>
            <td class="text-right">150.000</td>
            <td class="text-right">150.000</td>
          </tr>
          <tr>
            <td class="text-right">1</td>
            <td>Oli Mesin</td>
            <td class="text-right">85.000</td>
            <td class="text-right">85.000</td>
          </tr>
        </tbody>
      </table>

      <div class="inv-footer-grid">
        <div style="font-size:11px;color:#334155;padding-top:4px;">${esc(taxNote)}</div>
        <table class="inv-totals-table">
          <tr><td><strong>Sub Total</strong></td><td class="text-right">235.000</td></tr>
          <tr><td><strong>Disc %</strong></td><td class="text-right">-</td></tr>
          <tr style="background:#fdf2f0;"><td><strong>TOTAL</strong></td><td class="text-right"><strong style="color:var(--brand-red);">Rp 235.000</strong></td></tr>
        </table>
      </div>

      <div class="inv-sign-box">
        <div>${esc(greeting)}</div>
        <div class="inv-sign-space"></div>
        <div><strong>${signer ? esc(signer) : emptyHint("Nama Penandatangan")}</strong></div>
      </div>
    </div>
  `;
}

// --- TAB 2: VALIDATION, TERMIN STATUS, MAPPING, VEHICLES & RAB ITEMS ---
function renderValidationHtml(val) {
  if (!val) return "";
  let html = "";
  if (val.errors && val.errors.length > 0) {
    html += `
      <div class="alert alert-error">
        <strong>Ditemukan ${val.errors.length} Ketidaksesuaian Data (Export Diblokir Sementara):</strong>
        <ul>
          ${val.errors.slice(0, 25).map((e) => `<li>${esc(e.message)}</li>`).join("")}
          ${val.errors.length > 25 ? `<li>...dan ${val.errors.length - 25} error lainnya.</li>` : ""}
        </ul>
      </div>
    `;
  } else {
    html += `
      <div class="alert alert-success">
        <strong>Validasi Lolos 100%!</strong> Seluruh pencocokan tipe motor, jumlah unit, perhitungan RAB, dan kuota pembagian termin sudah sesuai dan siap di-export.
      </div>
    `;
  }
  if (val.warnings && val.warnings.length > 0) {
    html += `
      <div class="alert alert-warn">
        <strong>Catatan / Peringatan (${val.warnings.length}):</strong>
        <ul>
          ${val.warnings.slice(0, 15).map((w) => `<li>${esc(w.message)}</li>`).join("")}
        </ul>
      </div>
    `;
  }
  return html;
}

function renderMappingTab(proj) {
  document.getElementById("validationBannerArea").innerHTML = renderValidationHtml(proj.validation);

  // 1. Termin Readiness & Lock Cards
  const tArea = document.getElementById("terminCardsArea");
  const tCount = Number(proj.termin_count || 0);
  if (!tCount) {
    tArea.innerHTML = `<div style="color:var(--text-muted);font-size:13px;">Upload file RAB terlebih dahulu untuk mendeteksi daftar termin.</div>`;
  } else {
    const cards = [];
    for (let t = 1; t <= tCount; t++) {
      const tk = String(t);
      const tm = (proj.termin_meta && proj.termin_meta[tk]) || {};
      const tAmt = (proj.items || []).reduce(
        (s, it) => s + Number(it.termin_qtys?.[tk] || 0) * Number(it.unit_price || 0),
        0
      );
      const tQty = (proj.items || []).reduce((s, it) => s + Number(it.termin_qtys?.[tk] || 0), 0);
      const isReady = Boolean(tm.ready);
      const isLocked = Boolean(tm.locked);

      cards.push(`
        <div class="termin-card ${isLocked ? "locked" : ""} ${!isReady ? "empty" : ""}">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
            <strong style="font-size:14.5px;">${esc(tm.label || `TERMIN ${t}`)}</strong>
            <div style="display:flex;gap:5px;">
              ${
                isLocked
                  ? `<span class="badge badge-blue">Terkunci</span>`
                  : isReady
                  ? `<span class="badge badge-green">Ready</span>`
                  : `<span class="badge badge-amber">Masih Kosong / Tunda</span>`
              }
            </div>
          </div>
          <div style="font-size:12.5px;color:var(--text-muted);margin-bottom:10px;">
            Total Nilai: <strong style="color:var(--text-main);">${fmtRp(tAmt)}</strong> &bull; Total Qty: <strong>${fmtNum(tQty)}</strong><br/>
            Deteksi File Excel: <span>${tm.auto_ready ? "Terisi data" : "Kosong (0)"}</span>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            <button class="btn btn-sm" data-toggle-ready="${t}" data-next-ready="${!isReady}" ${isLocked ? "disabled" : ""}>
              ${isReady ? "Tandai Belum Ready (Tunda)" : "Aktifkan Termin Ini"}
            </button>
            <button class="btn btn-sm ${isLocked ? "" : "btn-primary"}" data-toggle-lock="${t}" data-next-lock="${!isLocked}" ${!isReady && !isLocked ? "disabled" : ""}>
              ${isLocked ? "Buka Kunci" : "Kunci Termin"}
            </button>
          </div>
        </div>
      `);
    }
    tArea.innerHTML = cards.join("");

    tArea.querySelectorAll("[data-toggle-ready]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const t = Number(btn.dataset.toggleReady);
        const nextReady = btn.dataset.nextReady === "true";
        try {
          const updated = await api(`/api/projects/${proj.id}/termins/${t}/status`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ready: nextReady }),
          });
          applyProjectState(updated);
          toast(`Status Termin ${t} diperbarui.`, "success");
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });

    tArea.querySelectorAll("[data-toggle-lock]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const t = Number(btn.dataset.toggleLock);
        const nextLock = btn.dataset.nextLock === "true";
        try {
          const updated = await api(`/api/projects/${proj.id}/termins/${t}/status`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ locked: nextLock }),
          });
          applyProjectState(updated);
          toast(nextLock ? `Termin ${t} berhasil dikunci.` : `Kunci Termin ${t} dibuka.`, "success");
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  }

  // 2. Group Mapping & Prefix Table
  const vehiclesByNorm = {};
  (proj.vehicles || []).forEach((v) => {
    if (!vehiclesByNorm[v.norm_type]) {
      vehiclesByNorm[v.norm_type] = { raw_type: v.raw_type, list: [] };
    }
    vehiclesByNorm[v.norm_type].list.push(v);
  });
  const normOptions = Object.entries(vehiclesByNorm);

  const mapBody = document.getElementById("mappingTableBody");
  if (!(proj.groups || []).length) {
    mapBody.innerHTML = `<tr><td colspan="8" class="text-center" style="padding:20px;color:var(--text-muted);">Belum ada grup RAB.</td></tr>`;
  } else {
    mapBody.innerHTML = proj.groups
      .map((g) => {
        const selectedNorms =
          g.mapped_vehicle_types && g.mapped_vehicle_types.length
            ? g.mapped_vehicle_types
            : g.mapped_vehicle_type
            ? [g.mapped_vehicle_type]
            : [];
        const matchedVehicles = getGroupVehicles(g, vehiclesByNorm);
        const actualCount = matchedVehicles.length;
        const samplePlate = matchedVehicles[0] ? matchedVehicles[0].plate_number : "11011-42";
        const expUnits = g.expected_units;
        const isMixed = selectedNorms.length > 1;
        const isCountMismatch = expUnits != null && actualCount !== expUnits;
        const needsUserConfirm = isMixed || isCountMismatch;
        const isApproved = Boolean(g.user_approved);

        let unitBadge = `<span class="badge badge-red">0 plat</span>`;
        if (actualCount > 0) {
          if (isCountMismatch) {
            unitBadge = isApproved
              ? `<span class="badge badge-amber">${actualCount} / ${expUnits} unit (Disetujui)</span>`
              : `<span class="badge badge-red">${actualCount} / ${expUnits} unit</span>`;
          } else if (isMixed) {
            unitBadge = isApproved
              ? `<span class="badge badge-green">${actualCount} unit (${selectedNorms.length} tipe • OK)</span>`
              : `<span class="badge badge-amber">${actualCount} unit (${selectedNorms.length} tipe • Perlu Setuju)</span>`;
          } else {
            unitBadge = `<span class="badge badge-green">${actualCount} unit cocok</span>`;
          }
        }

        const checkboxOpts = normOptions.length
          ? normOptions
              .map(([nv, info]) => {
                const checked = selectedNorms.includes(nv) ? "checked" : "";
                return `
                  <label class="multi-vtype-opt">
                    <input type="checkbox" class="map-vtype-cb" value="${esc(nv)}" ${checked} />
                    <span>${esc(info.raw_type)} <strong style="color:var(--text-muted);">(${info.list.length})</strong></span>
                  </label>
                `;
              })
              .join("")
          : `<div style="font-size:11.5px;color:var(--text-muted);">Upload daftar kendaraan dulu</div>`;

        return `
          <tr data-map-gid="${g.id}" data-sample-plate="${esc(samplePlate)}" data-exp-units="${expUnits ?? ""}">
            <td class="text-center"><strong>${esc(g.group_code)}</strong></td>
            <td><strong>${esc(g.raw_title)}</strong></td>
            <td class="text-center">${expUnits != null ? `${expUnits} Unit` : "-"}</td>
            <td><div class="multi-vtype-box">${checkboxOpts}</div></td>
            <td>
              <input class="input input-sm map-disp-input" type="text" value="${esc(g.display_vehicle_type || "")}" placeholder="Nama tipe di invoice..." ${g.use_raw_vehicle_type ? "disabled" : ""} />
              <label style="display:flex;align-items:center;gap:5px;font-size:11.5px;color:var(--text-muted);margin-top:4px;cursor:pointer;">
                <input type="checkbox" class="map-use-raw-cb" ${g.use_raw_vehicle_type ? "checked" : ""} />
                <span>Pakai tipe asli tiap motor</span>
              </label>
            </td>
            <td style="width:120px;"><input class="input input-sm mono map-prefix-input" type="text" value="${esc(g.prefix || "")}" placeholder="NMAX" style="text-transform:uppercase;font-weight:700;" /></td>
            <td class="mono map-preview-cell" style="font-size:12px;color:#334155;">${esc((g.prefix || "PREF") + "-" + samplePlate)}</td>
            <td class="map-status-cell">
              <div class="map-unit-badge-wrap">${unitBadge}</div>
              <label class="approve-box ${isApproved ? "approved" : ""}" style="${needsUserConfirm ? "" : "display:none;"}">
                <input type="checkbox" class="map-approve-cb" ${isApproved ? "checked" : ""} />
                <span>${isApproved ? "Disetujui User" : "Setujui / Validasi User"}</span>
              </label>
            </td>
          </tr>
        `;
      })
      .join("");

    mapBody.querySelectorAll("tr[data-map-gid]").forEach((row) => {
      const prefInput = row.querySelector(".map-prefix-input");
      const previewCell = row.querySelector(".map-preview-cell");
      const dispInput = row.querySelector(".map-disp-input");
      const useRawCb = row.querySelector(".map-use-raw-cb");
      const approveCb = row.querySelector(".map-approve-cb");
      const approveLbl = row.querySelector(".approve-box");
      const badgeWrap = row.querySelector(".map-unit-badge-wrap");
      const expUnits = row.dataset.expUnits !== "" ? Number(row.dataset.expUnits) : null;

      const refreshRowStatus = () => {
        const checkedVals = [...row.querySelectorAll(".map-vtype-cb:checked")].map((c) => c.value);
        let cnt = 0;
        let firstPlate = "11011-42";
        checkedVals.forEach((nv) => {
          if (vehiclesByNorm[nv]) {
            cnt += vehiclesByNorm[nv].list.length;
            if (firstPlate === "11011-42" && vehiclesByNorm[nv].list[0]) {
              firstPlate = vehiclesByNorm[nv].list[0].plate_number;
            }
          }
        });
        row.dataset.samplePlate = firstPlate;
        previewCell.textContent = `${prefInput.value.trim().toUpperCase() || "PREF"}-${firstPlate}`;

        const mixed = checkedVals.length > 1;
        const mismatch = expUnits !== null && cnt !== expUnits;
        const needsConfirm = cnt > 0 && (mixed || mismatch);
        approveLbl.style.display = needsConfirm ? "inline-flex" : "none";
        approveLbl.classList.toggle("approved", approveCb.checked);
        approveLbl.querySelector("span").textContent = approveCb.checked
          ? "Disetujui User"
          : "Setujui / Validasi User";

        if (cnt === 0) {
          badgeWrap.innerHTML = `<span class="badge badge-red">0 plat</span>`;
        } else if (mismatch) {
          badgeWrap.innerHTML = approveCb.checked
            ? `<span class="badge badge-amber">${cnt} / ${expUnits} unit (Disetujui)</span>`
            : `<span class="badge badge-red">${cnt} / ${expUnits} unit</span>`;
        } else if (mixed) {
          badgeWrap.innerHTML = approveCb.checked
            ? `<span class="badge badge-green">${cnt} unit (${checkedVals.length} tipe • OK)</span>`
            : `<span class="badge badge-amber">${cnt} unit (${checkedVals.length} tipe • Perlu Setuju)</span>`;
        } else {
          badgeWrap.innerHTML = `<span class="badge badge-green">${cnt} unit cocok</span>`;
        }
      };

      prefInput.addEventListener("input", refreshRowStatus);
      useRawCb.addEventListener("change", () => {
        dispInput.disabled = useRawCb.checked;
      });
      approveCb.addEventListener("change", refreshRowStatus);

      row.querySelectorAll(".map-vtype-cb").forEach((cb) => {
        cb.addEventListener("change", () => {
          const checkedVals = [...row.querySelectorAll(".map-vtype-cb:checked")].map((c) => c.value);
          if (checkedVals.length > 1) {
            useRawCb.checked = true;
            dispInput.disabled = true;
          } else if (checkedVals.length === 1 && vehiclesByNorm[checkedVals[0]]) {
            dispInput.value = vehiclesByNorm[checkedVals[0]].raw_type;
            useRawCb.checked = false;
            dispInput.disabled = false;
          }
          refreshRowStatus();
        });
      });
    });
  }

  // 3. Vehicle Plate Typo Editor Table
  const filterSelect = document.getElementById("vehFilterType");
  const prevVehFilter = filterSelect.value;
  filterSelect.innerHTML =
    `<option value="">Semua Tipe (${(proj.vehicles || []).length})</option>` +
    normOptions
      .map(([nv, info]) => `<option value="${esc(nv)}">${esc(info.raw_type)} (${info.list.length})</option>`)
      .join("");
  if ([...filterSelect.options].some((o) => o.value === prevVehFilter)) {
    filterSelect.value = prevVehFilter;
  }
  renderVehicleTableRows(proj);

  // 4. RAB Items Breakdown & Quick Fix Table
  const rabGroupFilter = document.getElementById("rabFilterGroup");
  const prevRabFilter = rabGroupFilter.value;
  rabGroupFilter.innerHTML =
    `<option value="">Semua Grup Motor (${(proj.items || []).length} item)</option>` +
    (proj.groups || [])
      .map((g) => `<option value="${g.id}">${esc(g.group_code)} - ${esc(g.raw_title)}</option>`)
      .join("");
  if ([...rabGroupFilter.options].some((o) => o.value === prevRabFilter)) {
    rabGroupFilter.value = prevRabFilter;
  }
  renderRabItemsTable(proj);
}

function renderVehicleTableRows(proj) {
  const filterNorm = document.getElementById("vehFilterType").value;
  const q = document.getElementById("vehSearchInput").value.trim().toLowerCase();
  const onlyWarnCb = document.getElementById("vehOnlyWarnCb");
  const onlyWarn = Boolean(onlyWarnCb && onlyWarnCb.checked);
  const tbody = document.getElementById("vehicleTableBody");

  // Detect duplicate plates & vehicle-level warnings
  const plateCounts = {};
  (proj.vehicles || []).forEach((v) => {
    const pk = (v.plate_number || "").trim().toUpperCase();
    plateCounts[pk] = (plateCounts[pk] || 0) + 1;
  });

  const dupPlates = new Set(
    Object.entries(plateCounts)
      .filter(([, cnt]) => cnt > 1)
      .map(([pk]) => pk)
  );
  (proj.validation?.errors || []).forEach((e) => {
    if (e.code === "DUPLICATE_PLATE" && e.plate) {
      dupPlates.add(String(e.plate).trim().toUpperCase());
    }
  });

  const zeroWarnVehIds = new Set(
    (proj.validation?.warnings || [])
      .filter((w) => w.code === "ZERO_AMOUNT_VEHICLE" && w.vehicle_id)
      .map((w) => Number(w.vehicle_id))
  );

  const getVehIssue = (v) => {
    const pk = (v.plate_number || "").trim().toUpperCase();
    if (dupPlates.has(pk)) return { isWarn: true, label: "Plat Ganda", detail: `Tercatat ${plateCounts[pk]}x` };
    if (zeroWarnVehIds.has(v.id)) return { isWarn: true, label: "Tagihan Rp 0", detail: "Cek termin aktif" };
    return { isWarn: false, label: "Normal", detail: "" };
  };

  const totalWarnRows = (proj.vehicles || []).filter((v) => getVehIssue(v).isWarn).length;
  const warnBadge = document.getElementById("vehWarnCountBadge");
  const onlyWarnWrap = document.getElementById("vehOnlyWarnWrap");
  if (warnBadge) {
    warnBadge.innerHTML =
      totalWarnRows > 0
        ? `<span class="badge badge-orange" style="margin-left:6px;">${totalWarnRows} plat perlu dicek</span>`
        : "";
  }
  if (onlyWarnWrap) {
    onlyWarnWrap.style.display = totalWarnRows > 0 ? "inline-flex" : "none";
    if (totalWarnRows === 0 && onlyWarnCb) onlyWarnCb.checked = false;
  }

  const filtered = (proj.vehicles || []).filter((v) => {
    if (filterNorm && v.norm_type !== filterNorm) return false;
    if (onlyWarn && !getVehIssue(v).isWarn) return false;
    if (q && !v.plate_number.toLowerCase().includes(q) && !v.raw_type.toLowerCase().includes(q)) return false;
    return true;
  });

  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="text-center" style="padding:16px;color:var(--text-muted);">Tidak ada data kendaraan.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((v, idx) => {
      const issue = getVehIssue(v);
      return `
      <tr data-vid="${v.id}" class="${issue.isWarn ? "row-warn-orange" : ""}">
        <td>${idx + 1}</td>
        <td><input class="input input-sm veh-type-edit" type="text" value="${esc(v.raw_type)}" /></td>
        <td><input class="input input-sm mono veh-plate-edit" type="text" value="${esc(v.plate_number)}" /></td>
        <td>
          ${
            issue.isWarn
              ? `<span class="badge badge-orange">${esc(issue.label)} (${esc(issue.detail)})</span>`
              : `<span class="badge badge-green">Normal</span>`
          }
        </td>
        <td><button class="btn btn-sm ${issue.isWarn ? "btn-primary" : ""} btn-save-veh">Simpan</button></td>
      </tr>
    `;
    })
    .join("");

  tbody.querySelectorAll(".btn-save-veh").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const tr = btn.closest("tr");
      const vid = Number(tr.dataset.vid);
      const plate = tr.querySelector(".veh-plate-edit").value.trim();
      const rawType = tr.querySelector(".veh-type-edit").value.trim();
      try {
        const updated = await api(`/api/projects/${proj.id}/vehicles/${vid}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ plate_number: plate, raw_type: rawType }),
        });
        applyProjectState(updated);
        toast(`Plat ${plate} berhasil disimpan.`, "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });
  });
}

function renderRabItemsTable(proj) {
  const gidFilter = Number(document.getElementById("rabFilterGroup").value || 0);
  const searchQ = (document.getElementById("rabSearchInput")?.value || "").trim().toLowerCase();
  const thead = document.getElementById("rabItemsThead");
  const tbody = document.getElementById("rabItemsTbody");
  const tCount = Number(proj.termin_count || 0);

  let tColsHtml = "";
  for (let t = 1; t <= tCount; t++) {
    tColsHtml += `<th class="text-center">Qty T${t}</th>`;
  }
  thead.innerHTML = `
    <tr>
      <th>Baris</th>
      <th>Grup Motor</th>
      <th>Uraian Pekerjaan</th>
      <th>Sat</th>
      <th class="text-center">Vol RAB</th>
      <th class="text-right">Harga Satuan</th>
      <th class="text-right">Jumlah RAB</th>
      ${tColsHtml}
      <th style="width:175px;">Aksi</th>
    </tr>
  `;

  const groupMap = {};
  (proj.groups || []).forEach((g) => (groupMap[g.id] = g));

  const errItemIds = new Set(
    (proj.validation?.errors || []).filter((e) => e.item_id).map((e) => Number(e.item_id))
  );

  const rows = (proj.items || []).filter((it) => {
    if (gidFilter && it.group_id !== gidFilter) return false;
    if (searchQ) {
      const g = groupMap[it.group_id] || {};
      const haystack = [
        it.name,
        it.unit,
        g.raw_title,
        g.clean_name,
        g.display_vehicle_type,
        g.prefix,
        ...(g.mapped_vehicle_types || []),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      if (!haystack.includes(searchQ)) return false;
    }
    return true;
  });

  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="${8 + tCount}" class="text-center" style="padding:18px;color:var(--text-muted);">Tidak ada item RAB yang cocok dengan pencarian/filter.</td></tr>`;
    return;
  }

  tbody.innerHTML = rows
    .map((it) => {
      const g = groupMap[it.group_id] || {};
      const hasErr = errItemIds.has(it.id);
      let tCells = "";
      for (let t = 1; t <= tCount; t++) {
        const q = Number(it.termin_qtys?.[String(t)] || 0);
        tCells += `<td class="text-center"><strong>${fmtNum(q)}</strong></td>`;
      }
      return `
        <tr style="${hasErr ? "background:#fef2f2;" : ""}">
          <td class="mono" style="font-size:12px;color:var(--text-muted);">#${it.excel_row}</td>
          <td><span class="badge badge-gray">${esc(g.clean_name || "")}</span></td>
          <td><strong>${esc(it.name)}</strong></td>
          <td>${esc(it.unit)}</td>
          <td class="text-center"><strong>${fmtNum(it.total_qty)}</strong></td>
          <td class="text-right">${fmtRp(it.unit_price)}</td>
          <td class="text-right">${fmtRp(it.total_amount)}</td>
          ${tCells}
          <td>
            <div style="display:flex;gap:5px;flex-wrap:nowrap;">
              <button class="btn btn-sm btn-primary" data-dist-rab="${it.id}" title="Lihat & pindah plat untuk item ini">Pindah Plat</button>
              <button class="btn btn-sm" data-edit-rab="${it.id}">Koreksi</button>
            </div>
          </td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("[data-edit-rab]").forEach((btn) => {
    btn.addEventListener("click", () => openEditRabModal(Number(btn.dataset.editRab)));
  });

  tbody.querySelectorAll("[data-dist-rab]").forEach((btn) => {
    btn.addEventListener("click", () => openItemDistModal(Number(btn.dataset.distRab)));
  });
}

// --- TAB 3: DISTRIBUSI & PREVIEW INVOICE PER PLAT ---
function renderPreviewTab(proj) {
  const tCount = Number(proj.termin_count || 0);
  const tSelect = document.getElementById("previewTerminSelect");
  if (!tCount) {
    tSelect.innerHTML = `<option value="1">Belum ada Termin</option>`;
    document.getElementById("previewRekapBody").innerHTML = "";
    document.getElementById("balanceStatsBody").innerHTML = "";
    document.getElementById("invoicePaperContainer").innerHTML = `<div class="card empty-state">Upload file RAB dan Daftar Kendaraan terlebih dahulu.</div>`;
    return;
  }

  let opts = "";
  for (let t = 1; t <= tCount; t++) {
    const tm = proj.termin_meta?.[String(t)] || {};
    const statusTxt = tm.locked ? " (Terkunci)" : tm.ready ? " (Ready)" : " (Kosong)";
    opts += `<option value="${t}" ${state.selectedTermin === t ? "selected" : ""}>${esc(tm.label || `TERMIN ${t}`)}${statusTxt}</option>`;
  }
  tSelect.innerHTML = opts;

  const tk = String(state.selectedTermin);
  const tm = proj.termin_meta?.[tk] || {};
  const isLocked = Boolean(tm.locked);
  const isReady = Boolean(tm.ready);

  document.getElementById("previewTerminBadge").innerHTML = isLocked
    ? `<span class="badge badge-blue">Termin Terkunci</span>`
    : isReady
    ? `<span class="badge badge-green">Ready</span>`
    : `<span class="badge badge-amber">Belum Ready (Kosong)</span>`;

  const btnLock = document.getElementById("btnToggleLockPreview");
  btnLock.textContent = isLocked ? "Buka Kunci Termin" : "Kunci Termin Ini";
  btnLock.className = `btn btn-sm ${isLocked ? "" : "btn-primary"}`;
  btnLock.disabled = !isReady && !isLocked;

  document.getElementById("btnRedistributeStd").disabled = isLocked || !isReady;
  document.getElementById("btnRedistributeShuffle").disabled = isLocked || !isReady;

  document.getElementById("termRekapTitle").value = tm.rekap_title || `Rekap (Termin ${state.selectedTermin})`;
  document.getElementById("termDateFormat").value = tm.date_format || "mm-yyyy";
  document.getElementById("termInvoiceDate").value = tm.invoice_date || "";
  document.getElementById("termInvoiceDate").placeholder =
    (tm.date_format || "mm-yyyy") === "dd-mm-yyyy" ? "11-12-2026" : "07-2026";
  document.getElementById("termDiscount").value = Number(tm.discount_percent || 0);

  // Build allocation map for selectedTermin
  const itemById = {};
  (proj.items || []).forEach((it) => (itemById[it.id] = it));

  const vehAllocs = {}; // vid -> [{item, qty}]
  (proj.allocations || []).forEach((al) => {
    if (Number(al.termin_no) !== Number(state.selectedTermin) || Number(al.qty) <= 0) return;
    const it = itemById[al.rab_item_id];
    if (!it) return;
    if (!vehAllocs[al.vehicle_id]) vehAllocs[al.vehicle_id] = [];
    vehAllocs[al.vehicle_id].push({ item: it, qty: Number(al.qty), is_manual: Boolean(al.is_manual) });
  });
  Object.values(vehAllocs).forEach((arr) => arr.sort((a, b) => a.item.sort_order - b.item.sort_order));

  // Build ordered vehicle rows according to RAB groups
  const vehiclesByNorm = {};
  (proj.vehicles || []).forEach((v) => {
    if (!vehiclesByNorm[v.norm_type]) vehiclesByNorm[v.norm_type] = [];
    vehiclesByNorm[v.norm_type].push(v);
  });

  const vehicleRows = [];
  const statsRows = [];
  const discPct = Number(tm.discount_percent || 0);

  (proj.groups || []).forEach((g) => {
    const vList = getGroupVehicles(g, vehiclesByNorm);
    if (!vList.length) return;
    const totals = [];
    const groupDispType = g.display_vehicle_type || g.clean_name;
    const useRaw = Boolean(g.use_raw_vehicle_type);
    const pref = g.prefix || "INV";

    vList.forEach((v) => {
      const lines = vehAllocs[v.id] || [];
      const subTotal = lines.reduce((s, l) => s + l.qty * Number(l.item.unit_price), 0);
      const discVal = discPct > 0 ? Math.round((subTotal * discPct) / 100) : 0;
      const finalTotal = subTotal - discVal;
      totals.push(finalTotal);
      vehicleRows.push({
        group: g,
        vehicle: v,
        no_po: `${pref}-${v.plate_number}`,
        display_type: useRaw ? v.raw_type : groupDispType,
        lines,
        sub_total: subTotal,
        disc_val: discVal,
        total: finalTotal,
      });
    });

    const sumT = totals.reduce((a, b) => a + b, 0);
    const minT = Math.min(...totals);
    const maxT = Math.max(...totals);
    const avgT = sumT / totals.length;
    statsRows.push({
      display_type: useRaw ? `${g.clean_name} (Gabungan)` : groupDispType,
      units: totals.length,
      minT,
      avgT,
      maxT,
      sumT,
    });
  });

  // Render Balance Stats Table
  const grandAll = statsRows.reduce((s, r) => s + r.sumT, 0);
  const totalUnitsAll = statsRows.reduce((s, r) => s + r.units, 0);
  document.getElementById("balanceStatsBody").innerHTML = statsRows.length
    ? statsRows
        .map(
          (sr) => `
        <tr>
          <td><strong>${esc(sr.display_type)}</strong></td>
          <td class="text-center">${sr.units}</td>
          <td class="text-right">${fmtRp(sr.minT)}</td>
          <td class="text-right">${fmtRp(sr.avgT)}</td>
          <td class="text-right">${fmtRp(sr.maxT)}</td>
          <td class="text-right"><strong>${fmtRp(sr.sumT)}</strong></td>
        </tr>
      `
        )
        .join("") +
      `
        <tr style="background:#f8fafc;font-weight:700;">
          <td>GRAND TOTAL TERMIN ${state.selectedTermin}</td>
          <td class="text-center">${totalUnitsAll}</td>
          <td colspan="3"></td>
          <td class="text-right" style="color:var(--brand-red);font-size:14px;">${fmtRp(grandAll)}</td>
        </tr>
      `
    : `<tr><td colspan="6" class="text-center" style="color:var(--text-muted);padding:14px;">Belum ada alokasi kendaraan.</td></tr>`;

  // Group Filter dropdown in Preview
  const gFilterEl = document.getElementById("previewGroupFilter");
  const prevGFilter = gFilterEl.value;
  gFilterEl.innerHTML =
    `<option value="">Semua Tipe (${vehicleRows.length} plat)</option>` +
    (proj.groups || [])
      .map((g) => `<option value="${g.id}">${esc(g.display_vehicle_type || g.clean_name)}</option>`)
      .join("");
  if ([...gFilterEl.options].some((o) => o.value === prevGFilter)) {
    gFilterEl.value = prevGFilter;
  }

  const activeGid = Number(gFilterEl.value || 0);
  const searchQ = document.getElementById("previewPlateSearch").value.trim().toLowerCase();
  const filteredRows = vehicleRows.filter((vr) => {
    if (activeGid && vr.group.id !== activeGid) return false;
    if (
      searchQ &&
      !vr.no_po.toLowerCase().includes(searchQ) &&
      !vr.vehicle.plate_number.toLowerCase().includes(searchQ)
    )
      return false;
    return true;
  });

  if (
    !state.selectedVehicleId ||
    !vehicleRows.some((vr) => vr.vehicle.id === state.selectedVehicleId)
  ) {
    state.selectedVehicleId = (filteredRows[0] || vehicleRows[0])?.vehicle.id || null;
  }

  const rekapBody = document.getElementById("previewRekapBody");
  rekapBody.innerHTML = filteredRows.length
    ? filteredRows
        .map(
          (vr, idx) => `
        <tr class="clickable-row ${vr.vehicle.id === state.selectedVehicleId ? "selected-row" : ""}" data-pick-vid="${vr.vehicle.id}">
          <td>${idx + 1}</td>
          <td class="mono" style="font-size:12px;font-weight:700;">${esc(vr.no_po)}</td>
          <td style="font-size:12px;">${esc(vr.display_type)}</td>
          <td class="text-center">${vr.lines.length}</td>
          <td class="text-right"><strong>${fmtRp(vr.total)}</strong></td>
        </tr>
      `
        )
        .join("")
    : `<tr><td colspan="5" class="text-center" style="padding:18px;color:var(--text-muted);">Tidak ada kendaraan yang cocok.</td></tr>`;

  rekapBody.querySelectorAll("[data-pick-vid]").forEach((tr) => {
    tr.addEventListener("click", () => {
      state.selectedVehicleId = Number(tr.dataset.pickVid);
      renderPreviewTab(proj);
    });
  });

  // Render Realistic Invoice Paper for selected vehicle
  const activeVR = vehicleRows.find((vr) => vr.vehicle.id === state.selectedVehicleId);
  const paperEl = document.getElementById("invoicePaperContainer");
  if (!activeVR) {
    paperEl.innerHTML = `<div class="card empty-state">Pilih kendaraan di tabel sebelah kiri untuk melihat lembar invoice.</div>`;
    return;
  }

  const sameGroupVehicles = vehicleRows.filter(
    (vr) => vr.group.id === activeVR.group.id && vr.vehicle.id !== activeVR.vehicle.id
  );

  paperEl.innerHTML = `
    <div class="invoice-paper">
      <div class="inv-top">
        <div class="inv-word">${esc(proj.invoice_heading || "INVOICE")}</div>
        <div class="inv-company-box">
          <div class="inv-company-name">${proj.company_name ? esc(proj.company_name) : `<span style="color:#94a3b8;font-style:italic;font-weight:400;font-size:14px;">(Nama Perusahaan Kosong)</span>`}</div>
          <div class="inv-company-addr">${proj.company_address ? esc(proj.company_address) : `<span style="color:#94a3b8;font-style:italic;">(Alamat Perusahaan Kosong)</span>`}</div>
        </div>
      </div>

      <div class="inv-meta-grid">
        <table class="inv-meta-table">
          <tr><td style="width:85px;"><strong>${esc(proj.po_label || "No PO")}</strong></td><td class="mono">${esc(activeVR.no_po)}</td></tr>
          <tr><td><strong>Tanggal</strong></td><td>${esc(tm.invoice_date || "-")} <span style="font-size:11px;color:var(--text-muted);">(${esc(tm.date_format || "mm-yyyy")})</span></td></tr>
        </table>
        <table class="inv-meta-table">
          <tr><td style="width:120px;"><strong>Kepada Yth</strong></td><td>${proj.client_name ? esc(proj.client_name) : `<span style="color:#94a3b8;font-style:italic;">(Kosong)</span>`}</td></tr>
          <tr><td><strong>Alamat</strong></td><td>${proj.client_address ? esc(proj.client_address) : `<span style="color:#94a3b8;font-style:italic;">(Kosong)</span>`}</td></tr>
          <tr><td><strong>No Kendaraan</strong></td><td class="mono"><strong>${esc(activeVR.vehicle.plate_number)}</strong></td></tr>
          <tr><td><strong>Tipe Kendaraan</strong></td><td>${esc(activeVR.display_type)}</td></tr>
        </table>
      </div>

      <table class="inv-table">
        <thead>
          <tr>
            <th style="width:65px;">Qty</th>
            <th>Nama Barang</th>
            <th style="width:155px;">Harga Satuan (Rp.)</th>
            <th style="width:155px;">Jumlah (Rp.)</th>
            ${!isLocked && sameGroupVehicles.length > 0 ? `<th style="width:120px;">Atur Alokasi</th>` : ""}
          </tr>
        </thead>
        <tbody>
          ${
            activeVR.lines.length
              ? activeVR.lines
                  .map(
                    (ln) => `
                  <tr>
                    <td class="text-right">${ln.qty}</td>
                    <td>
                      ${esc(ln.item.name)}
                      ${ln.is_manual ? `<span class="badge badge-blue" style="margin-left:6px;font-size:10px;">Manual</span>` : ""}
                    </td>
                    <td class="text-right">${fmtNum(ln.item.unit_price)}</td>
                    <td class="text-right"><strong>${fmtNum(ln.qty * ln.item.unit_price)}</strong></td>
                    ${
                      !isLocked && sameGroupVehicles.length > 0
                        ? `<td class="text-center">
                            <button class="btn btn-sm" data-transfer-item="${ln.item.id}" data-max-qty="${ln.qty}">Pindah / Tukar</button>
                          </td>`
                        : ""
                    }
                  </tr>
                `
                  )
                  .join("")
              : `<tr><td colspan="5" class="text-center" style="padding:18px;color:var(--text-muted);">Tidak ada item pekerjaan untuk plat ini di Termin ${state.selectedTermin}.</td></tr>`
          }
        </tbody>
      </table>

      <div class="inv-footer-grid">
        <div style="font-size:12.5px;color:#334155;padding-top:6px;">${esc(proj.tax_note ?? "* harga sudah termasuk pajak")}</div>
        <table class="inv-totals-table">
          <tr>
            <td><strong>Sub Total</strong></td>
            <td class="text-right">${fmtNum(activeVR.sub_total)}</td>
          </tr>
          <tr>
            <td><strong>${discPct > 0 ? `Disc ${discPct}%` : "Disc %"}</strong></td>
            <td class="text-right">${discPct > 0 ? fmtNum(activeVR.disc_val) : "-"}</td>
          </tr>
          <tr style="background:#fdf2f0;">
            <td><strong style="font-size:14px;">TOTAL</strong></td>
            <td class="text-right"><strong style="font-size:14px;color:var(--brand-red);">${fmtRp(activeVR.total)}</strong></td>
          </tr>
        </table>
      </div>

      <div class="inv-sign-box">
        <div>${esc(proj.signer_greeting || "Hormat Kami,")}</div>
        <div class="inv-sign-space"></div>
        <div><strong>${proj.signer_name ? esc(proj.signer_name) : `<span style="color:#94a3b8;font-style:italic;font-weight:400;">(Kosong)</span>`}</strong></div>
      </div>
    </div>
  `;

  paperEl.querySelectorAll("[data-transfer-item]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const iid = Number(btn.dataset.transferItem);
      const maxQty = Number(btn.dataset.maxQty);
      openTransferModal(proj, activeVR, sameGroupVehicles, iid, maxQty);
    });
  });
}

// --- TAB 4: EXPORT EXCEL ---
function renderExportTab(proj) {
  document.getElementById("exportValidationArea").innerHTML = renderValidationHtml(proj.validation);

  const tSelect = document.getElementById("exportTerminSelect");
  const tCount = Number(proj.termin_count || 0);
  if (!tCount) {
    tSelect.innerHTML = `<option value="1">Belum ada Termin</option>`;
    document.getElementById("exportGroupCheckboxes").innerHTML = "-";
    document.getElementById("exportSummaryBox").innerHTML = "Belum ada data project.";
    document.getElementById("btnDownloadExcel").disabled = true;
    return;
  }

  let opts = "";
  for (let t = 1; t <= tCount; t++) {
    const tm = proj.termin_meta?.[String(t)] || {};
    const tag = tm.locked ? " (Terkunci)" : tm.ready ? " (Ready)" : " (Belum Ready / Kosong)";
    opts += `<option value="${t}" ${state.exportTermin === t ? "selected" : ""}>${esc(tm.label || `TERMIN ${t}`)}${tag}</option>`;
  }
  tSelect.innerHTML = opts;

  const cbWrap = document.getElementById("exportGroupCheckboxes");
  cbWrap.innerHTML = (proj.groups || [])
    .map(
      (g) => `
      <label style="display:flex;align-items:center;gap:8px;padding:4px 0;cursor:pointer;">
        <input type="checkbox" class="export-group-cb" value="${g.id}" checked />
        <span><strong>${esc(g.display_vehicle_type || g.clean_name)}</strong> <span style="color:var(--text-muted);font-size:12px;">(Prefix: ${esc(g.prefix)})</span></span>
      </label>
    `
    )
    .join("");

  cbWrap.querySelectorAll(".export-group-cb").forEach((cb) => {
    cb.addEventListener("change", () => updateExportSummary(proj));
  });

  updateExportSummary(proj);
}

function updateExportSummary(proj) {
  const tNo = Number(document.getElementById("exportTerminSelect").value || 1);
  state.exportTermin = tNo;
  const tk = String(tNo);
  const tm = proj.termin_meta?.[tk] || {};
  const checkedGids = [...document.querySelectorAll(".export-group-cb:checked")].map((c) =>
    Number(c.value)
  );

  const vehiclesByNorm = {};
  (proj.vehicles || []).forEach((v) => {
    if (!vehiclesByNorm[v.norm_type]) vehiclesByNorm[v.norm_type] = [];
    vehiclesByNorm[v.norm_type].push(v);
  });

  let sheetCount = 0;
  (proj.groups || []).forEach((g) => {
    if (checkedGids.includes(g.id)) {
      sheetCount += getGroupVehicles(g, vehiclesByNorm).length;
    }
  });

  const itemById = {};
  (proj.items || []).forEach((it) => (itemById[it.id] = it));
  let totalExportRp = 0;
  (proj.allocations || []).forEach((al) => {
    if (Number(al.termin_no) !== tNo) return;
    const it = itemById[al.rab_item_id];
    if (it && checkedGids.includes(it.group_id)) {
      totalExportRp += Number(al.qty) * Number(it.unit_price);
    }
  });
  const discPct = Number(tm.discount_percent || 0);
  if (discPct > 0) {
    totalExportRp = Math.round(totalExportRp * (1 - discPct / 100));
  }

  const canExport = Boolean(proj.validation?.can_export_termin?.[tk]) && checkedGids.length > 0 && sheetCount > 0;

  document.getElementById("exportSummaryBox").innerHTML = `
    <div>&bull; Termin: <strong>${esc(tm.label || `TERMIN ${tNo}`)}</strong></div>
    <div>&bull; Judul Rekap: <strong>${esc(tm.rekap_title || "-")}</strong></div>
    <div>&bull; Tanggal Invoice: <strong>${esc(tm.invoice_date || "-")}</strong> (${esc(tm.date_format || "mm-yyyy")})</div>
    <div>&bull; Kepada Yth: <strong>${proj.client_name ? esc(proj.client_name) : "(Kosong)"}</strong></div>
    <div>&bull; Jumlah Sheet: <strong>1 Sheet Rekap + ${sheetCount} Sheet Kendaraan</strong></div>
    <div>&bull; Grand Total Export: <strong style="color:var(--brand-red);">${fmtRp(totalExportRp)}</strong></div>
  `;

  document.getElementById("btnDownloadExcel").disabled = !canExport;
}

// --- MODALS ---
function openTransferModal(proj, activeVR, sameGroupVRs, itemId, maxQty) {
  const ln = activeVR.lines.find((l) => l.item.id === itemId);
  if (!ln) return;

  state.transferCtx = {
    terminNo: state.selectedTermin,
    rabItemId: itemId,
    fromVehicleId: activeVR.vehicle.id,
    sameGroupVRs,
  };

  document.getElementById("trItemLabel").value = `${ln.item.name} (${fmtRp(ln.item.unit_price)})`;
  document.getElementById("trFromPlate").value = `${activeVR.no_po} (Total: ${fmtRp(activeVR.total)})`;
  const qtyInput = document.getElementById("trQty");
  qtyInput.max = String(maxQty);
  qtyInput.value = "1";

  const toSel = document.getElementById("trToVehicleSelect");
  toSel.innerHTML = sameGroupVRs
    .map(
      (vr) =>
        `<option value="${vr.vehicle.id}">${esc(vr.no_po)} — Tagihan saat ini: ${fmtRp(vr.total)}</option>`
    )
    .join("");

  const populateSwapOptions = () => {
    const targetVid = Number(toSel.value);
    const targetVR = sameGroupVRs.find((vr) => vr.vehicle.id === targetVid);
    const swapSel = document.getElementById("trSwapItemSelect");
    const swapItems = (targetVR ? targetVR.lines : []).filter((l) => l.item.id !== itemId);
    swapSel.innerHTML =
      `<option value="">-- Tanpa tukar silang (pindah searah saja) --</option>` +
      swapItems
        .map(
          (l) =>
            `<option value="${l.item.id}">Tukar dengan: ${esc(l.item.name)} (${fmtRp(l.item.unit_price)})</option>`
        )
        .join("");
  };

  toSel.onchange = populateSwapOptions;
  populateSwapOptions();

  document.getElementById("transferModal").classList.add("open");
}

function openItemDistModal(itemId, preferredTermin = null) {
  const proj = state.currentProject;
  if (!proj) return;
  const it = (proj.items || []).find((x) => x.id === itemId);
  if (!it) return;

  const tCount = Number(proj.termin_count || 0);
  // Pick first ready termin where this item has qty > 0, or fallback to selectedTermin
  let chosenTermin = preferredTermin;
  if (!chosenTermin) {
    for (let t = 1; t <= tCount; t++) {
      const tk = String(t);
      if (proj.termin_meta?.[tk]?.ready && Number(it.termin_qtys?.[tk] || 0) > 0) {
        chosenTermin = t;
        break;
      }
    }
    if (!chosenTermin) chosenTermin = state.selectedTermin || 1;
  }

  state.itemDistCtx = { itemId, terminNo: chosenTermin };
  renderItemDistModalContent();
  document.getElementById("itemDistModal").classList.add("open");
}

function renderItemDistModalContent() {
  const proj = state.currentProject;
  const ctx = state.itemDistCtx;
  if (!proj || !ctx) return;

  const it = (proj.items || []).find((x) => x.id === ctx.itemId);
  if (!it) return;
  const g = (proj.groups || []).find((x) => x.id === it.group_id);
  if (!g) return;

  const tCount = Number(proj.termin_count || 0);
  const tSel = document.getElementById("idTerminSelect");
  let tOpts = "";
  for (let t = 1; t <= tCount; t++) {
    const tk = String(t);
    const qT = Number(it.termin_qtys?.[tk] || 0);
    const tm = proj.termin_meta?.[tk] || {};
    tOpts += `<option value="${t}" ${ctx.terminNo === t ? "selected" : ""}>Termin ${t} (Qty: ${qT})${tm.locked ? " [Kunci]" : ""}</option>`;
  }
  tSel.innerHTML = tOpts;

  const tk = String(ctx.terminNo);
  const tm = proj.termin_meta?.[tk] || {};
  const isLocked = Boolean(tm.locked);
  const itemTerminQty = Number(it.termin_qtys?.[tk] || 0);

  document.getElementById("idModalTitle").textContent = `${it.name} — ${g.clean_name}`;
  document.getElementById("idModalSubtitle").textContent =
    `Harga Satuan: ${fmtRp(it.unit_price)} • Kuota RAB Termin ${ctx.terminNo}: ${fmtNum(itemTerminQty)} ${it.unit || "item"}`;

  const vehiclesByNorm = {};
  (proj.vehicles || []).forEach((v) => {
    if (!vehiclesByNorm[v.norm_type]) vehiclesByNorm[v.norm_type] = [];
    vehiclesByNorm[v.norm_type].push(v);
  });
  const gVehicles = getGroupVehicles(g, vehiclesByNorm);

  const itemById = {};
  (proj.items || []).forEach((x) => (itemById[x.id] = x));

  const itemQtyByVid = {};
  const totalRpByVid = {};
  (proj.allocations || []).forEach((al) => {
    if (Number(al.termin_no) !== Number(ctx.terminNo) || Number(al.qty) <= 0) return;
    const alItem = itemById[al.rab_item_id];
    if (!alItem) return;
    totalRpByVid[al.vehicle_id] = (totalRpByVid[al.vehicle_id] || 0) + Number(al.qty) * Number(alItem.unit_price);
    if (Number(al.rab_item_id) === Number(it.id)) {
      itemQtyByVid[al.vehicle_id] = (itemQtyByVid[al.vehicle_id] || 0) + Number(al.qty);
    }
  });

  const pref = g.prefix || "INV";
  const rows = gVehicles.map((v) => ({
    vehicle: v,
    no_po: `${pref}-${v.plate_number}`,
    qty: itemQtyByVid[v.id] || 0,
    total_rp: totalRpByVid[v.id] || 0,
  }));
  // Show plates holding this item first so user spots them immediately
  rows.sort((a, b) => b.qty - a.qty || a.vehicle.sort_order - b.vehicle.sort_order);

  const holders = rows.filter((r) => r.qty > 0);
  document.getElementById("idLockedNotice").style.display = isLocked ? "block" : "none";
  const moveBar = document.getElementById("idQuickMoveBar");
  moveBar.style.display = !isLocked && holders.length > 0 && rows.length > 1 ? "block" : "none";

  const fromSel = document.getElementById("idFromSelect");
  const toSel = document.getElementById("idToSelect");
  const qtyInp = document.getElementById("idMoveQty");

  if (holders.length > 0 && rows.length > 1) {
    fromSel.innerHTML = holders
      .map((r) => `<option value="${r.vehicle.id}" data-max="${r.qty}">${esc(r.no_po)} (${esc(r.vehicle.raw_type)}) — Qty: ${r.qty}</option>`)
      .join("");
    const syncToOptions = () => {
      const fromVid = Number(fromSel.value);
      const fromRow = holders.find((r) => r.vehicle.id === fromVid);
      qtyInp.max = String(fromRow ? fromRow.qty : 1);
      if (Number(qtyInp.value) > (fromRow ? fromRow.qty : 1)) qtyInp.value = "1";
      toSel.innerHTML = rows
        .filter((r) => r.vehicle.id !== fromVid)
        .map(
          (r) =>
            `<option value="${r.vehicle.id}">${esc(r.no_po)} (${esc(r.vehicle.raw_type)}) — Qty saat ini: ${r.qty} | Total: ${fmtRp(r.total_rp)}</option>`
        )
        .join("");
    };
    fromSel.onchange = syncToOptions;
    syncToOptions();
  }

  const tbody = document.getElementById("idPlateTableBody");
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="text-center" style="padding:16px;color:var(--text-muted);">Grup motor ini belum terhubung ke plat kendaraan mana pun.</td></tr>`;
  } else {
    tbody.innerHTML = rows
      .map(
        (r) => `
        <tr style="${r.qty > 0 ? "background:#ecfdf3;" : ""}">
          <td class="mono" style="font-weight:700;">${esc(r.no_po)}</td>
          <td class="mono">${esc(r.vehicle.plate_number)}</td>
          <td>${esc(r.vehicle.raw_type)}</td>
          <td class="text-center">${r.qty > 0 ? `<span class="badge badge-green">${r.qty}</span>` : `<span style="color:#94a3b8;">0</span>`}</td>
          <td class="text-right">${fmtRp(r.total_rp)}</td>
        </tr>
      `
      )
      .join("");
  }
}

function openEditRabModal(itemId) {
  const proj = state.currentProject;
  const it = (proj.items || []).find((x) => x.id === itemId);
  if (!it) return;

  state.editRabItemId = itemId;
  document.getElementById("erName").value = it.name;
  document.getElementById("erTotalQty").value = it.total_qty;
  document.getElementById("erUnitPrice").value = it.unit_price;

  const tCount = Number(proj.termin_count || 0);
  let html = "";
  for (let t = 1; t <= tCount; t++) {
    const tk = String(t);
    const isLocked = Boolean(proj.termin_meta?.[tk]?.locked);
    html += `
      <div class="form-group">
        <label class="form-label">Volume Termin ${t} ${isLocked ? "(Terkunci)" : ""}</label>
        <input class="input er-termin-qty" data-tk="${tk}" type="number" min="0" step="1" value="${Number(it.termin_qtys?.[tk] || 0)}" ${isLocked ? "disabled" : ""} />
      </div>
    `;
  }
  document.getElementById("erTerminInputsArea").innerHTML = html;
  document.getElementById("editRabModal").classList.add("open");
}

// --- EVENT LISTENERS ---
document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("btnNewProject").addEventListener("click", createNewProject);
  document.getElementById("btnNewProjectEmpty").addEventListener("click", createNewProject);

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => setTab(btn.dataset.tab));
  });

  // Project Name Modal events
  document.getElementById("btnCancelProjectName").addEventListener("click", () => {
    document.getElementById("projectNameModal").classList.remove("open");
    state.projectNameModalCtx = null;
  });
  document.getElementById("btnConfirmProjectName").addEventListener("click", submitProjectNameModal);
  document.getElementById("pmNameInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      submitProjectNameModal();
    }
  });

  // Project Title Rename in Topbar
  const saveTopbarTitle = async () => {
    if (!state.currentProject) return;
    const newName = document.getElementById("projectTitleInput").value.trim();
    if (!newName) {
      toast("Nama project tidak boleh kosong.", "error");
      return;
    }
    if (newName === state.currentProject.name) return;
    try {
      const updated = await api(`/api/projects/${state.currentProject.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: newName }),
      });
      applyProjectState(updated);
      toast(`Nama project disimpan: "${newName}".`, "success");
    } catch (err) {
      toast(err.message, "error");
    }
  };
  document.getElementById("btnSaveProjectTitle").addEventListener("click", saveTopbarTitle);
  document.getElementById("projectTitleInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      saveTopbarTitle();
    }
  });

  // RAB File inspect sheets & upload
  const rabInput = document.getElementById("rabFileInput");
  rabInput.addEventListener("change", async () => {
    const file = rabInput.files[0];
    document.getElementById("btnUploadRab").disabled = !file;
    const sheetGrp = document.getElementById("rabSheetGroup");
    if (!file) {
      sheetGrp.style.display = "none";
      return;
    }
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await api("/api/rab/sheets", { method: "POST", body: fd });
      const sel = document.getElementById("rabSheetSelect");
      if (res.sheets && res.sheets.length > 1) {
        sel.innerHTML =
          `<option value="">Deteksi Otomatis Sheet RAB Utama</option>` +
          res.sheets.map((s) => `<option value="${esc(s)}">${esc(s)}</option>`).join("");
        sheetGrp.style.display = "block";
      } else {
        sel.innerHTML = "";
        sheetGrp.style.display = "none";
      }
    } catch (err) {
      toast(err.message, "error");
    }
  });

  document.getElementById("btnUploadRab").addEventListener("click", async () => {
    const file = rabInput.files[0];
    if (!file || !state.currentProject) return;
    const btn = document.getElementById("btnUploadRab");
    btn.disabled = true;
    btn.textContent = "Memproses File RAB...";
    try {
      const fd = new FormData();
      fd.append("file", file);
      const sheetVal = document.getElementById("rabSheetSelect").value;
      if (sheetVal) fd.append("sheet_name", sheetVal);
      const updated = await api(`/api/projects/${state.currentProject.id}/upload-rab`, {
        method: "POST",
        body: fd,
      });
      rabInput.value = "";
      document.getElementById("rabSheetGroup").style.display = "none";
      applyProjectState(updated);
      toast("File RAB berhasil dibaca & divalidasi!", "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.textContent = "Proses / Update File RAB";
      btn.disabled = !rabInput.files[0];
    }
  });

  // Vehicle File upload & paste
  const vehInput = document.getElementById("vehFileInput");
  vehInput.addEventListener("change", () => {
    document.getElementById("btnUploadVeh").disabled = !vehInput.files[0];
  });

  document.getElementById("btnUploadVeh").addEventListener("click", async () => {
    const file = vehInput.files[0];
    if (!file || !state.currentProject) return;
    const btn = document.getElementById("btnUploadVeh");
    btn.disabled = true;
    try {
      const fd = new FormData();
      fd.append("file", file);
      const updated = await api(`/api/projects/${state.currentProject.id}/upload-vehicles`, {
        method: "POST",
        body: fd,
      });
      vehInput.value = "";
      applyProjectState(updated);
      toast(`Daftar kendaraan (${updated.vehicles.length} plat) berhasil dimuat!`, "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = !vehInput.files[0];
    }
  });

  document.getElementById("btnPasteVeh").addEventListener("click", async () => {
    if (!state.currentProject) return;
    const text = document.getElementById("pasteVehText").value;
    if (!text.trim()) {
      toast("Tempel daftar merk & plat terlebih dahulu.", "error");
      return;
    }
    try {
      const updated = await api(`/api/projects/${state.currentProject.id}/paste-vehicles`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      document.getElementById("pasteVehText").value = "";
      applyProjectState(updated);
      toast(`Daftar kendaraan (${updated.vehicles.length} plat) berhasil disimpan!`, "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // Live preview listeners for Document Header/Footer Settings
  [
    "cfgInvoiceHeading",
    "cfgPoLabel",
    "cfgCompanyName",
    "cfgCompanyAddress",
    "cfgSignerGreeting",
    "cfgSignerName",
    "cfgClientName",
    "cfgClientAddress",
    "cfgTaxNote",
  ].forEach((id) => {
    document.getElementById(id)?.addEventListener("input", renderDocHeaderLivePreview);
  });

  // Save Document Header/Footer Settings
  document.getElementById("btnSaveDocSettings").addEventListener("click", async () => {
    if (!state.currentProject) return;
    try {
      const payload = {
        invoice_heading: document.getElementById("cfgInvoiceHeading").value,
        po_label: document.getElementById("cfgPoLabel").value,
        company_name: document.getElementById("cfgCompanyName").value,
        company_address: document.getElementById("cfgCompanyAddress").value,
        signer_greeting: document.getElementById("cfgSignerGreeting").value,
        signer_name: document.getElementById("cfgSignerName").value,
        client_name: document.getElementById("cfgClientName").value,
        client_address: document.getElementById("cfgClientAddress").value,
        tax_note: document.getElementById("cfgTaxNote").value,
      };
      const updated = await api(`/api/projects/${state.currentProject.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      applyProjectState(updated);
      toast("Pengaturan dokumen & kop invoice disimpan.", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // Save Group Mappings & Prefixes (supports multi-type per RAB group + user approval)
  document.getElementById("btnSaveMappings").addEventListener("click", async () => {
    if (!state.currentProject) return;
    const mappings = [...document.querySelectorAll("#mappingTableBody tr[data-map-gid]")].map((tr) => {
      const checkedTypes = [...tr.querySelectorAll(".map-vtype-cb:checked")].map((c) => c.value);
      return {
        group_id: Number(tr.dataset.mapGid),
        mapped_vehicle_type: checkedTypes[0] || "",
        mapped_vehicle_types: checkedTypes,
        display_vehicle_type: tr.querySelector(".map-disp-input").value.trim(),
        use_raw_vehicle_type: tr.querySelector(".map-use-raw-cb").checked,
        user_approved: tr.querySelector(".map-approve-cb").checked,
        prefix: tr.querySelector(".map-prefix-input").value.trim().toUpperCase(),
      };
    });
    try {
      const updated = await api(`/api/projects/${state.currentProject.id}/mappings`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mappings }),
      });
      applyProjectState(updated);
      toast("Mapping grup motor, validasi user & singkatan prefix disimpan!", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // Filters on Tab 2
  document.getElementById("vehFilterType").addEventListener("change", () => {
    if (state.currentProject) renderVehicleTableRows(state.currentProject);
  });
  document.getElementById("vehSearchInput").addEventListener("input", () => {
    if (state.currentProject) renderVehicleTableRows(state.currentProject);
  });
  document.getElementById("vehOnlyWarnCb").addEventListener("change", () => {
    if (state.currentProject) renderVehicleTableRows(state.currentProject);
  });
  document.getElementById("rabFilterGroup").addEventListener("change", () => {
    if (state.currentProject) renderRabItemsTable(state.currentProject);
  });
  document.getElementById("rabSearchInput").addEventListener("input", () => {
    if (state.currentProject) renderRabItemsTable(state.currentProject);
  });

  // Item Distribution Modal (from RAB table)
  document.getElementById("idTerminSelect").addEventListener("change", (e) => {
    if (state.itemDistCtx) {
      state.itemDistCtx.terminNo = Number(e.target.value);
      renderItemDistModalContent();
    }
  });
  document.getElementById("btnCloseItemDist").addEventListener("click", () => {
    document.getElementById("itemDistModal").classList.remove("open");
    state.itemDistCtx = null;
  });
  document.getElementById("btnIdExecuteMove").addEventListener("click", async () => {
    if (!state.currentProject || !state.itemDistCtx) return;
    try {
      const updated = await api(`/api/projects/${state.currentProject.id}/transfer-item`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          termin_no: state.itemDistCtx.terminNo,
          rab_item_id: state.itemDistCtx.itemId,
          from_vehicle_id: Number(document.getElementById("idFromSelect").value),
          to_vehicle_id: Number(document.getElementById("idToSelect").value),
          qty: Number(document.getElementById("idMoveQty").value || 1),
        }),
      });
      applyProjectState(updated);
      renderItemDistModalContent();
      toast("Item berhasil dipindahkan ke plat tujuan!", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // Tab 3 controls
  document.getElementById("previewTerminSelect").addEventListener("change", (e) => {
    state.selectedTermin = Number(e.target.value);
    if (state.currentProject) renderPreviewTab(state.currentProject);
  });
  document.getElementById("previewGroupFilter").addEventListener("change", () => {
    if (state.currentProject) renderPreviewTab(state.currentProject);
  });
  document.getElementById("previewPlateSearch").addEventListener("input", () => {
    if (state.currentProject) renderPreviewTab(state.currentProject);
  });
  document.getElementById("termDateFormat").addEventListener("change", (e) => {
    const inp = document.getElementById("termInvoiceDate");
    inp.placeholder = e.target.value === "dd-mm-yyyy" ? "11-12-2026" : "07-2026";
  });

  document.getElementById("btnSaveTerminMeta").addEventListener("click", async () => {
    if (!state.currentProject) return;
    const tk = String(state.selectedTermin);
    try {
      const updated = await api(`/api/projects/${state.currentProject.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          termin_meta: {
            [tk]: {
              rekap_title: document.getElementById("termRekapTitle").value.trim(),
              date_format: document.getElementById("termDateFormat").value,
              invoice_date: document.getElementById("termInvoiceDate").value.trim(),
              discount_percent: Number(document.getElementById("termDiscount").value || 0),
            },
          },
        }),
      });
      applyProjectState(updated);
      toast(`Pengaturan Termin ${tk} disimpan.`, "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  document.getElementById("btnRedistributeStd").addEventListener("click", async () => {
    if (!state.currentProject) return;
    try {
      const updated = await api(`/api/projects/${state.currentProject.id}/redistribute`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ termin_no: state.selectedTermin, shuffle: false }),
      });
      applyProjectState(updated);
      toast(`Pembagian standar Termin ${state.selectedTermin} selesai.`, "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  document.getElementById("btnRedistributeShuffle").addEventListener("click", async () => {
    if (!state.currentProject) return;
    try {
      const updated = await api(`/api/projects/${state.currentProject.id}/redistribute`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ termin_no: state.selectedTermin, shuffle: true }),
      });
      applyProjectState(updated);
      toast(`Variasi pembagian seimbang Termin ${state.selectedTermin} diterapkan.`, "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  document.getElementById("btnToggleLockPreview").addEventListener("click", async () => {
    if (!state.currentProject) return;
    const tk = String(state.selectedTermin);
    const curLocked = Boolean(state.currentProject.termin_meta?.[tk]?.locked);
    try {
      const updated = await api(`/api/projects/${state.currentProject.id}/termins/${state.selectedTermin}/status`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ locked: !curLocked }),
      });
      applyProjectState(updated);
      toast(!curLocked ? `Termin ${tk} dikunci.` : `Kunci Termin ${tk} dibuka.`, "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // Transfer Modal Actions
  document.getElementById("btnCancelTransfer").addEventListener("click", () => {
    document.getElementById("transferModal").classList.remove("open");
  });

  document.getElementById("btnConfirmTransfer").addEventListener("click", async () => {
    if (!state.currentProject || !state.transferCtx) return;
    const swapVal = document.getElementById("trSwapItemSelect").value;
    try {
      const updated = await api(`/api/projects/${state.currentProject.id}/transfer-item`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          termin_no: state.transferCtx.terminNo,
          rab_item_id: state.transferCtx.rabItemId,
          from_vehicle_id: state.transferCtx.fromVehicleId,
          to_vehicle_id: Number(document.getElementById("trToVehicleSelect").value),
          qty: Number(document.getElementById("trQty").value || 1),
          swap_item_id: swapVal ? Number(swapVal) : null,
        }),
      });
      document.getElementById("transferModal").classList.remove("open");
      applyProjectState(updated);
      toast("Perpindahan alokasi item berhasil disimpan!", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // Edit RAB Item Modal Actions
  document.getElementById("btnCancelEditRab").addEventListener("click", () => {
    document.getElementById("editRabModal").classList.remove("open");
  });

  document.getElementById("btnConfirmEditRab").addEventListener("click", async () => {
    if (!state.currentProject || !state.editRabItemId) return;
    const terminQtys = {};
    document.querySelectorAll(".er-termin-qty").forEach((inp) => {
      if (!inp.disabled) {
        terminQtys[inp.dataset.tk] = Number(inp.value || 0);
      }
    });
    try {
      const updated = await api(`/api/projects/${state.currentProject.id}/rab-items/${state.editRabItemId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: document.getElementById("erName").value.trim(),
          total_qty: Number(document.getElementById("erTotalQty").value || 0),
          unit_price: Number(document.getElementById("erUnitPrice").value || 0),
          termin_qtys: terminQtys,
        }),
      });
      document.getElementById("editRabModal").classList.remove("open");
      applyProjectState(updated);
      toast("Item RAB berhasil dikoreksi & dihitung ulang!", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // Tab 4 Export
  document.getElementById("exportTerminSelect").addEventListener("change", () => {
    if (state.currentProject) updateExportSummary(state.currentProject);
  });

  document.getElementById("btnDownloadExcel").addEventListener("click", () => {
    if (!state.currentProject) return;
    const tNo = Number(document.getElementById("exportTerminSelect").value || 1);
    const allCbs = [...document.querySelectorAll(".export-group-cb")];
    const checkedIds = allCbs.filter((c) => c.checked).map((c) => c.value);
    let url = `/api/projects/${state.currentProject.id}/export/${tNo}`;
    if (checkedIds.length < allCbs.length) {
      url += `?group_ids=${encodeURIComponent(checkedIds.join(","))}`;
    }
    window.location.href = url;
    toast(`Mengunduh file Excel Termin ${tNo}...`, "success");
  });

  loadProjectList();
});
