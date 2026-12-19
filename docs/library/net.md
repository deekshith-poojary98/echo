# HTTP, URL, and Base64

Standalone calls and method form on values where noted. Variadic builtins (`say`, `eprint`, `format`, `pathJoin`) do not take keyword arguments. Other builtins accept kwargs by parameter name, same as user `fn`s.

Bare builtin names are function values (0.7.3). Host-denied builtins are still values; **calling** them still aborts.

This page is part of the [Library index](/library/index).


---

### `httpGet`

Also documents: `httpPost`.

**Signature:** `httpGet(url) · httpPost(url, body)`

**Forms:** standalone · method

**Parameters:** `httpGet(url)`, `httpPost(url, body)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** HTTP request helpers. Return a hash `{ "status": int, "body": str, "headers": hash }`. `url` and `body` are strings. Optional trailing `headers` hash (string → string). Non-2xx responses still return the hash. Network failures and bad types abort (**E2852**). The playground host denies these (`allow_http=False` → **E2801**). Also importable from `"std/http"` (**2.0.3**; prelude names remain for compatibility).

**Example:**

```echo check
import httpGet from "std/http";
import httpPost from "std/http";
resp: hash = httpGet("https://example.com/", { Accept: "application/json" });
say(resp["status"]);
created: hash = httpPost("https://example.com/items", "hello", { "Content-Type": "text/plain" });
```

**See also:** [`httpPost`](#httpPost)


---

### `httpGetOr`

Also documents: `httpPostOr`.

**Signature:** `httpGetOr(url, fallback) · httpPostOr(url, body, fallback)`

**Forms:** standalone · method

**Parameters:** `httpGetOr(url, fallback)`, `httpPostOr(url, body, fallback)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Same requests as `httpGet` / `httpPost`, but network failures (**E2852** runtime) return `fallback` instead of aborting. Optional trailing `headers` hash. Host deny (**E2801**) and type errors still abort.

**Example:**

```echo check
import httpGetOr from "std/http";
resp: dynamic = httpGetOr("https://example.com/", { status: 0, body: "", headers: {} });
```

**See also:** [`httpPostOr`](#httpPostOr)


---

### `httpOk`

Also documents: `httpRedirect`.

**Signature:** `httpOk(status|resp) · httpRedirect(status|resp)`

**Forms:** standalone · method

**Parameters:** `httpOk(status|resp)`, `httpRedirect(status|resp)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** `true` when the status is 2xx or 3xx. Accepts an `int` status or a response hash with an `int` `status` field.

**Example:**

```echo check
import httpOk from "std/http";
import httpGetOr from "std/http";
resp: dynamic = httpGetOr("https://example.com/", { status: 0, body: "", headers: {} });
if (httpOk(resp)) {
    say(resp["body"]);
}
```

**See also:** [`httpRedirect`](#httpRedirect)


---

### `urlEncode`

Also documents: `urlDecode`.

**Signature:** `urlEncode(text) · urlDecode(text)`

**Forms:** standalone · method

**Parameters:** `urlEncode(text)`, `urlDecode(text)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Percent-encode / decode a string (spaces become `%20`). Also importable from `"std/url"` (**2.0.4**; prelude names remain).

**Example:**

```echo
import urlEncode from "std/url";
import urlDecode from "std/url";
say(urlEncode("a b"));   // a%20b
say(urlDecode("a%20b")); // a b
```

**See also:** [`urlDecode`](#urlDecode)


---

### `urlJoin`

**Signature:** `urlJoin(base, path)`

**Forms:** standalone · method

**Parameters:** `urlJoin(base, path)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Join a base URL with a relative path (same rules as Python `urllib.parse.urljoin`).

**Example:**

```echo
import urlJoin from "std/url";
say(urlJoin("https://example.com/api/", "users"));
```


---

### `urlQuery`

**Signature:** `urlQuery(params)`

**Forms:** standalone · method

**Parameters:** `urlQuery(params)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Encode a hash of string keys/values as a query string (`application/x-www-form-urlencoded`).

Bad types for URL helpers → **E2853**.

**Example:**

```echo
import urlQuery from "std/url";
say(urlQuery({ q: "echo lang", page: "1" }));
```


---

### `base64Encode`

Also documents: `base64Decode`.

**Signature:** `base64Encode(text) · base64Decode(text)`

**Forms:** standalone · method

**Parameters:** `base64Encode(text)`, `base64Decode(text)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Encode / decode a UTF-8 string as standard Base64 (stdlib `base64`). Method form works on strings. Also importable from `"std/base64"` (**2.0.4**; prelude names remain).

Bad types or invalid Base64 text → **E2854**. `base64Decode` returns a `str`, so the decoded bytes must be valid UTF-8; binary payloads abort with **E2854** (`base64Decode() result is not valid UTF-8 text (byte 0xFF at offset 0)`).

**Example:**

```echo
import base64Encode from "std/base64";
import base64Decode from "std/base64";
say(base64Encode("hello"));   // aGVsbG8=
say(base64Decode("aGVsbG8=")); // hello
say("echo".base64Encode());
```

**See also:** [`base64Decode`](#base64Decode)
