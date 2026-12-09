(function () {
  "use strict";

  var BASE = document.documentElement.getAttribute("data-base") || "/";
  var EXAMPLES = [
    {
      id: "hello",
      label: "Hello",
      source: 'say("Hello, Echo!");\n'
    },
    {
      id: "types",
      label: "Types",
      source:
        "count: int = 3;\n" +
        "pi: float = 3.14;\n" +
        "ready: bool = true;\n" +
        "items: list = [1, 2, 3];\n\n" +
        'say("count:", count);\n' +
        'say("pi:", pi);\n' +
        'say("ready:", ready);\n' +
        'say("items:", items);\n'
    },
    {
      id: "lists",
      label: "Lists & hashes",
      source:
        "nums: list = [1, 2, 3];\n\n" +
        "foreach n: int in nums {\n" +
        "    say(n * 2);\n" +
        "}\n"
    },
    {
      id: "classes",
      label: "Classes",
      source:
        "class Point {\n" +
        "    new {\n" +
        "        x: int;\n" +
        "        y: int;\n" +
        "    }\n\n" +
        "    fn describe(this) {\n" +
        '        say("(", this.x, ",", this.y, ")");\n' +
        "    }\n" +
        "}\n\n" +
        "p: Point = Point { x: 3, y: 4 };\n" +
        "p.describe();\n"
    }
  ];

  var select = document.getElementById("example");
  var source = document.getElementById("source");
  var mirror = document.getElementById("source-mirror");
  var output = document.getElementById("output");
  var status = document.getElementById("status");
  var worker = null;
  var ready = false;
  var runId = 0;

  function paint() {
    if (!mirror || !window.EchoHighlight) return;
    var text = source.value;
    if (!text.endsWith("\n")) text += "\n";
    mirror.innerHTML = window.EchoHighlight.highlightEcho(text);
    syncScroll();
  }

  function syncScroll() {
    if (!mirror) return;
    mirror.scrollTop = source.scrollTop;
    mirror.scrollLeft = source.scrollLeft;
  }

  function syncEditorSize() {
    // Mirror is position:absolute; inset:0 — keep the shell as tall as the textarea
    // after vertical resize so highlight is not clipped at the old 16rem height.
    var editor = source.closest(".code-editor");
    if (!editor) return;
    editor.style.height = source.offsetHeight + "px";
    syncScroll();
  }

  EXAMPLES.forEach(function (ex, i) {
    var opt = document.createElement("option");
    opt.value = String(i);
    opt.textContent = ex.label;
    select.appendChild(opt);
  });

  function loadExample(i) {
    source.value = EXAMPLES[i].source;
    paint();
    syncEditorSize();
  }

  loadExample(0);
  select.addEventListener("change", function () {
    loadExample(Number(select.value));
  });
  document.getElementById("reset").addEventListener("click", function () {
    loadExample(Number(select.value));
  });

  source.addEventListener("input", function () {
    paint();
  });
  source.addEventListener("scroll", syncScroll);
  source.addEventListener("mouseup", syncEditorSize);
  window.addEventListener("resize", syncEditorSize);
  if (typeof ResizeObserver !== "undefined") {
    new ResizeObserver(syncEditorSize).observe(source);
  }

  function setStatus(text) {
    status.textContent = text;
  }

  function setOutput(text, isErr) {
    output.textContent = text || "";
    output.className = isErr ? "output err" : "output";
  }

  function startWorker() {
    if (worker) worker.terminate();
    ready = false;
    setStatus("Loading runtime…");
    worker = new Worker(BASE + "echo-playground-worker.js", { type: "module" });
    worker.addEventListener("message", function (event) {
      var data = event.data || {};
      if (data.type === "status") {
        setStatus(data.message || "Loading…");
        return;
      }
      if (data.type === "ready") {
        ready = true;
        setStatus("Ready.");
        return;
      }
      if (data.type === "ask" && data.id === runId) {
        if (typeof data.output === "string" && data.output) {
          setOutput(data.output, false);
        }
        var line = window.prompt("Input:");
        worker.postMessage({ type: "stdin", id: data.id, line: line == null ? "" : line });
        setStatus("Running…");
        return;
      }
      if (data.type === "result" && data.id === runId) {
        var chunks = [];
        if (data.output) chunks.push(String(data.output).replace(/\s+$/, ""));
        if (data.error) chunks.push(data.error);
        setOutput(chunks.join("\n\n") || "(no output)", !data.ok);
        setStatus(data.ok ? "Done." : "Failed.");
        return;
      }
      if (data.type === "failed") {
        if (data.id && data.id !== runId) return;
        setOutput(data.message || "Playground failed.", true);
        setStatus("Failed.");
      }
    });
    worker.addEventListener("error", function () {
      setStatus("Worker failed to load.");
      setOutput("Could not start the Echo playground worker.", true);
    });
    worker.postMessage({
      type: "init",
      baseUrl: new URL(BASE, window.location.href).href
    });
  }

  document.getElementById("run").addEventListener("click", function () {
    if (!worker || !ready) {
      setStatus("Still loading…");
      return;
    }
    runId += 1;
    setStatus("Running…");
    setOutput("", false);
    worker.postMessage({ type: "run", id: runId, source: source.value });
  });

  // Tab inserts spaces in the editor
  source.addEventListener("keydown", function (event) {
    if (event.key === "Tab") {
      event.preventDefault();
      var start = source.selectionStart;
      var end = source.selectionEnd;
      var value = source.value;
      source.value = value.slice(0, start) + "    " + value.slice(end);
      source.selectionStart = source.selectionEnd = start + 4;
      paint();
    }
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      document.getElementById("run").click();
    }
  });

  paint();
  syncEditorSize();
  startWorker();
})();
