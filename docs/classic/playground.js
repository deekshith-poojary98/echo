(function () {
  "use strict";

  // Rebuild the base as an encoded same-origin path so a tampered data-base
  // attribute cannot inject a javascript: or protocol-relative URL.
  var BASE = (function () {
    var raw = document.documentElement.getAttribute("data-base") || "/";
    var segments = raw.split("/").filter(Boolean).map(encodeURIComponent);
    return segments.length ? "/" + segments.join("/") + "/" : "/";
  })();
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
        "}\n\n" +
        'words: list = ["a", "b", "a"];\n' +
        "counts: hash = {};\n" +
        "foreach w: str in words {\n" +
        "    counts[w] = counts.ensure(w, 0) + 1;\n" +
        "}\n" +
        "say(counts);\n"
    },
    {
      id: "functions",
      label: "Functions",
      source:
        "fn total(values: list) -> int {\n" +
        "    sum: int = 0;\n" +
        "    foreach v: int in values {\n" +
        "        sum = sum + v;\n" +
        "    }\n" +
        "    return sum;\n" +
        "}\n\n" +
        'say("total:", total([8, 13, 21]));\n'
    },
    {
      id: "lambdas",
      label: "Lambdas & pipelines",
      source:
        "nums: list = [1, 2, 3, 4, 5, 6];\n" +
        "evens: list = nums.filter(fn(x: int) -> bool { return x % 2 == 0; });\n" +
        "doubled: list = evens.map(fn(x: int) -> int { return x * 2; });\n" +
        'say("evens:", evens);\n' +
        'say("doubled:", doubled);\n'
    },
    {
      id: "fizzbuzz",
      label: "FizzBuzz",
      source:
        "for n: int in 1..15 {\n" +
        "    if n % 15 == 0 {\n" +
        '        say("FizzBuzz");\n' +
        "    } else if n % 3 == 0 {\n" +
        '        say("Fizz");\n' +
        "    } else if n % 5 == 0 {\n" +
        '        say("Buzz");\n' +
        "    } else {\n" +
        "        say(n);\n" +
        "    }\n" +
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
    },
    {
      id: "urls",
      label: "URL & Base64 (std/…)",
      source:
        'import base64Encode from "std/base64";\n' +
        'import base64Decode from "std/base64";\n' +
        'import urlQuery from "std/url";\n' +
        'import urlJoin from "std/url";\n' +
        'import httpOk from "std/http";\n\n' +
        'payload: str = "echo lang";\n' +
        "encoded: str = base64Encode(payload);\n" +
        'say("base64:", encoded);\n' +
        'say("roundtrip:", base64Decode(encoded));\n\n' +
        'query: str = urlQuery({ q: payload, page: "1" });\n' +
        'say("url:", urlJoin("https://example.com/search", "?" + query));\n' +
        'say("200 ok:", httpOk(200));\n'
    },
    {
      id: "yaml",
      label: "YAML & math (std/…)",
      source:
        'import yamlParse from "std/yaml";\n' +
        'import floor from "std/math";\n\n' +
        'cfg: hash = yamlParse("host: localhost\\nport: 8080\\n");\n' +
        'say("host:", cfg["host"]);\n' +
        'say("floor(3.9):", floor(3.9));\n'
    },
    {
      id: "ask",
      label: "Interactive ask()",
      source:
        'name: str = ask("Name: ");\n' +
        'say("Hello, ${name}!");\n'
    }
  ];

  var select = document.getElementById("example");
  var source = document.getElementById("source");
  var mirror = document.getElementById("source-mirror");
  var lineNumbers = document.getElementById("line-numbers");
  var output = document.getElementById("output");
  var status = document.getElementById("status");
  var stdinRow = document.getElementById("stdin-row");
  var stdinInput = document.getElementById("stdin");
  var worker = null;
  var ready = false;
  var runId = 0;
  var waitingForInput = false;

  function decodeBase64Utf8(raw) {
    try {
      var b64 = raw.replace(/-/g, "+").replace(/_/g, "/");
      while (b64.length % 4 !== 0) b64 += "=";
      var binary = atob(b64);
      var bytes = new Uint8Array(binary.length);
      for (var i = 0; i < binary.length; i++) {
        bytes[i] = binary.charCodeAt(i);
      }
      return new TextDecoder("utf-8").decode(bytes);
    } catch (e) {
      return null;
    }
  }

  function updateLineNumbers(text) {
    if (!lineNumbers) return;
    var count = text.split("\n").length;
    if (text.endsWith("\n") && count > 1) {
      count -= 1;
    }
    var nums = [];
    for (var i = 1; i <= count; i++) {
      nums.push(i);
    }
    lineNumbers.textContent = nums.join("\n");
  }

  function paint() {
    var raw = source.value;
    updateLineNumbers(raw);
    if (mirror && window.EchoHighlight) {
      var text = raw.endsWith("\n") ? raw + " " : raw + "\n";
      mirror.innerHTML = window.EchoHighlight.highlightEcho(text);
    }
    syncScroll();
  }

  function syncScroll() {
    if (mirror) {
      mirror.scrollTop = source.scrollTop;
      mirror.scrollLeft = source.scrollLeft;
    }
    if (lineNumbers) {
      lineNumbers.scrollTop = source.scrollTop;
    }
  }

  function syncEditorSize() {
    var stage = source.closest(".editor-stage");
    var editor = source.closest(".code-editor");
    if (stage) {
      stage.style.height = source.offsetHeight + "px";
    }
    if (editor && lineNumbers) {
      lineNumbers.style.height = source.offsetHeight + "px";
    }
    syncScroll();
  }

  var params = new URLSearchParams(window.location.search);
  var codeParam = params.get("code");
  var exampleParam = params.get("example");
  var decodedSnippet = codeParam ? decodeBase64Utf8(codeParam) : null;

  if (decodedSnippet !== null) {
    EXAMPLES.unshift({
      id: "custom",
      label: "From docs",
      source: decodedSnippet.endsWith("\n") ? decodedSnippet : decodedSnippet + "\n"
    });
  }

  EXAMPLES.forEach(function (ex, i) {
    var opt = document.createElement("option");
    opt.value = String(i);
    opt.textContent = ex.label;
    select.appendChild(opt);
  });

  function loadExample(i) {
    var idx = i >= 0 && i < EXAMPLES.length ? i : 0;
    select.value = String(idx);
    source.value = EXAMPLES[idx].source;
    hideStdin();
    setOutput("Output appears here when you click Run.", false, true);
    paint();
    syncEditorSize();
  }

  var initialIndex = 0;
  if (decodedSnippet === null && exampleParam) {
    var found = EXAMPLES.findIndex(function (ex) {
      return ex.id === exampleParam;
    });
    if (found !== -1) initialIndex = found;
  }
  loadExample(initialIndex);

  select.addEventListener("change", function () {
    loadExample(Number(select.value));
  });
  document.getElementById("reset").addEventListener("click", function () {
    loadExample(Number(select.value));
  });

  source.addEventListener("input", paint);
  source.addEventListener("scroll", syncScroll);
  source.addEventListener("mouseup", syncEditorSize);
  window.addEventListener("resize", syncEditorSize);
  if (typeof ResizeObserver !== "undefined") {
    new ResizeObserver(syncEditorSize).observe(source);
  }

  function setStatus(text) {
    status.textContent = text;
  }

  function setOutput(text, isErr, isMuted) {
    output.textContent = text || "";
    output.className = isErr ? "output err" : isMuted ? "output muted" : "output";
  }

  function hideStdin() {
    waitingForInput = false;
    if (stdinRow) stdinRow.hidden = true;
    if (stdinInput) stdinInput.value = "";
  }

  function showStdin() {
    waitingForInput = true;
    if (!stdinRow || !stdinInput) return;
    stdinRow.hidden = false;
    stdinInput.value = "";
    stdinInput.focus();
  }

  function submitStdin() {
    if (!waitingForInput || !worker) return;
    var line = stdinInput ? stdinInput.value : "";
    hideStdin();
    worker.postMessage({ type: "stdin", id: runId, line: line });
    setStatus("Running…");
  }

  function startWorker() {
    if (worker) worker.terminate();
    ready = false;
    setStatus("Downloading Python runtime (~10 MB, first load only)…");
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
          setOutput(data.output, false, false);
        }
        showStdin();
        setStatus("Waiting for input…");
        return;
      }
      if (data.type === "result" && data.id === runId) {
        hideStdin();
        var chunks = [];
        if (data.output) chunks.push(String(data.output).replace(/\s+$/, ""));
        if (data.error) chunks.push(data.error);
        setOutput(chunks.join("\n\n") || "(no output)", !data.ok, !chunks.length);
        setStatus(data.ok ? "Done." : "Failed.");
        return;
      }
      if (data.type === "failed") {
        if (data.id && data.id !== runId) return;
        hideStdin();
        setOutput(data.message || "Playground failed.", true, false);
        setStatus("Failed.");
      }
    });
    worker.addEventListener("error", function () {
      setStatus("Worker failed to load.");
      setOutput("Could not start the Echo playground worker.", true, false);
    });
    worker.postMessage({
      type: "init",
      baseUrl: new URL(BASE, window.location.href).href
    });
  }

  document.getElementById("run").addEventListener("click", function () {
    if (!worker || !ready) {
      setStatus("Still loading runtime…");
      return;
    }
    runId += 1;
    hideStdin();
    setStatus("Running…");
    setOutput("", false, false);
    worker.postMessage({ type: "run", id: runId, source: source.value });
  });

  if (stdinRow) {
    stdinRow.addEventListener("submit", function (event) {
      event.preventDefault();
      submitStdin();
    });
  }
  if (stdinInput) {
    stdinInput.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        submitStdin();
      }
    });
  }

  source.addEventListener("keydown", function (event) {
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      document.getElementById("run").click();
      return;
    }
    if (event.key === "Tab") {
      event.preventDefault();
      var start = source.selectionStart;
      var end = source.selectionEnd;
      var value = source.value;
      if (event.shiftKey) {
        var lineStart = value.lastIndexOf("\n", start - 1) + 1;
        var prefix = value.slice(lineStart, lineStart + 4);
        var spaces = (prefix.match(/^ {1,4}/) || [""])[0].length;
        if (spaces > 0) {
          source.value = value.slice(0, lineStart) + value.slice(lineStart + spaces);
          source.selectionStart = Math.max(lineStart, start - spaces);
          source.selectionEnd = Math.max(lineStart, end - spaces);
          paint();
        }
      } else {
        source.value = value.slice(0, start) + "    " + value.slice(end);
        source.selectionStart = source.selectionEnd = start + 4;
        paint();
      }
      return;
    }
    if (event.key === "Enter") {
      var pos = source.selectionStart;
      if (pos === source.selectionEnd) {
        var val = source.value;
        var ls = val.lastIndexOf("\n", pos - 1) + 1;
        var lineBefore = val.slice(ls, pos);
        var indent = (lineBefore.match(/^[ \t]*/) || [""])[0];
        if (/\{\s*$/.test(lineBefore)) {
          indent += "    ";
        }
        if (indent) {
          event.preventDefault();
          source.value = val.slice(0, pos) + "\n" + indent + val.slice(pos);
          source.selectionStart = source.selectionEnd = pos + 1 + indent.length;
          paint();
        }
      }
    }
  });

  paint();
  syncEditorSize();
  startWorker();
})();
