/* Barra visiva semplificata per gestire quando appaiono i testi (trascinamento fluido) */
(function (global) {
  "use strict";

  var VD = (global.VideoDock = global.VideoDock || {});

  function formatShortTime(sec) {
    var s = Math.max(0, Math.round(sec || 0));
    var m = Math.floor(s / 60);
    var r = s % 60;
    return m + ":" + (r < 10 ? "0" + r : r);
  }

  function formatPreciseTime(sec) {
    var total = Math.max(0, Number(sec) || 0);
    var mins = Math.floor(total / 60);
    var rem = total - mins * 60;
    var mm = mins < 10 ? "0" + mins : String(mins);
    var ss = rem < 10 ? "0" + rem.toFixed(1) : rem.toFixed(1);
    return mm + ":" + ss;
  }

  function TimelineController(opts) {
    this.containerEl = opts.containerEl;
    this.rulerEl = opts.rulerEl;
    this.tracksEl = opts.tracksEl;
    this.playheadEl = opts.playheadEl;
    this.onSeek = opts.onSeek;
    this.onSelect = opts.onSelect;
    this.onTimingChange = opts.onTimingChange;

    this.duration = 1;
    this.overlays = [];
    this.selectedId = null;
    this.barMap = {};
    this.dragState = null;

    // Tooltip flottante con l'orario preciso durante il trascinamento
    this.tooltipEl = document.createElement("div");
    this.tooltipEl.className = "timeline-drag-tooltip hidden";
    this.containerEl.appendChild(this.tooltipEl);

    var self = this;
    this.rulerEl.addEventListener("mousedown", function (e) {
      if (e.button !== 0) {
        return;
      }
      e.preventDefault();
      var rect = self.rulerEl.getBoundingClientRect();
      self._seekFromClientX(e.clientX, rect);
      var onMove = function (ev) {
        self._seekFromClientX(ev.clientX, rect);
      };
      var onUp = function () {
        window.removeEventListener("mousemove", onMove);
        window.removeEventListener("mouseup", onUp);
      };
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
    });

    this._onBarMouseMove = function (e) {
      self._handleBarMove(e);
    };
    this._onBarMouseUp = function () {
      self._handleBarUp();
    };
  }

  TimelineController.prototype._seekFromClientX = function (clientX, rect) {
    var r = rect || this.rulerEl.getBoundingClientRect();
    if (!r.width || this.duration <= 0) {
      return;
    }
    var ratio = Math.max(0, Math.min(1, (clientX - r.left) / r.width));
    var target = ratio * this.duration;
    this.setPlayhead(target);
    if (typeof this.onSeek === "function") {
      this.onSeek(target);
    }
  };

  TimelineController.prototype.setDuration = function (duration) {
    this.duration = Math.max(0.1, duration || 1);
    this._renderRuler();
    this._renderTracks();
  };

  TimelineController.prototype.setData = function (overlays, selectedId) {
    this.overlays = overlays || [];
    this.selectedId = selectedId || null;
    this._renderTracks();
  };

  TimelineController.prototype.setSelected = function (selectedId) {
    this.selectedId = selectedId || null;
    for (var id in this.barMap) {
      if (Object.prototype.hasOwnProperty.call(this.barMap, id)) {
        this.barMap[id].classList.toggle("selected", id === this.selectedId);
      }
    }
  };

  TimelineController.prototype.setPlayhead = function (currentTime) {
    var pct = Math.max(0, Math.min(100, ((currentTime || 0) / this.duration) * 100));
    this.playheadEl.style.left = pct.toFixed(2) + "%";
  };

  TimelineController.prototype._renderRuler = function () {
    this.rulerEl.innerHTML = "";
    var ticks = Math.min(5, Math.max(2, Math.round(this.duration)));
    for (var i = 0; i <= ticks; i++) {
      var ratio = i / ticks;
      var tick = document.createElement("span");
      tick.className = "timeline-tick";
      tick.textContent = formatShortTime(ratio * this.duration);
      var leftPct = ratio * 100;
      if (i === 0) {
        tick.style.left = "14px";
        tick.style.transform = "none";
      } else if (i === ticks) {
        tick.style.right = "6px";
        tick.style.left = "auto";
        tick.style.transform = "none";
      } else {
        tick.style.left = leftPct + "%";
      }
      this.rulerEl.appendChild(tick);
    }
  };

  TimelineController.prototype._applyBarRect = function (barEl, ov) {
    var leftPct = Math.max(0, Math.min(99, (ov.start_time / this.duration) * 100));
    var widthPct = Math.max(
      1.2,
      Math.min(100 - leftPct, ((ov.end_time - ov.start_time) / this.duration) * 100)
    );
    barEl.style.left = leftPct.toFixed(3) + "%";
    barEl.style.width = widthPct.toFixed(3) + "%";
  };

  TimelineController.prototype._renderTracks = function () {
    this.tracksEl.innerHTML = "";
    this.barMap = {};

    if (!this.overlays.length) {
      var empty = document.createElement("div");
      empty.className = "timeline-empty";
      empty.textContent = "I testi che aggiungi appariranno qui come barre facili da regolare.";
      this.tracksEl.appendChild(empty);
      return;
    }

    var self = this;
    for (var i = 0; i < this.overlays.length; i++) {
      (function (ov) {
        var row = document.createElement("div");
        row.className = "timeline-row";

        var bar = document.createElement("div");
        bar.className = "timeline-bar" + (ov.id === self.selectedId ? " selected" : "");
        self._applyBarRect(bar, ov);

        var label = document.createElement("span");
        label.className = "timeline-bar-label";
        var firstLine = (ov.text || "Testo").split("\n")[0].trim() || "Testo";
        label.textContent = firstLine;
        bar.appendChild(label);

        var handleLeft = document.createElement("div");
        handleLeft.className = "timeline-handle timeline-handle-left";
        handleLeft.title = "Trascina per cambiare l'inizio";

        var handleRight = document.createElement("div");
        handleRight.className = "timeline-handle timeline-handle-right";
        handleRight.title = "Trascina per cambiare la fine";

        bar.appendChild(handleLeft);
        bar.appendChild(handleRight);

        handleLeft.addEventListener("mousedown", function (e) {
          if (e.button !== 0) {
            return;
          }
          e.preventDefault();
          e.stopPropagation();
          self._startBarDrag(ov, "left", e.clientX);
        });

        handleRight.addEventListener("mousedown", function (e) {
          if (e.button !== 0) {
            return;
          }
          e.preventDefault();
          e.stopPropagation();
          self._startBarDrag(ov, "right", e.clientX);
        });

        bar.addEventListener("mousedown", function (e) {
          if (e.button !== 0) {
            return;
          }
          e.preventDefault();
          self._startBarDrag(ov, "move", e.clientX);
        });

        row.appendChild(bar);
        self.tracksEl.appendChild(row);
        self.barMap[ov.id] = bar;
      })(this.overlays[i]);
    }
  };

  TimelineController.prototype._startBarDrag = function (ov, mode, clientX) {
    // Aggiorna selezione SENZA ricostruire il DOM della timeline, così il trascinamento resta fluido
    if (ov.id !== this.selectedId && typeof this.onSelect === "function") {
      this.onSelect(ov.id, false);
    }

    var liveBar = this.barMap[ov.id];
    var trackRect = this.tracksEl.getBoundingClientRect();
    if (!liveBar || !trackRect.width) {
      return;
    }

    liveBar.classList.add("dragging");
    document.body.classList.add(mode === "move" ? "dragging-move" : "dragging-ew");

    this.dragState = {
      ov: ov,
      mode: mode,
      startClientX: clientX,
      trackWidth: trackRect.width,
      origStart: ov.start_time,
      origEnd: ov.end_time,
      barEl: liveBar,
      changed: false
    };

    window.addEventListener("mousemove", this._onBarMouseMove);
    window.addEventListener("mouseup", this._onBarMouseUp);
  };

  TimelineController.prototype._showDragTooltip = function (ov, mode) {
    var text =
      mode === "left"
        ? "Inizio: " + formatPreciseTime(ov.start_time)
        : mode === "right"
        ? "Fine: " + formatPreciseTime(ov.end_time)
        : formatPreciseTime(ov.start_time) + " – " + formatPreciseTime(ov.end_time);

    var anchorSec =
      mode === "left"
        ? ov.start_time
        : mode === "right"
        ? ov.end_time
        : (ov.start_time + ov.end_time) / 2;
    var pct = Math.max(8, Math.min(92, (anchorSec / this.duration) * 100));

    this.tooltipEl.textContent = text;
    this.tooltipEl.style.left = pct.toFixed(2) + "%";
    this.tooltipEl.classList.remove("hidden");
  };

  TimelineController.prototype._handleBarMove = function (e) {
    if (!this.dragState) {
      return;
    }
    var dxPx = e.clientX - this.dragState.startClientX;
    if (!this.dragState.changed && Math.abs(dxPx) < 2) {
      return;
    }

    var deltaSec = (dxPx / this.dragState.trackWidth) * this.duration;
    var minDur = Math.min(0.25, this.duration);
    var ov = this.dragState.ov;

    if (this.dragState.mode === "left") {
      var ns = Math.max(
        0,
        Math.min(this.dragState.origEnd - minDur, this.dragState.origStart + deltaSec)
      );
      ov.start_time = Number(ns.toFixed(2));
    } else if (this.dragState.mode === "right") {
      var ne = Math.max(
        this.dragState.origStart + minDur,
        Math.min(this.duration, this.dragState.origEnd + deltaSec)
      );
      ov.end_time = Number(ne.toFixed(2));
    } else {
      var span = this.dragState.origEnd - this.dragState.origStart;
      var shifted = Math.max(
        0,
        Math.min(this.duration - span, this.dragState.origStart + deltaSec)
      );
      ov.start_time = Number(shifted.toFixed(2));
      ov.end_time = Number((shifted + span).toFixed(2));
    }

    this.dragState.changed = true;
    this._applyBarRect(this.dragState.barEl, ov);
    this._showDragTooltip(ov, this.dragState.mode);

    if (typeof this.onTimingChange === "function") {
      this.onTimingChange(ov, false);
    }
  };

  TimelineController.prototype._handleBarUp = function () {
    if (!this.dragState) {
      return;
    }
    var st = this.dragState;
    this.dragState = null;

    if (st.barEl) {
      st.barEl.classList.remove("dragging");
    }
    document.body.classList.remove("dragging-move", "dragging-ew");
    this.tooltipEl.classList.add("hidden");

    window.removeEventListener("mousemove", this._onBarMouseMove);
    window.removeEventListener("mouseup", this._onBarMouseUp);

    if (st.changed) {
      if (typeof this.onTimingChange === "function") {
        this.onTimingChange(st.ov, true);
      }
    } else if (typeof this.onSelect === "function") {
      // Semplice clic senza trascinamento: porta il video sul testo se non è visibile
      this.onSelect(st.ov.id, true);
    }
  };

  VD.TimelineController = TimelineController;
})(window);
