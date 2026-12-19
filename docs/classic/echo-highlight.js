/* Echo syntax highlighter for static docs + playground overlay. */
(function (global) {
  "use strict";

  var KEYWORDS = {
    if: 1, else: 1, while: 1, for: 1, foreach: 1, switch: 1, return: 1,
    break: 1, continue: 1, in: 1, by: 1, as: 1, fn: 1, watch: 1, type: 1,
    use: 1, mut: 1, import: 1, export: 1, from: 1, const: 1, exact: 1,
    class: 1, interface: 1, new: 1, implements: 1, priv: 1, this: 1
  };

  var TYPES = {
    int: 1, float: 1, str: 1, bool: 1, list: 1, hash: 1, dynamic: 1, void: 1
  };

  var LITERALS = { true: 1, false: 1, null: 1 };

  // Keep aligned with src/echo/runtime/builtins.py via tools/sync_builtins.py
  var BUILTINS = {
    abs: 1, args: 1, asBool: 1, asFloat: 1, asFloatOr: 1, asInt: 1, asIntOr: 1,
    asString: 1, ask: 1, assert: 1, base64Decode: 1, base64Encode: 1, ceil: 1,
    chunk: 1, clone: 1, contains: 1, copyFile: 1, countOf: 1, cwd: 1, days: 1,
    default: 1, empty: 1, endsWith: 1, ensure: 1, env: 1, envOr: 1, eprint: 1,
    every: 1, exit: 1, expect: 1, expectEq: 1, expectNeq: 1, fail: 1,
    fileExists: 1, filter: 1, find: 1, findIndex: 1, flatMap: 1, flatten: 1,
    floor: 1, forEach: 1, format: 1, formatTime: 1, has: 1, hours: 1,
    httpGet: 1, httpGetOr: 1, httpOk: 1, httpPost: 1, httpPostOr: 1,
    httpRedirect: 1, indexOf: 1, insertAt: 1, isDir: 1, join: 1, keys: 1,
    lastIndexOf: 1, length: 1, listFiles: 1, lowerCase: 1, map: 1,
    mapValues: 1, max: 1, merge: 1, min: 1, minutes: 1, mkdir: 1, mkdirAll: 1,
    now: 1, order: 1, padEnd: 1, padStart: 1, pairs: 1, parseJson: 1,
    parseJsonOr: 1, parseTime: 1, partition: 1, pathJoin: 1, pull: 1, push: 1,
    random: 1, randomInt: 1, rangeList: 1, rangeListInclusive: 1, readFile: 1,
    readFileOr: 1, readLine: 1, reduce: 1, regexFind: 1, regexMatch: 1,
    regexReplace: 1, regexSplit: 1, removeFile: 1, removeTree: 1,
    removeValue: 1, repeat: 1, replace: 1, replaceFirst: 1, reverse: 1, run: 1,
    say: 1, slice: 1, some: 1, split: 1, startsWith: 1, take: 1, take_last: 1,
    trace: 1, trim: 1, type: 1, unique: 1, upperCase: 1, urlDecode: 1,
    urlEncode: 1, urlJoin: 1, urlQuery: 1, values: 1, wait: 1, wipe: 1,
    writeFile: 1, writeJson: 1, yamlParse: 1, yamlParseOr: 1, yamlWrite: 1,
    zip: 1
  };

  var SHELL_KW = {
    if: 1, then: 1, else: 1, fi: 1, for: 1, while: 1, do: 1, done: 1,
    case: 1, esac: 1, in: 1, function: 1, return: 1, exit: 1, export: 1,
    local: 1, readonly: 1, source: 1, echo: 1, cd: 1, pip: 1, pipx: 1,
    python: 1, python3: 1, elang: 1, echolang: 1, brew: 1, sudo: 1, npm: 1
  };

  function escapeHtml(text) {
    return String(text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function span(kind, text) {
    return '<span class="tok tok-' + kind + '">' + escapeHtml(text) + "</span>";
  }

  function highlightEcho(source) {
    var out = "";
    var i = 0;
    var afterFn = false;

    while (i < source.length) {
      var ch = source[i];

      if (ch === "/" && source[i + 1] === "/") {
        var end = source.indexOf("\n", i);
        var line = end === -1 ? source.slice(i) : source.slice(i, end);
        out += span("comment", line);
        i += line.length;
        continue;
      }

      if (ch === "/" && source[i + 1] === "*") {
        var close = source.indexOf("*/", i + 2);
        var block = close === -1 ? source.slice(i) : source.slice(i, close + 2);
        out += span("comment", block);
        i += block.length;
        continue;
      }

      if (ch === '"' || ch === "'") {
        var quote = ch;
        var triple = source.startsWith(quote + quote + quote, i);
        var j = i + (triple ? 3 : 1);
        var text = source.slice(i, j);
        while (j < source.length) {
          var c = source[j];
          text += c;
          j += 1;
          if (c === "\\" && j < source.length) {
            text += source[j];
            j += 1;
            continue;
          }
          if (triple) {
            if (source.startsWith(quote + quote + quote, j - 1)) {
              text += quote + quote;
              j += 2;
              break;
            }
          } else if (c === quote) {
            break;
          }
        }
        var rendered = "";
        var k = 0;
        while (k < text.length) {
          if (text.startsWith("${", k)) {
            var brace = text.indexOf("}", k + 2);
            if (brace === -1) {
              rendered += span("string", text.slice(k));
              break;
            }
            rendered += span("interp", text.slice(k, brace + 1));
            k = brace + 1;
            continue;
          }
          var next = text.indexOf("${", k);
          if (next === -1) next = text.length;
          if (next > k) rendered += span("string", text.slice(k, next));
          k = next;
        }
        out += rendered;
        i = j;
        afterFn = false;
        continue;
      }

      if (/[0-9]/.test(ch) || (ch === "." && /[0-9]/.test(source[i + 1] || ""))) {
        var num = source.slice(i).match(/^(?:\.[0-9]+|[0-9]+(?:\.[0-9]+)?)(?:[eE][+-]?[0-9]+)?/);
        if (num) {
          out += span("number", num[0]);
          i += num[0].length;
          afterFn = false;
          continue;
        }
      }

      if (/[A-Za-z_]/.test(ch)) {
        var id = source.slice(i).match(/^[A-Za-z_][A-Za-z0-9_]*/);
        if (id) {
          var word = id[0];
          var after = source.slice(i + word.length);
          var isCall = /^\s*\(/.test(after);
          if (word === "fn") {
            out += span("keyword", word);
            afterFn = true;
          } else if (afterFn) {
            out += span("fn", word);
            afterFn = false;
          } else if (KEYWORDS[word]) {
            out += span("keyword", word);
            afterFn = false;
          } else if (TYPES[word]) {
            out += span("type", word);
            afterFn = false;
          } else if (LITERALS[word]) {
            out += span("literal", word);
            afterFn = false;
          } else if (BUILTINS[word] || isCall) {
            out += span("fn", word);
            afterFn = false;
          } else {
            out += span("name", word);
            afterFn = false;
          }
          i += word.length;
          continue;
        }
      }

      var multi = source.slice(i).match(/^(?:&&|\|\||==|!=|<=|>=|\+=|-=|\*=|\/=|%=|->|=>|\.\.\.|\.\.)/);
      if (multi) {
        out += span("punct", multi[0]);
        i += multi[0].length;
        afterFn = false;
        continue;
      }

      if ("{}[]();,.:+-*/%=<>!|&?".indexOf(ch) !== -1) {
        out += span("punct", ch);
        i += 1;
        afterFn = false;
        continue;
      }

      out += escapeHtml(ch);
      i += 1;
    }

    return out;
  }

  function highlightShell(source) {
    var out = "";
    var i = 0;
    while (i < source.length) {
      var ch = source[i];
      if (ch === "#") {
        var end = source.indexOf("\n", i);
        var line = end === -1 ? source.slice(i) : source.slice(i, end);
        out += span("comment", line);
        i += line.length;
        continue;
      }
      if (ch === '"' || ch === "'") {
        var quote = ch;
        var j = i + 1;
        var text = quote;
        while (j < source.length) {
          var c = source[j];
          text += c;
          j += 1;
          if (c === "\\" && j < source.length) {
            text += source[j];
            j += 1;
            continue;
          }
          if (c === quote) break;
        }
        out += span("string", text);
        i = j;
        continue;
      }
      if (/[A-Za-z_]/.test(ch)) {
        var id = source.slice(i).match(/^[A-Za-z_][A-Za-z0-9_-]*/);
        if (id) {
          out += span(SHELL_KW[id[0]] ? "keyword" : "name", id[0]);
          i += id[0].length;
          continue;
        }
      }
      if (/[0-9]/.test(ch)) {
        var num = source.slice(i).match(/^[0-9]+/);
        out += span("number", num[0]);
        i += num[0].length;
        continue;
      }
      out += escapeHtml(ch);
      i += 1;
    }
    return out;
  }

  function highlight(source, lang) {
    lang = (lang || "").toLowerCase();
    if (lang === "echo") return highlightEcho(source);
    if (lang === "bash" || lang === "sh" || lang === "shell" || lang === "powershell" || lang === "zsh") {
      return highlightShell(source);
    }
    return escapeHtml(source);
  }

  function languageFromClass(el) {
    var cls = el.className || "";
    var match = cls.match(/language-([a-z0-9_+-]+)/i);
    return match ? match[1] : "";
  }

  function highlightElement(el) {
    var lang = languageFromClass(el);
    if (!lang && el.parentElement && el.parentElement.tagName === "PRE") {
      lang = languageFromClass(el.parentElement);
    }
    var source = el.textContent || "";
    el.innerHTML = highlight(source, lang || "text");
    el.classList.add("hl-ready");
  }

  function highlightAll(root) {
    root = root || document;
    var nodes = root.querySelectorAll("pre code");
    for (var i = 0; i < nodes.length; i++) {
      highlightElement(nodes[i]);
    }
  }

  global.EchoHighlight = {
    highlight: highlight,
    highlightEcho: highlightEcho,
    highlightShell: highlightShell,
    highlightElement: highlightElement,
    highlightAll: highlightAll,
    escapeHtml: escapeHtml
  };
})(typeof window !== "undefined" ? window : globalThis);
