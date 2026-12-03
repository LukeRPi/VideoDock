/* Anteprima video + logo trascinabile/ridimensionabile + overlay testi WYSIWYG */
(function (global) {
  "use strict";

  var VD = (global.VideoDock = global.VideoDock || {});

  var PREVIEW_LOGO_CORE_H = 220;

  function hexToRgbTuple(hex) {
    var clean = (hex || "#000000").replace("#", "");
    if (clean.length !== 6) {
      return [0, 0, 0];
    }
    return [
      parseInt(clean.slice(0, 2), 16) || 0,
      parseInt(clean.slice(2, 4), 16) || 0,
      parseInt(clean.slice(4, 6), 16) || 0
    ];
  }

  function buildOutlineShadow(px, color) {
    var d = Math.max(1, Math.round(px));
    var diag = Math.max(1, Math.round(px * 0.72));
    var offsets = [
      [d, 0], [-d, 0], [0, d], [0, -d],
      [diag, diag], [-diag, diag], [diag, -diag], [-diag, -diag]
    ];
    return offsets
      .map(function (pt) {
        return pt[0] + "px " + pt[1] + "px 0 " + color;
      })
      .join(", ");
  }

  function computeOverlayOpacity(ov, currentTime) {
    if (currentTime < ov.start_time || currentTime > ov.end_time) {
      return 0;
    }
    if (!ov.fade) {
      return 1;
    }
    var dur = ov.end_time - ov.start_time;
    if (dur < 0.16) {
      return 1;
    }
    var fadeDur = Math.min(0.35, dur / 2.2);
    var elapsed = currentTime - ov.start_time;
    var remaining = ov.end_time - currentTime;
    if (elapsed < fadeDur) {
      return Math.max(0, Math.min(1, elapsed / fadeDur));
    }
    if (remaining < fadeDur) {
      return Math.max(0, Math.min(1, remaining / fadeDur));
    }
    return 1;
  }

  /**
   * Calcola il fattore di scala del PNG anteprima (che include il padding simmetrico dell'alone)
   * rispetto alle dimensioni core del logo — formula identica a renderer.py.
   */
  function computeLogoCanvasScale(aspectRatio, logo) {
    var color = (logo && logo.glow_color) || "none";
    var spread = Math.max(0, Math.min(1, Number((logo && logo.glow_spread) || 0)));
    var softness = Math.max(0, Math.min(1, Number((logo && logo.glow_softness) || 0)));
    if (color === "none" || (spread <= 0.001 && softness <= 0.001)) {
      return { sx: 1, sy: 1 };
    }
    // Stessa quantizzazione a passi del 2% dell'endpoint /api/logo/preview
    var qSpread = (Math.round((spread * 100) / 2) * 2) / 100;
    var qSoftness = (Math.round((softness * 100) / 2) * 2) / 100;
    var coreH = PREVIEW_LOGO_CORE_H;
    var coreW = Math.max(16, Math.round(coreH * (aspectRatio || 1)));
    var spreadPx = Math.round(qSpread * coreH * 0.28);
    var blurPx = qSoftness * coreH * 0.30;
    var padPx = spreadPx + Math.ceil(blurPx * 2.6) + Math.max(4, Math.round(coreH * 0.02));
    return {
      sx: (coreW + padPx * 2) / coreW,
      sy: (coreH + padPx * 2) / coreH
    };
  }

  function StageController(opts) {
    this.stageEl = opts.stageEl;
    this.videoEl = opts.videoEl;
    this.layerEl = opts.layerEl;
    this.logoContainerEl = opts.logoContainerEl;
    this.containerEl = opts.containerEl;
    this.guideV = opts.guideV;
    this.guideH = opts.guideH;
    this.onSelect = opts.onSelect;
    this.onPositionChange = opts.onPositionChange;
    this.onLogoChange = opts.onLogoChange;
    this.getFontFamily = opts.getFontFamily;

    this.overlays = [];
    this.selectedId = null;
    this.logo = null;
    this.logoInfo = { available: false, aspect_ratio: 1, version_tag: "" };
    this.logoEl = null;
    this.logoImgEl = null;
    this.logoPreviewTimer = null;
    this.lastLogoSrc = "";

    this.boxWidth = 0;
    this.boxHeight = 0;
    this.domMap = {};
    this.dragging = null;

    var self = this;
    this._onMouseMove = function (e) {
      self._handleDragMove(e);
    };
    this._onMouseUp = function () {
      self._handleDragEnd();
    };
    this._onResize = function () {
      self.syncLayerRect();
    };

    window.addEventListener("resize", this._onResize);
    this.videoEl.addEventListener("loadedmetadata", this._onResize);
    if (typeof ResizeObserver === "function") {
      this._ro = new ResizeObserver(this._onResize);
      this._ro.observe(this.stageEl);
    }
  }

  StageController.prototype.setLogoInfo = function (info) {
    this.logoInfo = info || { available: false, aspect_ratio: 1, version_tag: "" };
    this.renderLogo(true);
  };

  StageController.prototype.setLogo = function (logo, immediatePreview) {
    this.logo = logo || null;
    this.renderLogo(Boolean(immediatePreview));
  };

  StageController.prototype.syncLayerRect = function () {
    var stageW = this.stageEl.clientWidth;
    var stageH = this.stageEl.clientHeight;
    var vidW = this.videoEl.videoWidth || 16;
    var vidH = this.videoEl.videoHeight || 9;

    if (!stageW || !stageH || !vidW || !vidH) {
      return;
    }

    var stageRatio = stageW / stageH;
    var videoRatio = vidW / vidH;
    var renderW, renderH, offsetX, offsetY;

    if (videoRatio > stageRatio) {
      renderW = stageW;
      renderH = stageW / videoRatio;
      offsetX = 0;
      offsetY = (stageH - renderH) / 2;
    } else {
      renderH = stageH;
      renderW = stageH * videoRatio;
      offsetY = 0;
      offsetX = (stageW - renderW) / 2;
    }

    this.boxWidth = renderW;
    this.boxHeight = renderH;

    this.layerEl.style.left = Math.round(offsetX) + "px";
    this.layerEl.style.top = Math.round(offsetY) + "px";
    this.layerEl.style.width = Math.round(renderW) + "px";
    this.layerEl.style.height = Math.round(renderH) + "px";

    this._applyAllStyles();
    this._applyLogoLayout();
  };

  StageController.prototype.setData = function (overlays, selectedId) {
    this.overlays = overlays || [];
    this.selectedId = selectedId || null;
    this._rebuildDom();
    this.updateVisibility(this.videoEl.currentTime || 0);
  };

  StageController.prototype.setSelected = function (selectedId) {
    this.selectedId = selectedId || null;
    for (var id in this.domMap) {
      if (Object.prototype.hasOwnProperty.call(this.domMap, id)) {
        this.domMap[id].classList.toggle("selected", id === this.selectedId);
      }
    }
  };

  // --- Logo rendering & interaction (z-index 6, sotto ai testi) -------------

  StageController.prototype.renderLogo = function (immediatePreview) {
    if (!this.logoContainerEl) {
      return;
    }
    var visible = Boolean(this.logoInfo && this.logoInfo.available && this.logo && this.logo.enabled);
    if (!visible) {
      if (this.logoEl) {
        this.logoEl.classList.add("hidden");
      }
      return;
    }

    if (!this.logoEl) {
      var self = this;
      var wrap = document.createElement("div");
      wrap.className = "stage-logo-item";

      var img = document.createElement("img");
      img.className = "stage-logo-img";
      img.alt = "Logo";
      img.draggable = false;

      var resizeHandle = document.createElement("div");
      resizeHandle.className = "stage-logo-resize";
      resizeHandle.title = "Trascina per ridimensionare il logo";

      wrap.appendChild(img);
      wrap.appendChild(resizeHandle);

      wrap.addEventListener("mousedown", function (e) {
        if (e.button !== 0) {
          return;
        }
        e.preventDefault();
        e.stopPropagation();
        self._startLogoDrag("move", e.clientX, e.clientY);
      });

      resizeHandle.addEventListener("mousedown", function (e) {
        if (e.button !== 0) {
          return;
        }
        e.preventDefault();
        e.stopPropagation();
        self._startLogoDrag("resize", e.clientX, e.clientY);
      });

      this.logoContainerEl.appendChild(wrap);
      this.logoEl = wrap;
      this.logoImgEl = img;
    }

    this.logoEl.classList.remove("hidden");
    this._applyLogoLayout();
    this._scheduleLogoPreviewImage(immediatePreview);
  };

  StageController.prototype._applyLogoLayout = function () {
    if (!this.logoEl || !this.logo || !this.logo.enabled || !this.logoInfo.available) {
      return;
    }
    var h = this.boxHeight || 360;
    var ratio = this.logoInfo.aspect_ratio || 1;
    var coreH = Math.max(16, Math.round(this.logo.size * h));
    var coreW = Math.max(16, Math.round(coreH * ratio));

    this.logoEl.style.left = (this.logo.x * 100).toFixed(3) + "%";
    this.logoEl.style.top = (this.logo.y * 100).toFixed(3) + "%";
    this.logoEl.style.width = coreW + "px";
    this.logoEl.style.height = coreH + "px";

    if (this.logoImgEl) {
      var scale = computeLogoCanvasScale(ratio, this.logo);
      this.logoImgEl.style.width = (scale.sx * 100).toFixed(2) + "%";
      this.logoImgEl.style.height = (scale.sy * 100).toFixed(2) + "%";
    }
  };

  StageController.prototype._scheduleLogoPreviewImage = function (immediate) {
    if (!this.logoImgEl || !this.logo || !this.logo.enabled || !this.logoInfo.available) {
      return;
    }
    var targetUrl = VD.api.getLogoPreviewUrl(this.logo, this.logoInfo.version_tag);
    if (targetUrl === this.lastLogoSrc) {
      return;
    }
    if (this.logoPreviewTimer) {
      clearTimeout(this.logoPreviewTimer);
      this.logoPreviewTimer = null;
    }
    var self = this;
    var applySrc = function () {
      self.lastLogoSrc = targetUrl;
      self.logoImgEl.src = targetUrl;
    };
    if (immediate || !this.lastLogoSrc) {
      applySrc();
    } else {
      this.logoPreviewTimer = setTimeout(applySrc, 120);
    }
  };

  StageController.prototype._startLogoDrag = function (mode, clientX, clientY) {
    if (!this.logo) {
      return;
    }
    document.body.classList.add("dragging-move");
    this.dragging = {
      kind: mode === "resize" ? "logo-resize" : "logo-move",
      logo: this.logo,
      startClientX: clientX,
      startClientY: clientY,
      origX: this.logo.x,
      origY: this.logo.y,
      origSize: this.logo.size
    };
    window.addEventListener("mousemove", this._onMouseMove);
    window.addEventListener("mouseup", this._onMouseUp);
  };

  // --- Text overlays --------------------------------------------------------

  StageController.prototype._rebuildDom = function () {
    this.containerEl.innerHTML = "";
    this.domMap = {};
    var self = this;

    for (var i = 0; i < this.overlays.length; i++) {
      (function (ov) {
        var el = document.createElement("div");
        el.className = "stage-text-item" + (ov.id === self.selectedId ? " selected" : "");
        el.setAttribute("data-id", ov.id);
        el.textContent = ov.text || "";

        el.addEventListener("mousedown", function (e) {
          if (e.button !== 0) {
            return;
          }
          e.preventDefault();
          e.stopPropagation();
          self._startDrag(ov, e.clientX, e.clientY);
        });

        self.containerEl.appendChild(el);
        self.domMap[ov.id] = el;
      })(this.overlays[i]);
    }

    this._applyAllStyles();
  };

  StageController.prototype._applyOverlayStyle = function (ov, el) {
    var h = this.boxHeight || 360;
    var fontPx = Math.max(8, Math.round(ov.font_size * h));

    el.textContent = ov.text || "";
    el.style.left = (ov.x * 100).toFixed(3) + "%";
    el.style.top = (ov.y * 100).toFixed(3) + "%";
    el.style.fontSize = fontPx + "px";
    el.style.fontFamily = this.getFontFamily(ov.font_id);
    el.style.color = ov.color;

    if (ov.bg_style === "box") {
      var rgb = hexToRgbTuple(ov.bg_color);
      var padX = Math.max(6, Math.round(fontPx * 0.42));
      var padY = Math.max(4, Math.round(fontPx * 0.24));
      var radius = Math.max(3, Math.round(fontPx * 0.20));
      el.style.backgroundColor = "rgba(" + rgb[0] + "," + rgb[1] + "," + rgb[2] + ",0.72)";
      el.style.padding = padY + "px " + padX + "px";
      el.style.borderRadius = radius + "px";
      el.style.textShadow = "none";
    } else if (ov.bg_style === "outline") {
      var strokePx = Math.max(2, Math.round(fontPx * 0.085));
      el.style.backgroundColor = "transparent";
      el.style.padding = "2px 4px";
      el.style.borderRadius = "0";
      el.style.textShadow = buildOutlineShadow(strokePx, ov.bg_color);
    } else {
      var sh = Math.max(1, Math.round(fontPx * 0.045));
      el.style.backgroundColor = "transparent";
      el.style.padding = "2px 4px";
      el.style.borderRadius = "0";
      el.style.textShadow = sh + "px " + sh + "px 0 rgba(0,0,0,0.58)";
    }

    if (ov.id === this.selectedId) {
      el.classList.add("selected");
    } else {
      el.classList.remove("selected");
    }
  };

  StageController.prototype._applyAllStyles = function () {
    for (var i = 0; i < this.overlays.length; i++) {
      var ov = this.overlays[i];
      var el = this.domMap[ov.id];
      if (el) {
        this._applyOverlayStyle(ov, el);
      }
    }
  };

  StageController.prototype.updateSingleOverlay = function (ov) {
    var el = this.domMap[ov.id];
    if (el) {
      this._applyOverlayStyle(ov, el);
      this.updateVisibility(this.videoEl.currentTime || 0);
    }
  };

  StageController.prototype.updateVisibility = function (currentTime) {
    var isPaused = this.videoEl.paused || this.videoEl.ended;
    for (var i = 0; i < this.overlays.length; i++) {
      var ov = this.overlays[i];
      var el = this.domMap[ov.id];
      if (!el) {
        continue;
      }
      var hasText = (ov.text || "").trim().length > 0;
      var inRange = currentTime >= ov.start_time && currentTime <= ov.end_time;
      var opacity = 0;
      if (hasText && inRange) {
        // Quando il video è in pausa mostra sempre il testo ben visibile (anche al secondo esatto di inizio con dissolvenza attiva)
        opacity = isPaused ? 1 : computeOverlayOpacity(ov, currentTime);
      }
      if (opacity <= 0.005) {
        if (el.style.display !== "none") {
          el.style.display = "none";
        }
      } else {
        if (el.style.display === "none") {
          el.style.display = "";
        }
        var opStr = opacity >= 0.995 ? "1" : opacity.toFixed(2);
        if (el.style.opacity !== opStr) {
          el.style.opacity = opStr;
        }
      }
    }
  };

  StageController.prototype._startDrag = function (ov, startClientX, startClientY) {
    if (typeof this.onSelect === "function") {
      this.onSelect(ov.id, false);
    }
    document.body.classList.add("dragging-move");
    this.dragging = {
      kind: "text",
      ov: ov,
      startClientX: startClientX,
      startClientY: startClientY,
      origX: ov.x,
      origY: ov.y
    };
    window.addEventListener("mousemove", this._onMouseMove);
    window.addEventListener("mouseup", this._onMouseUp);
  };

  StageController.prototype._handleDragMove = function (e) {
    if (!this.dragging || !this.boxWidth || !this.boxHeight) {
      return;
    }

    if (this.dragging.kind === "logo-resize") {
      var dySize = ((e.clientY - this.dragging.startClientY) * 2) / this.boxHeight;
      var dxSize =
        ((e.clientX - this.dragging.startClientX) * 2) /
        (this.boxHeight * (this.logoInfo.aspect_ratio || 1));
      var delta = Math.abs(dySize) >= Math.abs(dxSize) ? dySize : dxSize;
      var nextSize = Math.max(0.04, Math.min(0.70, this.dragging.origSize + delta));
      this.dragging.logo.size = Number(nextSize.toFixed(3));
      this._applyLogoLayout();
      if (typeof this.onLogoChange === "function") {
        this.onLogoChange(this.dragging.logo, false);
      }
      return;
    }

    var dx = (e.clientX - this.dragging.startClientX) / this.boxWidth;
    var dy = (e.clientY - this.dragging.startClientY) / this.boxHeight;

    var nx = Math.max(0.04, Math.min(0.96, this.dragging.origX + dx));
    var ny = Math.max(0.05, Math.min(0.95, this.dragging.origY + dy));

    // Guida magnetica al centro (orizzontale e verticale)
    var snapV = Math.abs(nx - 0.5) < 0.025;
    var snapH = Math.abs(ny - 0.5) < 0.025;
    if (snapV) {
      nx = 0.5;
    }
    if (snapH) {
      ny = 0.5;
    }

    this.guideV.classList.toggle("hidden", !snapV);
    this.guideH.classList.toggle("hidden", !snapH);

    if (this.dragging.kind === "logo-move") {
      this.dragging.logo.x = Number(nx.toFixed(4));
      this.dragging.logo.y = Number(ny.toFixed(4));
      this._applyLogoLayout();
      if (typeof this.onLogoChange === "function") {
        this.onLogoChange(this.dragging.logo, false);
      }
      return;
    }

    this.dragging.ov.x = Number(nx.toFixed(4));
    this.dragging.ov.y = Number(ny.toFixed(4));

    var el = this.domMap[this.dragging.ov.id];
    if (el) {
      el.style.left = (this.dragging.ov.x * 100).toFixed(3) + "%";
      el.style.top = (this.dragging.ov.y * 100).toFixed(3) + "%";
    }
  };

  StageController.prototype._handleDragEnd = function () {
    if (!this.dragging) {
      return;
    }
    var st = this.dragging;
    this.dragging = null;
    document.body.classList.remove("dragging-move");
    this.guideV.classList.add("hidden");
    this.guideH.classList.add("hidden");
    window.removeEventListener("mousemove", this._onMouseMove);
    window.removeEventListener("mouseup", this._onMouseUp);

    if (st.kind === "logo-move" || st.kind === "logo-resize") {
      if (typeof this.onLogoChange === "function") {
        this.onLogoChange(st.logo, true);
      }
    } else if (typeof this.onPositionChange === "function") {
      this.onPositionChange(st.ov);
    }
  };

  VD.StageController = StageController;
})(window);
