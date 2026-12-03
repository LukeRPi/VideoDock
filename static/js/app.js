/* Controller principale dell'applicazione VideoDock2 */
(function (global) {
  "use strict";

  var VD = (global.VideoDock = global.VideoDock || {});

  var TEXT_SWATCHES = [
    "#FFFFFF",
    "#FFE600",
    "#000000",
    "#EF4444",
    "#38BDF8",
    "#4ADE80",
    "#FB923C",
    "#F472B6"
  ];

  var BG_SWATCHES = [
    "#000000",
    "#1E293B",
    "#FFFFFF",
    "#1D4ED8",
    "#B91C1C",
    "#15803D"
  ];

  var state = {
    health: null,
    fonts: [],
    fontMap: {},
    logoInfo: { available: false, aspect_ratio: 1, version_tag: "" },
    project: null,
    selectedOverlayId: null,
    saveTimer: null,
    pollTimer: null,
    rafId: null
  };

  // --- Utility ---------------------------------------------------------------

  function byId(id) {
    return document.getElementById(id);
  }

  function genId() {
    return "t" + Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
  }

  function formatTime(sec) {
    var total = Math.max(0, Number(sec) || 0);
    var mins = Math.floor(total / 60);
    var secs = Math.floor(total % 60);
    var mm = mins < 10 ? "0" + mins : String(mins);
    var ss = secs < 10 ? "0" + secs : String(secs);
    return mm + ":" + ss;
  }

  function formatTimePrecise(sec) {
    var total = Math.max(0, Number(sec) || 0);
    var mins = Math.floor(total / 60);
    var rem = total - mins * 60;
    var mm = mins < 10 ? "0" + mins : String(mins);
    var ss = rem < 10 ? "0" + rem.toFixed(1) : rem.toFixed(1);
    return mm + ":" + ss;
  }

  function parseTimeInput(str) {
    if (!str) {
      return null;
    }
    var cleaned = str.trim().replace(",", ".");
    if (cleaned.indexOf(":") >= 0) {
      var parts = cleaned.split(":");
      if (parts.length !== 2) {
        return null;
      }
      var m = parseFloat(parts[0]);
      var s = parseFloat(parts[1]);
      if (isNaN(m) || isNaN(s) || m < 0 || s < 0) {
        return null;
      }
      return m * 60 + s;
    }
    var direct = parseFloat(cleaned);
    if (isNaN(direct) || direct < 0) {
      return null;
    }
    return direct;
  }

  function formatDateIt(isoStr) {
    try {
      var d = new Date(isoStr);
      return d.toLocaleDateString("it-IT", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit"
      });
    } catch (e) {
      return "";
    }
  }

  function fontSizeToPt(val) {
    var pt = Math.round((Number(val) || 0.06) * 1000);
    return Math.max(12, Math.min(200, pt));
  }

  function ptToFontSize(pt) {
    var clamped = Math.max(12, Math.min(200, Math.round(Number(pt) || 60)));
    return Number((clamped / 1000).toFixed(3));
  }

  function ensureProjectLogo() {
    if (!state.project) {
      return null;
    }
    if (!state.project.logo) {
      state.project.logo = {
        enabled: false,
        x: 0.88,
        y: 0.14,
        size: 0.16,
        glow_color: "none",
        glow_spread: 0.25,
        glow_softness: 0.40
      };
    }
    return state.project.logo;
  }

  function getSelectedOverlay() {
    if (!state.project || !state.selectedOverlayId) {
      return null;
    }
    var list = state.project.overlays || [];
    for (var i = 0; i < list.length; i++) {
      if (list[i].id === state.selectedOverlayId) {
        return list[i];
      }
    }
    return null;
  }

  function getVideoDuration() {
    var videoEl = byId("video-player");
    if (state.project && state.project.video && state.project.video.duration) {
      return state.project.video.duration;
    }
    return videoEl && isFinite(videoEl.duration) && videoEl.duration > 0 ? videoEl.duration : 10;
  }

  // --- Font injection via @font-face locali ---------------------------------

  function injectFonts(fontsList) {
    state.fonts = fontsList || [];
    state.fontMap = {};
    var cssRules = [];
    var selectEl = byId("select-font");
    selectEl.innerHTML = "";

    for (var i = 0; i < state.fonts.length; i++) {
      var f = state.fonts[i];
      state.fontMap[f.id] = f;
      cssRules.push(
        "@font-face { font-family: '" +
          f.css_family +
          "'; src: url('" +
          f.url +
          "') format('" +
          (f.format || "truetype") +
          "'); font-weight: bold; font-style: normal; font-display: swap; }"
      );
      var opt = document.createElement("option");
      opt.value = f.id;
      opt.textContent = f.label + " — " + f.description;
      selectEl.appendChild(opt);
    }

    var styleTag = document.createElement("style");
    styleTag.textContent = cssRules.join("\n");
    document.head.appendChild(styleTag);
  }

  // --- Swatches colore ------------------------------------------------------

  function buildSwatches(containerId, colors, onPick) {
    var container = byId(containerId);
    container.innerHTML = "";
    for (var i = 0; i < colors.length; i++) {
      (function (hex) {
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "swatch";
        btn.style.backgroundColor = hex;
        btn.setAttribute("data-color", hex.toUpperCase());
        btn.title = hex;
        btn.addEventListener("click", function () {
          onPick(hex.toUpperCase());
        });
        container.appendChild(btn);
      })(colors[i]);
    }
  }

  function highlightSwatch(containerId, activeHex) {
    var container = byId(containerId);
    var target = (activeHex || "").toUpperCase();
    var btns = container.querySelectorAll(".swatch");
    for (var i = 0; i < btns.length; i++) {
      btns[i].classList.toggle("active", btns[i].getAttribute("data-color") === target);
    }
  }

  // --- Views ----------------------------------------------------------------

  function stopPolling() {
    if (state.pollTimer) {
      clearTimeout(state.pollTimer);
      state.pollTimer = null;
    }
  }

  function stopPlaybackLoop() {
    if (state.rafId) {
      cancelAnimationFrame(state.rafId);
      state.rafId = null;
    }
  }

  function showHomeView() {
    stopPolling();
    stopPlaybackLoop();
    var videoEl = byId("video-player");
    videoEl.pause();
    videoEl.removeAttribute("src");
    videoEl.load();

    state.project = null;
    state.selectedOverlayId = null;
    byId("editor-view").classList.add("hidden");
    byId("home-view").classList.remove("hidden");
    byId("export-modal").classList.add("hidden");

    if (window.location.hash) {
      try {
        history.replaceState(null, "", "/");
      } catch (e) {
        window.location.hash = "";
      }
    }
    loadProjectsList();
  }

  function showEditorView() {
    byId("home-view").classList.add("hidden");
    byId("editor-view").classList.remove("hidden");
  }

  // --- Home: lista progetti e upload ----------------------------------------

  function loadProjectsList() {
    VD.api
      .listProjects()
      .then(function (items) {
        var grid = byId("projects-grid");
        var empty = byId("projects-empty");
        grid.innerHTML = "";

        if (!items || !items.length) {
          empty.classList.remove("hidden");
          return;
        }
        empty.classList.add("hidden");

        for (var i = 0; i < items.length; i++) {
          grid.appendChild(createProjectCard(items[i]));
        }
      })
      .catch(function (err) {
        showHomeError(err.message);
      });
  }

  function createProjectCard(item) {
    var card = document.createElement("div");
    card.className = "project-card";

    var thumbWrap = document.createElement("div");
    thumbWrap.className = "project-thumb-wrap";
    thumbWrap.addEventListener("click", function () {
      openProject(item.id);
    });

    if (item.has_thumb) {
      var img = document.createElement("img");
      img.src = "/api/projects/" + encodeURIComponent(item.id) + "/thumb";
      img.alt = item.name;
      img.loading = "lazy";
      thumbWrap.appendChild(img);
    } else {
      var ph = document.createElement("span");
      ph.className = "project-thumb-placeholder";
      ph.textContent = item.status === "processing_proxy" ? "Preparazione..." : "Anteprima video";
      thumbWrap.appendChild(ph);
    }

    if (item.duration) {
      var pill = document.createElement("span");
      pill.className = "project-duration-pill";
      pill.textContent = formatTime(item.duration);
      thumbWrap.appendChild(pill);
    }

    var body = document.createElement("div");
    body.className = "project-card-body";

    var title = document.createElement("div");
    title.className = "project-card-title";
    title.textContent = item.name;
    title.title = item.name;

    var countLabel =
      item.overlay_count === 1 ? "1 testo" : item.overlay_count + " testi";
    var meta = document.createElement("div");
    meta.className = "project-card-meta";
    meta.textContent = countLabel + " • " + formatDateIt(item.updated_at);

    var actions = document.createElement("div");
    actions.className = "project-card-actions";

    var openBtn = document.createElement("button");
    openBtn.type = "button";
    openBtn.className = "btn btn-primary btn-sm btn-open";
    openBtn.textContent = "Apri";
    openBtn.addEventListener("click", function () {
      openProject(item.id);
    });
    actions.appendChild(openBtn);

    if (item.has_export) {
      var dlLink = document.createElement("a");
      dlLink.className = "btn btn-success-outline btn-sm";
      dlLink.href = "/api/projects/" + encodeURIComponent(item.id) + "/export/download";
      dlLink.textContent = "Scarica";
      actions.appendChild(dlLink);
    }

    var delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn btn-danger-ghost btn-sm";
    delBtn.textContent = "Elimina";
    delBtn.addEventListener("click", function () {
      if (!window.confirm('Vuoi eliminare il progetto "' + item.name + '"?')) {
        return;
      }
      VD.api
        .deleteProject(item.id)
        .then(function () {
          loadProjectsList();
        })
        .catch(function (err) {
          showHomeError(err.message);
        });
    });
    actions.appendChild(delBtn);

    body.appendChild(title);
    body.appendChild(meta);
    body.appendChild(actions);

    card.appendChild(thumbWrap);
    card.appendChild(body);
    return card;
  }

  function showHomeError(msg) {
    var box = byId("home-error");
    if (!msg) {
      box.classList.add("hidden");
      box.textContent = "";
      return;
    }
    box.textContent = msg;
    box.classList.remove("hidden");
  }

  function handleFileSelected(file) {
    if (!file) {
      return;
    }
    showHomeError("");

    var dropzone = byId("dropzone");
    var progBox = byId("upload-progress-box");
    var progBar = byId("upload-progress-bar");
    var progPct = byId("upload-progress-pct");
    var progLabel = byId("upload-progress-label");

    dropzone.classList.add("hidden");
    progBox.classList.remove("hidden");
    progLabel.textContent = 'Caricamento "' + file.name + '" sul server...';
    progBar.style.width = "0%";
    progPct.textContent = "0%";

    VD.api
      .uploadVideo(file, function (pct) {
        progBar.style.width = pct + "%";
        progPct.textContent = pct + "%";
        if (pct >= 100) {
          progLabel.textContent = "Analisi del video sul server...";
        }
      })
      .then(function (project) {
        dropzone.classList.remove("hidden");
        progBox.classList.add("hidden");
        byId("file-input").value = "";
        openProject(project.id);
      })
      .catch(function (err) {
        dropzone.classList.remove("hidden");
        progBox.classList.add("hidden");
        byId("file-input").value = "";
        showHomeError(err.message || "Impossibile caricare il video.");
      });
  }

  // --- Apertura progetto nell'editor ----------------------------------------

  var stageCtrl = null;
  var timelineCtrl = null;

  function openProject(projectId) {
    stopPolling();
    showEditorView();
    window.location.hash = "project=" + encodeURIComponent(projectId);
    byId("editor-banner").classList.add("hidden");

    VD.api
      .getProject(projectId)
      .then(function (project) {
        applyLoadedProject(project, true);
      })
      .catch(function (err) {
        showHomeView();
        showHomeError(err.message || "Progetto non trovato.");
      });
  }

  function applyLoadedProject(project, initialLoad) {
    state.project = project;
    byId("project-name-input").value = project.name || "";
    updateDownloadButton();

    var banner = byId("editor-banner");
    if (project.error_message) {
      banner.textContent = project.error_message;
      banner.classList.remove("hidden");
    } else {
      banner.classList.add("hidden");
    }

    var loadingEl = byId("stage-loading");
    if (project.status === "processing_proxy" || project.status === "uploading") {
      loadingEl.classList.remove("hidden");
      byId("stage-loading-text").textContent =
        project.status_message || "Preparazione anteprima leggera sul server...";
      byId("stage-loading-bar").style.width = Math.max(5, project.progress || 0) + "%";
      byId("stage-loading-pct").textContent = (project.progress || 0) + "%";
      scheduleProjectPoll(project.id);
      return;
    }

    loadingEl.classList.add("hidden");

    if (project.status === "error") {
      byId("btn-export").disabled = true;
      byId("btn-add-text").disabled = true;
      return;
    }

    byId("btn-export").disabled = project.status === "exporting";
    byId("btn-add-text").disabled = false;

    if (initialLoad || !byId("video-player").getAttribute("src")) {
      var videoEl = byId("video-player");
      videoEl.src = "/api/projects/" + encodeURIComponent(project.id) + "/proxy";
      videoEl.load();
    }

    var duration = getVideoDuration();
    byId("seek-slider").max = duration.toFixed(2);
    timelineCtrl.setDuration(duration);

    if (!state.selectedOverlayId && project.overlays && project.overlays.length) {
      state.selectedOverlayId = project.overlays[0].id;
    }

    renderAllEditorUI();
    updateTimeReadout();

    if (project.status === "exporting") {
      openExportModalWorking(project);
      scheduleExportPoll(project.id);
    }
  }

  function scheduleProjectPoll(projectId) {
    stopPolling();
    state.pollTimer = setTimeout(function () {
      VD.api
        .getProject(projectId)
        .then(function (project) {
          if (!state.project || state.project.id !== projectId) {
            return;
          }
          var becameReady =
            state.project.status !== "ready" && project.status === "ready";
          applyLoadedProject(project, becameReady);
        })
        .catch(function () {
          scheduleProjectPoll(projectId);
        });
    }, 650);
  }

  function updateDownloadButton() {
    var dlBtn = byId("btn-download-existing");
    if (state.project && state.project.has_export) {
      dlBtn.href =
        "/api/projects/" + encodeURIComponent(state.project.id) + "/export/download";
      dlBtn.classList.remove("hidden");
    } else {
      dlBtn.classList.add("hidden");
    }
  }

  // --- Rendering UI Editor --------------------------------------------------

  function renderAllEditorUI() {
    if (!state.project) {
      return;
    }
    var overlays = state.project.overlays || [];
    var logo = ensureProjectLogo();
    stageCtrl.setData(overlays, state.selectedOverlayId);
    stageCtrl.setLogo(logo, false);
    timelineCtrl.setData(overlays, state.selectedOverlayId);
    renderOverlayList();
    renderLogoPanel();
    renderInspector();
  }

  function renderLogoPanel() {
    var available = Boolean(state.logoInfo && state.logoInfo.available);
    var toggleWrap = byId("logo-toggle-wrap");
    var missingNote = byId("logo-missing-note");
    var controls = byId("logo-controls");

    if (!available) {
      toggleWrap.classList.add("hidden");
      controls.classList.add("hidden");
      missingNote.classList.remove("hidden");
      return;
    }

    missingNote.classList.add("hidden");
    toggleWrap.classList.remove("hidden");

    var logo = ensureProjectLogo();
    if (!logo) {
      controls.classList.add("hidden");
      return;
    }

    byId("input-logo-enabled").checked = Boolean(logo.enabled);
    controls.classList.toggle("hidden", !logo.enabled);

    var sizePct = Math.round((Number(logo.size) || 0.16) * 100);
    byId("input-logo-size").value = String(sizePct);
    byId("logo-size-value").textContent = sizePct + "%";

    var glowBtns = document.querySelectorAll("[data-logo-glow]");
    for (var i = 0; i < glowBtns.length; i++) {
      glowBtns[i].classList.toggle(
        "active",
        glowBtns[i].getAttribute("data-logo-glow") === (logo.glow_color || "none")
      );
    }

    var hasGlow = logo.glow_color === "white" || logo.glow_color === "black";
    byId("logo-glow-sliders").classList.toggle("hidden", !hasGlow);

    var spreadPct = Math.round((Number(logo.glow_spread) || 0) * 100);
    byId("input-logo-spread").value = String(spreadPct);
    byId("logo-spread-value").textContent = spreadPct + "%";

    var softnessPct = Math.round((Number(logo.glow_softness) || 0) * 100);
    byId("input-logo-softness").value = String(softnessPct);
    byId("logo-softness-value").textContent = softnessPct + "%";
  }

  function renderOverlayList() {
    var listEl = byId("overlay-list");
    var emptyEl = byId("overlay-list-empty");
    var badgeEl = byId("overlay-count-badge");
    var overlays = (state.project && state.project.overlays) || [];

    badgeEl.textContent = String(overlays.length);
    listEl.innerHTML = "";

    if (!overlays.length) {
      emptyEl.classList.remove("hidden");
      return;
    }
    emptyEl.classList.add("hidden");

    for (var i = 0; i < overlays.length; i++) {
      (function (ov) {
        var item = document.createElement("div");
        item.className =
          "overlay-list-item" + (ov.id === state.selectedOverlayId ? " selected" : "");

        var textSpan = document.createElement("span");
        textSpan.className = "overlay-list-text";
        var firstLine = (ov.text || "").split("\n")[0].trim() || "(Testo vuoto)";
        textSpan.textContent = firstLine;

        var timeSpan = document.createElement("span");
        timeSpan.className = "overlay-list-time";
        timeSpan.textContent =
          formatTime(ov.start_time) + " – " + formatTime(ov.end_time);

        item.appendChild(textSpan);
        item.appendChild(timeSpan);
        item.addEventListener("click", function () {
          selectOverlay(ov.id, true);
        });
        listEl.appendChild(item);
      })(overlays[i]);
    }
  }

  function renderInspector() {
    var card = byId("inspector-card");
    var ov = getSelectedOverlay();
    if (!ov) {
      card.classList.add("hidden");
      return;
    }
    card.classList.remove("hidden");

    byId("input-text").value = ov.text || "";
    byId("input-start-time").value = formatTimePrecise(ov.start_time);
    byId("input-end-time").value = formatTimePrecise(ov.end_time);
    byId("select-font").value = ov.font_id || "moderno";

    var ptVal = fontSizeToPt(ov.font_size);
    byId("input-font-size").value = String(ptVal);
    byId("input-font-size-pt").value = String(ptVal);
    byId("select-font-size-preset").value = "";

    byId("input-text-color").value = ov.color;
    highlightSwatch("text-color-swatches", ov.color);

    var segBtns = document.querySelectorAll("[data-bg-style]");
    for (var i = 0; i < segBtns.length; i++) {
      segBtns[i].classList.toggle(
        "active",
        segBtns[i].getAttribute("data-bg-style") === ov.bg_style
      );
    }

    var bgColorSection = byId("bg-color-section");
    bgColorSection.classList.toggle("hidden", ov.bg_style === "none");
    byId("input-bg-color").value = ov.bg_color;
    highlightSwatch("bg-color-swatches", ov.bg_color);

    byId("input-fade").checked = Boolean(ov.fade);
  }

  function selectOverlay(overlayId, jumpVideoIfHidden) {
    state.selectedOverlayId = overlayId;
    var ov = getSelectedOverlay();
    if (ov && jumpVideoIfHidden) {
      var videoEl = byId("video-player");
      var t = videoEl.currentTime || 0;
      if (t < ov.start_time || t > ov.end_time) {
        var target = Math.min(getVideoDuration(), ov.start_time + 0.08);
        seekTo(target);
      }
    }
    stageCtrl.setSelected(state.selectedOverlayId);
    timelineCtrl.setSelected(state.selectedOverlayId);
    renderOverlayList();
    renderInspector();
  }

  // --- Auto-salvataggio bozze sul server ------------------------------------

  function setSaveStatus(mode, text) {
    var el = byId("save-status");
    el.className = "save-status" + (mode ? " " + mode : "");
    el.textContent = text;
  }

  function scheduleSave(immediate) {
    if (!state.project) {
      return;
    }
    if (state.saveTimer) {
      clearTimeout(state.saveTimer);
      state.saveTimer = null;
    }
    setSaveStatus("saving", "Salvataggio...");

    var delay = immediate ? 0 : 500;
    state.saveTimer = setTimeout(function () {
      flushSave();
    }, delay);
  }

  function flushSave() {
    if (state.saveTimer) {
      clearTimeout(state.saveTimer);
      state.saveTimer = null;
    }
    if (!state.project) {
      return Promise.resolve();
    }
    var projectId = state.project.id;
    var payload = {
      name: state.project.name,
      overlays: state.project.overlays,
      logo: ensureProjectLogo()
    };
    return VD.api
      .updateProject(projectId, payload)
      .then(function (updated) {
        if (state.project && state.project.id === projectId) {
          state.project.updated_at = updated.updated_at;
        }
        setSaveStatus("", "Salvato");
      })
      .catch(function () {
        setSaveStatus("error", "Errore salvataggio");
      });
  }

  // --- Azioni sui testi -----------------------------------------------------

  function addNewOverlay() {
    if (!state.project) {
      return;
    }
    var videoEl = byId("video-player");
    var duration = getVideoDuration();
    var now = Math.max(0, Math.min(duration - 0.5, videoEl.currentTime || 0));
    var end = Math.min(duration, now + 4.0);
    if (end - now < 0.5) {
      now = Math.max(0, duration - 3.0);
      end = duration;
    }

    var newOv = {
      id: genId(),
      text: "Scrivi il tuo testo",
      x: 0.5,
      y: 0.80,
      start_time: Number(now.toFixed(2)),
      end_time: Number(end.toFixed(2)),
      font_id: "moderno",
      font_size: 0.06,
      color: "#FFFFFF",
      bg_style: "box",
      bg_color: "#000000",
      fade: true
    };

    state.project.overlays.push(newOv);
    state.selectedOverlayId = newOv.id;
    renderAllEditorUI();
    scheduleSave(false);

    var textArea = byId("input-text");
    textArea.focus();
    textArea.select();
  }

  function duplicateSelectedOverlay() {
    var ov = getSelectedOverlay();
    if (!ov || !state.project) {
      return;
    }
    var copy = {
      id: genId(),
      text: ov.text,
      x: Math.min(0.9, Number((ov.x + 0.03).toFixed(4))),
      y: Math.max(0.1, Number((ov.y - 0.08).toFixed(4))),
      start_time: ov.start_time,
      end_time: ov.end_time,
      font_id: ov.font_id,
      font_size: ov.font_size,
      color: ov.color,
      bg_style: ov.bg_style,
      bg_color: ov.bg_color,
      fade: ov.fade
    };
    state.project.overlays.push(copy);
    state.selectedOverlayId = copy.id;
    renderAllEditorUI();
    scheduleSave(false);
  }

  function deleteSelectedOverlay() {
    var ov = getSelectedOverlay();
    if (!ov || !state.project) {
      return;
    }
    state.project.overlays = state.project.overlays.filter(function (item) {
      return item.id !== ov.id;
    });
    state.selectedOverlayId = state.project.overlays.length
      ? state.project.overlays[0].id
      : null;
    renderAllEditorUI();
    scheduleSave(false);
  }

  // --- Controllo Player Video (zero spreco CPU a riposo) --------------------

  function seekTo(sec) {
    var videoEl = byId("video-player");
    var duration = getVideoDuration();
    var clamped = Math.max(0, Math.min(duration, sec));
    videoEl.currentTime = clamped;
    updateTimeReadout();
    stageCtrl.updateVisibility(clamped);
    timelineCtrl.setPlayhead(clamped);
  }

  function updateTimeReadout() {
    var videoEl = byId("video-player");
    var current = videoEl.currentTime || 0;
    var duration = getVideoDuration();
    byId("time-display").textContent = formatTime(current) + " / " + formatTime(duration);
    byId("seek-slider").value = current.toFixed(2);
    timelineCtrl.setPlayhead(current);
  }

  function startPlaybackLoop() {
    stopPlaybackLoop();
    var videoEl = byId("video-player");

    function tick() {
      if (videoEl.paused || videoEl.ended) {
        state.rafId = null;
        return;
      }
      var t = videoEl.currentTime || 0;
      stageCtrl.updateVisibility(t);
      timelineCtrl.setPlayhead(t);
      byId("seek-slider").value = t.toFixed(2);
      byId("time-display").textContent = formatTime(t) + " / " + formatTime(getVideoDuration());
      state.rafId = requestAnimationFrame(tick);
    }

    state.rafId = requestAnimationFrame(tick);
  }

  function togglePlayPause() {
    var videoEl = byId("video-player");
    if (videoEl.paused || videoEl.ended) {
      videoEl.play().catch(function () {});
    } else {
      videoEl.pause();
    }
  }

  // --- Esportazione Finale --------------------------------------------------

  function openExportModalWorking(project) {
    byId("export-modal").classList.remove("hidden");
    byId("export-working").classList.remove("hidden");
    byId("export-done").classList.add("hidden");
    byId("export-error").classList.add("hidden");
    byId("export-status-text").textContent =
      (project && project.status_message) || "Il server sta creando il video finale...";
    var pct = (project && project.progress) || 2;
    byId("export-progress-bar").style.width = Math.max(3, pct) + "%";
    byId("export-progress-pct").textContent = pct + "%";
  }

  function startExportFlow() {
    if (!state.project) {
      return;
    }
    byId("video-player").pause();
    byId("btn-export").disabled = true;

    flushSave()
      .then(function () {
        return VD.api.startExport(state.project.id);
      })
      .then(function (project) {
        state.project = project;
        openExportModalWorking(project);
        scheduleExportPoll(project.id);
      })
      .catch(function (err) {
        byId("btn-export").disabled = false;
        byId("export-modal").classList.remove("hidden");
        byId("export-working").classList.add("hidden");
        byId("export-done").classList.add("hidden");
        byId("export-error").classList.remove("hidden");
        byId("export-error-text").textContent =
          err.message || "Impossibile avviare l'esportazione.";
      });
  }

  function scheduleExportPoll(projectId) {
    stopPolling();
    state.pollTimer = setTimeout(function () {
      VD.api
        .getProject(projectId)
        .then(function (project) {
          if (!state.project || state.project.id !== projectId) {
            return;
          }
          state.project = project;
          if (project.status === "exporting") {
            openExportModalWorking(project);
            scheduleExportPoll(projectId);
            return;
          }
          byId("btn-export").disabled = false;
          updateDownloadButton();

          if (project.error_message) {
            byId("export-working").classList.add("hidden");
            byId("export-done").classList.add("hidden");
            byId("export-error").classList.remove("hidden");
            byId("export-error-text").textContent = project.error_message;
          } else {
            byId("export-working").classList.add("hidden");
            byId("export-error").classList.add("hidden");
            byId("export-done").classList.remove("hidden");
            byId("btn-modal-download").href =
              "/api/projects/" + encodeURIComponent(project.id) + "/export/download";
          }
        })
        .catch(function () {
          scheduleExportPoll(projectId);
        });
    }, 650);
  }

  // --- Collegamento eventi --------------------------------------------------

  function bindEvents() {
    var dropzone = byId("dropzone");
    var fileInput = byId("file-input");
    var btnChoose = byId("btn-choose-file");

    btnChoose.addEventListener("click", function (e) {
      e.stopPropagation();
      fileInput.click();
    });

    dropzone.addEventListener("click", function () {
      fileInput.click();
    });

    dropzone.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        fileInput.click();
      }
    });

    fileInput.addEventListener("change", function () {
      if (fileInput.files && fileInput.files[0]) {
        handleFileSelected(fileInput.files[0]);
      }
    });

    dropzone.addEventListener("dragover", function (e) {
      e.preventDefault();
      dropzone.classList.add("drag-over");
    });

    dropzone.addEventListener("dragleave", function () {
      dropzone.classList.remove("drag-over");
    });

    dropzone.addEventListener("drop", function (e) {
      e.preventDefault();
      dropzone.classList.remove("drag-over");
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {
        handleFileSelected(e.dataTransfer.files[0]);
      }
    });

    // Navigazione & Logout
    byId("btn-back-home").addEventListener("click", function () {
      flushSave().then(showHomeView);
    });

    function doLogout() {
      VD.api.logout().then(function () {
        window.location.href = "/login";
      });
    }
    byId("btn-logout-home").addEventListener("click", doLogout);
    byId("btn-logout-editor").addEventListener("click", doLogout);

    // Titolo progetto
    byId("project-name-input").addEventListener("input", function (e) {
      if (!state.project) return;
      state.project.name = e.target.value;
      scheduleSave(false);
    });

    // Player video
    var videoEl = byId("video-player");
    var playBtn = byId("btn-play-pause");

    playBtn.addEventListener("click", togglePlayPause);
    videoEl.addEventListener("click", togglePlayPause);

    videoEl.addEventListener("play", function () {
      playBtn.textContent = "❚❚ Pausa";
      startPlaybackLoop();
    });

    videoEl.addEventListener("pause", function () {
      playBtn.textContent = "▶ Riproduci";
      stopPlaybackLoop();
      updateTimeReadout();
      stageCtrl.updateVisibility(videoEl.currentTime || 0);
    });

    videoEl.addEventListener("ended", function () {
      playBtn.textContent = "▶ Riproduci";
      stopPlaybackLoop();
      updateTimeReadout();
      stageCtrl.updateVisibility(videoEl.currentTime || 0);
    });

    videoEl.addEventListener("loadedmetadata", function () {
      var dur = getVideoDuration();
      byId("seek-slider").max = dur.toFixed(2);
      timelineCtrl.setDuration(dur);
      stageCtrl.syncLayerRect();
      stageCtrl.updateVisibility(videoEl.currentTime || 0);
      updateTimeReadout();
    });

    videoEl.addEventListener("seeked", function () {
      updateTimeReadout();
      stageCtrl.updateVisibility(videoEl.currentTime || 0);
    });

    byId("seek-slider").addEventListener("input", function (e) {
      seekTo(parseFloat(e.target.value) || 0);
    });

    byId("btn-step-back").addEventListener("click", function () {
      seekTo((videoEl.currentTime || 0) - 1);
    });

    byId("btn-step-fwd").addEventListener("click", function () {
      seekTo((videoEl.currentTime || 0) + 1);
    });

    // Gestione testi
    byId("btn-add-text").addEventListener("click", addNewOverlay);
    byId("btn-duplicate-overlay").addEventListener("click", duplicateSelectedOverlay);
    byId("btn-delete-overlay").addEventListener("click", deleteSelectedOverlay);

    byId("input-text").addEventListener("input", function (e) {
      var ov = getSelectedOverlay();
      if (!ov) return;
      ov.text = e.target.value;
      stageCtrl.updateSingleOverlay(ov);
      renderOverlayList();
      timelineCtrl.setData(state.project.overlays, state.selectedOverlayId);
      scheduleSave(false);
    });

    // Tempistiche facili
    byId("btn-set-start-now").addEventListener("click", function () {
      var ov = getSelectedOverlay();
      if (!ov) return;
      var t = Number((videoEl.currentTime || 0).toFixed(2));
      var dur = getVideoDuration();
      ov.start_time = Math.min(t, Math.max(0, dur - 0.25));
      if (ov.end_time <= ov.start_time + 0.2) {
        ov.end_time = Number(Math.min(dur, ov.start_time + 3.0).toFixed(2));
      }
      renderAllEditorUI();
      scheduleSave(false);
    });

    byId("btn-set-end-now").addEventListener("click", function () {
      var ov = getSelectedOverlay();
      if (!ov) return;
      var t = Number((videoEl.currentTime || 0).toFixed(2));
      if (t <= ov.start_time + 0.2) {
        ov.start_time = Number(Math.max(0, t - 2.0).toFixed(2));
      }
      ov.end_time = Math.max(ov.start_time + 0.25, t);
      renderAllEditorUI();
      scheduleSave(false);
    });

    byId("btn-set-full").addEventListener("click", function () {
      var ov = getSelectedOverlay();
      if (!ov) return;
      ov.start_time = 0;
      ov.end_time = Number(getVideoDuration().toFixed(2));
      renderAllEditorUI();
      scheduleSave(false);
    });

    byId("input-start-time").addEventListener("change", function (e) {
      var ov = getSelectedOverlay();
      if (!ov) return;
      var parsed = parseTimeInput(e.target.value);
      var dur = getVideoDuration();
      if (parsed !== null) {
        ov.start_time = Number(Math.max(0, Math.min(dur - 0.2, parsed)).toFixed(2));
        if (ov.end_time <= ov.start_time + 0.2) {
          ov.end_time = Number(Math.min(dur, ov.start_time + 1.0).toFixed(2));
        }
        renderAllEditorUI();
        scheduleSave(false);
      } else {
        e.target.value = formatTimePrecise(ov.start_time);
      }
    });

    byId("input-end-time").addEventListener("change", function (e) {
      var ov = getSelectedOverlay();
      if (!ov) return;
      var parsed = parseTimeInput(e.target.value);
      var dur = getVideoDuration();
      if (parsed !== null) {
        ov.end_time = Number(Math.max(ov.start_time + 0.2, Math.min(dur, parsed)).toFixed(2));
        renderAllEditorUI();
        scheduleSave(false);
      } else {
        e.target.value = formatTimePrecise(ov.end_time);
      }
    });

    // Aspetto
    byId("select-font").addEventListener("change", function (e) {
      var ov = getSelectedOverlay();
      if (!ov) return;
      ov.font_id = e.target.value;
      stageCtrl.updateSingleOverlay(ov);
      scheduleSave(false);
    });

    function applyFontSizePt(rawPt, syncNumberInput) {
      var ov = getSelectedOverlay();
      if (!ov) return;
      var parsed = parseInt(rawPt, 10);
      if (isNaN(parsed)) return;
      var clamped = Math.max(12, Math.min(200, parsed));
      ov.font_size = ptToFontSize(clamped);
      byId("input-font-size").value = String(clamped);
      if (syncNumberInput !== false) {
        byId("input-font-size-pt").value = String(clamped);
      }
      stageCtrl.updateSingleOverlay(ov);
      scheduleSave(false);
    }

    byId("input-font-size").addEventListener("input", function (e) {
      applyFontSizePt(e.target.value, true);
    });

    byId("input-font-size-pt").addEventListener("input", function (e) {
      var parsed = parseInt(e.target.value, 10);
      if (!isNaN(parsed) && parsed >= 12 && parsed <= 200) {
        applyFontSizePt(parsed, false);
      }
    });

    byId("input-font-size-pt").addEventListener("change", function (e) {
      var ov = getSelectedOverlay();
      if (!ov) return;
      var parsed = parseInt(e.target.value, 10);
      if (isNaN(parsed)) {
        e.target.value = String(fontSizeToPt(ov.font_size));
        return;
      }
      applyFontSizePt(parsed, true);
    });

    byId("btn-font-dec").addEventListener("click", function () {
      var ov = getSelectedOverlay();
      if (!ov) return;
      applyFontSizePt(fontSizeToPt(ov.font_size) - 2, true);
    });

    byId("btn-font-inc").addEventListener("click", function () {
      var ov = getSelectedOverlay();
      if (!ov) return;
      applyFontSizePt(fontSizeToPt(ov.font_size) + 2, true);
    });

    byId("select-font-size-preset").addEventListener("change", function (e) {
      if (e.target.value) {
        applyFontSizePt(e.target.value, true);
        e.target.value = "";
      }
    });

    // Logo pre-impostato (logo.png)
    byId("input-logo-enabled").addEventListener("change", function (e) {
      var logo = ensureProjectLogo();
      if (!logo) return;
      logo.enabled = Boolean(e.target.checked);
      renderLogoPanel();
      stageCtrl.setLogo(logo, true);
      scheduleSave(false);
    });

    byId("input-logo-size").addEventListener("input", function (e) {
      var logo = ensureProjectLogo();
      if (!logo) return;
      var pct = Math.max(4, Math.min(70, parseInt(e.target.value, 10) || 16));
      logo.size = Number((pct / 100).toFixed(3));
      byId("logo-size-value").textContent = pct + "%";
      stageCtrl.setLogo(logo, false);
      scheduleSave(false);
    });

    var cornerBtns = document.querySelectorAll("[data-logo-pos]");
    for (var c = 0; c < cornerBtns.length; c++) {
      cornerBtns[c].addEventListener("click", function () {
        var logo = ensureProjectLogo();
        if (!logo) return;
        var pos = this.getAttribute("data-logo-pos");
        var videoEl = byId("video-player");
        var vidW = (state.project && state.project.video && state.project.video.width) || videoEl.videoWidth || 16;
        var vidH = (state.project && state.project.video && state.project.video.height) || videoEl.videoHeight || 9;
        var vidRatio = vidW / Math.max(1, vidH);
        var logoRatio = (state.logoInfo && state.logoInfo.aspect_ratio) || 1;
        var halfH = (Number(logo.size) || 0.16) / 2;
        var halfW = ((Number(logo.size) || 0.16) * logoRatio) / (2 * vidRatio);
        var margin = 0.04;
        var leftX = Number(Math.min(0.45, Math.max(0.08, halfW + margin)).toFixed(4));
        var rightX = Number((1 - leftX).toFixed(4));
        var topY = Number(Math.min(0.45, Math.max(0.08, halfH + margin)).toFixed(4));
        var bottomY = Number((1 - topY).toFixed(4));

        if (pos === "tl") {
          logo.x = leftX;
          logo.y = topY;
        } else if (pos === "tr") {
          logo.x = rightX;
          logo.y = topY;
        } else if (pos === "bl") {
          logo.x = leftX;
          logo.y = bottomY;
        } else if (pos === "br") {
          logo.x = rightX;
          logo.y = bottomY;
        } else {
          logo.x = 0.5;
          logo.y = 0.5;
        }
        stageCtrl.setLogo(logo, false);
        scheduleSave(false);
      });
    }

    var glowBtns = document.querySelectorAll("[data-logo-glow]");
    for (var g = 0; g < glowBtns.length; g++) {
      glowBtns[g].addEventListener("click", function () {
        var logo = ensureProjectLogo();
        if (!logo) return;
        logo.glow_color = this.getAttribute("data-logo-glow");
        renderLogoPanel();
        stageCtrl.setLogo(logo, true);
        scheduleSave(false);
      });
    }

    byId("input-logo-spread").addEventListener("input", function (e) {
      var logo = ensureProjectLogo();
      if (!logo) return;
      var pct = Math.max(0, Math.min(100, parseInt(e.target.value, 10) || 0));
      logo.glow_spread = Number((pct / 100).toFixed(2));
      byId("logo-spread-value").textContent = pct + "%";
      stageCtrl.setLogo(logo, false);
      scheduleSave(false);
    });

    byId("input-logo-softness").addEventListener("input", function (e) {
      var logo = ensureProjectLogo();
      if (!logo) return;
      var pct = Math.max(0, Math.min(100, parseInt(e.target.value, 10) || 0));
      logo.glow_softness = Number((pct / 100).toFixed(2));
      byId("logo-softness-value").textContent = pct + "%";
      stageCtrl.setLogo(logo, false);
      scheduleSave(false);
    });

    byId("input-text-color").addEventListener("input", function (e) {
      var ov = getSelectedOverlay();
      if (!ov) return;
      ov.color = e.target.value.toUpperCase();
      highlightSwatch("text-color-swatches", ov.color);
      stageCtrl.updateSingleOverlay(ov);
      scheduleSave(false);
    });

    byId("input-bg-color").addEventListener("input", function (e) {
      var ov = getSelectedOverlay();
      if (!ov) return;
      ov.bg_color = e.target.value.toUpperCase();
      highlightSwatch("bg-color-swatches", ov.bg_color);
      stageCtrl.updateSingleOverlay(ov);
      scheduleSave(false);
    });

    var segBtns = document.querySelectorAll("[data-bg-style]");
    for (var i = 0; i < segBtns.length; i++) {
      segBtns[i].addEventListener("click", function () {
        var ov = getSelectedOverlay();
        if (!ov) return;
        ov.bg_style = this.getAttribute("data-bg-style");
        renderInspector();
        stageCtrl.updateSingleOverlay(ov);
        scheduleSave(false);
      });
    }

    byId("input-fade").addEventListener("change", function (e) {
      var ov = getSelectedOverlay();
      if (!ov) return;
      ov.fade = Boolean(e.target.checked);
      stageCtrl.updateVisibility(videoEl.currentTime || 0);
      scheduleSave(false);
    });

    byId("btn-center-overlay").addEventListener("click", function () {
      var ov = getSelectedOverlay();
      if (!ov) return;
      ov.x = 0.5;
      ov.y = 0.5;
      stageCtrl.updateSingleOverlay(ov);
      scheduleSave(false);
    });

    // Export
    byId("btn-export").addEventListener("click", startExportFlow);
    byId("btn-modal-close-done").addEventListener("click", function () {
      byId("export-modal").classList.add("hidden");
    });
    byId("btn-modal-close-error").addEventListener("click", function () {
      byId("export-modal").classList.add("hidden");
    });

    // Barra spaziatrice per Play/Pausa fuori dai campi di testo
    document.addEventListener("keydown", function (e) {
      if (!state.project || byId("editor-view").classList.contains("hidden")) {
        return;
      }
      var tag = (e.target && e.target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") {
        return;
      }
      if (e.code === "Space" || e.key === " ") {
        e.preventDefault();
        togglePlayPause();
      }
    });
  }

  // --- Bootstrap ------------------------------------------------------------

  function init() {
    stageCtrl = new VD.StageController({
      stageEl: byId("video-stage"),
      videoEl: byId("video-player"),
      layerEl: byId("overlay-layer"),
      logoContainerEl: byId("logo-container"),
      containerEl: byId("overlays-container"),
      guideV: byId("guide-v"),
      guideH: byId("guide-h"),
      getFontFamily: function (fontId) {
        var spec = state.fontMap[fontId];
        return spec ? "'" + spec.css_family + "', sans-serif" : "sans-serif";
      },
      onSelect: function (id) {
        selectOverlay(id, false);
      },
      onPositionChange: function () {
        scheduleSave(false);
      },
      onLogoChange: function (logo, commit) {
        var sizePct = Math.round((Number(logo.size) || 0.16) * 100);
        byId("input-logo-size").value = String(sizePct);
        byId("logo-size-value").textContent = sizePct + "%";
        if (commit) {
          scheduleSave(false);
        }
      }
    });

    timelineCtrl = new VD.TimelineController({
      containerEl: byId("timeline-container"),
      rulerEl: byId("timeline-ruler"),
      tracksEl: byId("timeline-tracks"),
      playheadEl: byId("timeline-playhead"),
      onSeek: function (sec) {
        seekTo(sec);
      },
      onSelect: function (id, jump) {
        selectOverlay(id, jump);
      },
      onTimingChange: function (ov, commit) {
        if (state.selectedOverlayId === ov.id) {
          byId("input-start-time").value = formatTimePrecise(ov.start_time);
          byId("input-end-time").value = formatTimePrecise(ov.end_time);
        }
        stageCtrl.updateVisibility(byId("video-player").currentTime || 0);
        if (commit) {
          renderOverlayList();
          scheduleSave(false);
        }
      }
    });

    buildSwatches("text-color-swatches", TEXT_SWATCHES, function (hex) {
      var ov = getSelectedOverlay();
      if (!ov) return;
      ov.color = hex;
      byId("input-text-color").value = hex;
      highlightSwatch("text-color-swatches", hex);
      stageCtrl.updateSingleOverlay(ov);
      scheduleSave(false);
    });

    buildSwatches("bg-color-swatches", BG_SWATCHES, function (hex) {
      var ov = getSelectedOverlay();
      if (!ov) return;
      ov.bg_color = hex;
      byId("input-bg-color").value = hex;
      highlightSwatch("bg-color-swatches", hex);
      stageCtrl.updateSingleOverlay(ov);
      scheduleSave(false);
    });

    bindEvents();

    Promise.all([VD.api.getHealth(), VD.api.getFonts(), VD.api.getLogoInfo()])
      .then(function (results) {
        state.health = results[0];
        injectFonts(results[1].fonts || []);
        state.logoInfo = results[2] || { available: false, aspect_ratio: 1, version_tag: "" };
        stageCtrl.setLogoInfo(state.logoInfo);
        renderLogoPanel();

        if (state.health.auth_enabled) {
          byId("btn-logout-home").classList.remove("hidden");
          byId("btn-logout-editor").classList.remove("hidden");
        }
        if (state.health.retention_days > 0) {
          byId("retention-badge").textContent =
            "Conservati automaticamente per " + state.health.retention_days + " giorni";
        } else {
          byId("retention-badge").textContent = "Conservazione permanente sul server";
        }

        var match = (window.location.hash || "").match(/project=([a-f0-9]+)/);
        if (match && match[1]) {
          openProject(match[1]);
        } else {
          showHomeView();
        }
      })
      .catch(function (err) {
        showHomeError(err.message || "Impossibile inizializzare l'applicazione.");
      });
  }

  document.addEventListener("DOMContentLoaded", init);
})(window);
