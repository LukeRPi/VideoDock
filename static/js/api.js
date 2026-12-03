/* Client HTTP leggero per VideoDock2 (compatibile Chrome 109 / Firefox 115 ESR) */
(function (global) {
  "use strict";

  var VD = (global.VideoDock = global.VideoDock || {});

  function parseError(res) {
    return res
      .json()
      .catch(function () {
        return { detail: "Errore di comunicazione con il server (" + res.status + ")." };
      })
      .then(function (data) {
        if (res.status === 401) {
          window.location.href = "/login";
        }
        var err = new Error(data.detail || "Si è verificato un errore.");
        err.status = res.status;
        throw err;
      });
  }

  function requestJson(url, options) {
    return fetch(url, options || {}).then(function (res) {
      if (!res.ok) {
        return parseError(res);
      }
      return res.json();
    });
  }

  VD.api = {
    getHealth: function () {
      return requestJson("/api/health");
    },

    getFonts: function () {
      return requestJson("/api/fonts");
    },

    getLogoInfo: function () {
      return requestJson("/api/logo/info");
    },

    getLogoPreviewUrl: function (logo, versionTag) {
      var color = (logo && logo.glow_color) || "none";
      var spread = logo ? Number(logo.glow_spread || 0).toFixed(2) : "0.25";
      var softness = logo ? Number(logo.glow_softness || 0).toFixed(2) : "0.40";
      var v = versionTag ? "&v=" + encodeURIComponent(versionTag) : "";
      return (
        "/api/logo/preview?glow_color=" +
        encodeURIComponent(color) +
        "&glow_spread=" +
        encodeURIComponent(spread) +
        "&glow_softness=" +
        encodeURIComponent(softness) +
        v
      );
    },

    listProjects: function () {
      return requestJson("/api/projects");
    },

    getProject: function (projectId) {
      return requestJson("/api/projects/" + encodeURIComponent(projectId));
    },

    updateProject: function (projectId, payload) {
      return requestJson("/api/projects/" + encodeURIComponent(projectId), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
    },

    deleteProject: function (projectId) {
      return requestJson("/api/projects/" + encodeURIComponent(projectId), {
        method: "DELETE"
      });
    },

    startExport: function (projectId) {
      return requestJson(
        "/api/projects/" + encodeURIComponent(projectId) + "/export",
        { method: "POST" }
      );
    },

    logout: function () {
      return requestJson("/api/auth/logout", { method: "POST" });
    },

    /**
     * Upload video con avanzamento reale via XMLHttpRequest (leggero su Win 8.1).
     */
    uploadVideo: function (file, onProgress) {
      return new Promise(function (resolve, reject) {
        var xhr = new XMLHttpRequest();
        xhr.open("POST", "/api/projects", true);

        xhr.upload.onprogress = function (evt) {
          if (evt.lengthComputable && typeof onProgress === "function") {
            var pct = Math.min(99, Math.round((evt.loaded / evt.total) * 100));
            onProgress(pct);
          }
        };

        xhr.onload = function () {
          if (xhr.status === 401) {
            window.location.href = "/login";
            return;
          }
          var data = null;
          try {
            data = JSON.parse(xhr.responseText || "{}");
          } catch (e) {
            data = {};
          }
          if (xhr.status >= 200 && xhr.status < 300) {
            if (typeof onProgress === "function") {
              onProgress(100);
            }
            resolve(data);
          } else {
            reject(new Error(data.detail || "Caricamento fallito (" + xhr.status + ")."));
          }
        };

        xhr.onerror = function () {
          reject(new Error("Connessione persa durante il caricamento del video."));
        };

        var form = new FormData();
        form.append("file", file);
        xhr.send(form);
      });
    }
  };
})(window);
