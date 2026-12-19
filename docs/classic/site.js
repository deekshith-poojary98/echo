(function () {
  "use strict";

  var STORAGE_KEY = "echo-docs-theme";
  // Rebuild the base as an encoded same-origin path so a tampered data-base
  // attribute cannot inject a javascript: or protocol-relative URL.
  var BASE = (function () {
    var raw = document.documentElement.getAttribute("data-base") || "/";
    var segments = raw.split("/").filter(Boolean).map(encodeURIComponent);
    return segments.length ? "/" + segments.join("/") + "/" : "/";
  })();

  function systemTheme() {
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }

  function currentTheme() {
    return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    var btn = document.getElementById("theme-toggle");
    if (btn) {
      btn.setAttribute(
        "aria-label",
        theme === "dark" ? "Switch to light mode" : "Switch to dark mode"
      );
      btn.setAttribute("title", theme === "dark" ? "Light mode" : "Dark mode");
    }
  }

  function initTheme() {
    var stored = null;
    try {
      stored = localStorage.getItem(STORAGE_KEY);
    } catch (e) {}
    applyTheme(stored === "dark" || stored === "light" ? stored : systemTheme());

    var btn = document.getElementById("theme-toggle");
    if (btn) {
      btn.addEventListener("click", function () {
        var next = currentTheme() === "dark" ? "light" : "dark";
        applyTheme(next);
        try {
          localStorage.setItem(STORAGE_KEY, next);
        } catch (e) {}
      });
    }

    if (window.matchMedia) {
      window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function (event) {
        try {
          if (localStorage.getItem(STORAGE_KEY)) return;
        } catch (e) {}
        applyTheme(event.matches ? "dark" : "light");
      });
    }
  }

  function initSidebar() {
    var toggle = document.getElementById("menu-toggle");
    var sidebar = document.getElementById("site-sidebar");
    var backdrop = document.getElementById("sidebar-backdrop");
    if (!sidebar) return;

    function setDrawer(open) {
      document.body.classList.toggle("drawer-open", open);
      if (toggle) toggle.setAttribute("aria-expanded", open ? "true" : "false");
      if (backdrop) backdrop.hidden = !open;
    }

    if (toggle) {
      toggle.addEventListener("click", function () {
        setDrawer(!document.body.classList.contains("drawer-open"));
      });
    }
    if (backdrop) {
      backdrop.addEventListener("click", function () {
        setDrawer(false);
      });
    }
    sidebar.addEventListener("click", function (event) {
      if (event.target && event.target.closest("a") && window.innerWidth <= 860) {
        setDrawer(false);
      }
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && document.body.classList.contains("drawer-open")) {
        setDrawer(false);
      }
    });

    // Keep the active sidebar item visible on desktop when deep pages load.
    var active = sidebar.querySelector("a.active");
    if (active && window.innerWidth > 860 && typeof active.scrollIntoView === "function") {
      active.scrollIntoView({ block: "nearest" });
    }
  }

  function encodeBase64Url(text) {
    var bytes = new TextEncoder().encode(text);
    var binary = "";
    for (var i = 0; i < bytes.length; i++) {
      binary += String.fromCharCode(bytes[i]);
    }
    return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  function copyText(text, btn) {
    function markCopied() {
      var prev = btn.textContent;
      btn.textContent = "Copied";
      btn.classList.add("copied");
      setTimeout(function () {
        btn.textContent = prev;
        btn.classList.remove("copied");
      }, 1400);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(markCopied, function () {});
      return;
    }
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand("copy");
      markCopied();
    } catch (e) {}
    document.body.removeChild(ta);
  }

  function initCodeBlocks() {
    if (window.EchoHighlight) {
      var codeNodes = document.querySelectorAll(".content pre code");
      for (var i = 0; i < codeNodes.length; i++) {
        if (codeNodes[i].closest(".code-editor")) continue;
        window.EchoHighlight.highlightElement(codeNodes[i]);
      }
    }

    var pres = document.querySelectorAll(".content pre");
    for (var j = 0; j < pres.length; j++) {
      var pre = pres[j];
      if (pre.closest(".code-editor") || pre.classList.contains("output")) continue;
      var codeEl = pre.querySelector("code");
      if (!codeEl) continue;

      var rawCode = codeEl.textContent || "";
      var wrap = document.createElement("div");
      wrap.className = "code-block";
      pre.parentNode.insertBefore(wrap, pre);
      wrap.appendChild(pre);

      var actions = document.createElement("div");
      actions.className = "code-actions";

      var isEcho = /\blanguage-echo\b/.test(codeEl.className || "");
      var canRun = isEcho && !pre.hasAttribute("data-no-run") && rawCode.trim().length > 0;
      if (canRun) {
        var runLink = document.createElement("a");
        runLink.className = "code-btn run-btn";
        runLink.href = BASE + "playground.html?code=" + encodeBase64Url(rawCode);
        runLink.textContent = "Run ▶";
        runLink.title = "Open and run in Playground";
        actions.appendChild(runLink);
      }

      var copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "code-btn copy-btn";
      copyBtn.textContent = "Copy";
      copyBtn.setAttribute("aria-label", "Copy code");
      (function (txt, button) {
        button.addEventListener("click", function () {
          copyText(txt, button);
        });
      })(rawCode, copyBtn);
      actions.appendChild(copyBtn);

      wrap.appendChild(actions);
    }
  }

  function initSearch() {
    var modal = document.getElementById("search-modal");
    var input = document.getElementById("search-input");
    var list = document.getElementById("search-results");
    var openBtn = document.getElementById("search-open");
    if (!modal || !input || !list) return;

    var indexPromise = null;
    var entries = null;
    var activeIdx = 0;
    var currentMatches = [];

    function ensureIndex() {
      if (entries) return Promise.resolve(entries);
      if (!indexPromise) {
        indexPromise = fetch(BASE + "search-index.json")
          .then(function (res) {
            return res.ok ? res.json() : [];
          })
          .then(function (data) {
            entries = Array.isArray(data) ? data : [];
            return entries;
          })
          .catch(function () {
            entries = [];
            return entries;
          });
      }
      return indexPromise;
    }

    function scoreEntry(item, qLower, terms) {
      var t = (item.t || "").toLowerCase();
      var p = (item.p || "").toLowerCase();
      var k = (item.k || "").toLowerCase();
      var x = (item.x || "").toLowerCase();
      var s = (item.s || "").toLowerCase();
      var hay = t + " " + p + " " + k + " " + x + " " + s;
      for (var i = 0; i < terms.length; i++) {
        if (hay.indexOf(terms[i]) === -1) return 0;
      }
      var score = 10;
      var kWords = k.split(/\s+/);
      if (kWords.indexOf(qLower) !== -1) score += 1000;
      if (t === qLower) score += 700;
      else if (t.indexOf(qLower) === 0) score += 400;
      else if (t.indexOf(qLower) !== -1) score += 200;
      if (k.indexOf(qLower) !== -1) score += 250;
      if (p === t) score += 30;
      return score;
    }

    function escapeHtml(str) {
      return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function renderList() {
      var raw = input.value.trim();
      if (!entries) {
        list.innerHTML = '<li class="search-empty">Loading search index…</li>';
        return;
      }
      if (!raw) {
        currentMatches = entries
          .filter(function (e) {
            return e.t === e.p;
          })
          .slice(0, 8);
      } else {
        var qLower = raw.toLowerCase();
        var terms = qLower.split(/\s+/).filter(Boolean);
        var scored = [];
        for (var i = 0; i < entries.length; i++) {
          var sc = scoreEntry(entries[i], qLower, terms);
          if (sc > 0) scored.push({ item: entries[i], sc: sc });
        }
        scored.sort(function (a, b) {
          return b.sc - a.sc;
        });
        currentMatches = scored.slice(0, 14).map(function (r) {
          return r.item;
        });
      }

      if (!currentMatches.length) {
        list.innerHTML =
          '<li class="search-empty">No matches for “' + escapeHtml(raw) + '”.</li>';
        activeIdx = -1;
        return;
      }

      activeIdx = Math.min(Math.max(activeIdx, 0), currentMatches.length - 1);
      var html = "";
      for (var j = 0; j < currentMatches.length; j++) {
        var it = currentMatches[j];
        var href = BASE + it.u;
        var crumb = it.p && it.p !== it.t ? it.s + " › " + it.p : it.s;
        var sel = j === activeIdx ? " is-active" : "";
        html +=
          '<li role="option" aria-selected="' +
          (j === activeIdx ? "true" : "false") +
          '">' +
          '<a class="search-item' +
          sel +
          '" href="' +
          escapeHtml(href) +
          '">' +
          '<span class="search-item-head"><span class="search-item-title">' +
          escapeHtml(it.t) +
          '</span><span class="search-item-crumb">' +
          escapeHtml(crumb) +
          "</span></span>" +
          (it.x ? '<span class="search-item-snippet">' + escapeHtml(it.x) + "</span>" : "") +
          "</a></li>";
      }
      list.innerHTML = html;
    }

    function openSearch() {
      modal.hidden = false;
      document.body.classList.add("search-open");
      input.focus();
      input.select();
      renderList();
      ensureIndex().then(renderList);
    }

    function closeSearch() {
      modal.hidden = true;
      document.body.classList.remove("search-open");
    }

    if (openBtn) openBtn.addEventListener("click", openSearch);
    var extraTriggers = document.querySelectorAll("[data-open-search]");
    for (var t = 0; t < extraTriggers.length; t++) {
      extraTriggers[t].addEventListener("click", openSearch);
    }

    var closers = modal.querySelectorAll("[data-search-close]");
    for (var c = 0; c < closers.length; c++) {
      closers[c].addEventListener("click", closeSearch);
    }

    input.addEventListener("input", function () {
      activeIdx = 0;
      renderList();
    });

    input.addEventListener("keydown", function (event) {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        if (currentMatches.length) {
          activeIdx = (activeIdx + 1) % currentMatches.length;
          renderList();
        }
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        if (currentMatches.length) {
          activeIdx = (activeIdx - 1 + currentMatches.length) % currentMatches.length;
          renderList();
        }
      } else if (event.key === "Enter") {
        if (activeIdx >= 0 && currentMatches[activeIdx]) {
          event.preventDefault();
          var dest = BASE + currentMatches[activeIdx].u;
          closeSearch();
          window.location.href = dest;
        }
      }
    });

    list.addEventListener("click", function (event) {
      if (event.target && event.target.closest("a")) {
        closeSearch();
      }
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !modal.hidden) {
        event.preventDefault();
        closeSearch();
        return;
      }
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (modal.hidden) openSearch();
        else closeSearch();
        return;
      }
      if (
        event.key === "/" &&
        modal.hidden &&
        !event.metaKey &&
        !event.ctrlKey &&
        !event.altKey
      ) {
        var tag = (document.activeElement && document.activeElement.tagName) || "";
        if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (document.activeElement && document.activeElement.isContentEditable)) {
          return;
        }
        event.preventDefault();
        openSearch();
      }
    });
  }

  function boot() {
    initTheme();
    initSidebar();
    initCodeBlocks();
    initSearch();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
