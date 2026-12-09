---
title: Std Inventory
description: Auto-generated list of Echo install-tree std/… modules
---

# Std Inventory

Auto-generated from the install-tree `std/` modules by `tools/sync_builtins.py`.
Do not edit by hand — run `python tools/sync_builtins.py` after adding a std module.

CLI: `elang std` / `elang std --exports`. Module semantics: [Module semantics](/module-semantics).
Prelude builtins: [Builtin Inventory](/reference/builtin-inventory).
Per-module pages: [Library index](/library/index).


**Modules:** 12

| Module | Page | Exports |
| --- | --- | --- |
| `std/base64` | [`std/base64`](/library/std-base64) | [`base64Decode`](/library/net#base64Decode), [`base64Encode`](/library/net#base64Encode) |
| `std/fs` | [`std/fs`](/library/std-fs) | [`copyFile`](/library/fs-os#copyFile), [`cwd`](/library/fs-os#cwd), [`fileExists`](/library/fs-os#fileExists), [`isDir`](/library/fs-os#isDir), [`listFiles`](/library/fs-os#listFiles), [`mkdir`](/library/fs-os#mkdir), [`mkdirAll`](/library/fs-os#mkdirAll), [`pathJoin`](/library/fs-os#pathJoin), [`readFile`](/library/fs-os#readFile), [`readFileOr`](/library/fs-os#readFileOr), [`removeFile`](/library/fs-os#removeFile), [`removeTree`](/library/fs-os#removeTree), [`writeFile`](/library/fs-os#writeFile) |
| `std/http` | [`std/http`](/library/std-http) | [`httpGet`](/library/net#httpGet), [`httpGetOr`](/library/net#httpGetOr), [`httpOk`](/library/net#httpOk), [`httpPost`](/library/net#httpPost), [`httpPostOr`](/library/net#httpPostOr), [`httpRedirect`](/library/net#httpRedirect) |
| `std/json` | [`std/json`](/library/std-json) | [`parseJson`](/library/data#parseJson), [`parseJsonOr`](/library/data#parseJsonOr), [`writeJson`](/library/data#writeJson) |
| `std/math` | [`std/math`](/library/std-math) | [`abs`](/library/math#abs), [`ceil`](/library/math#ceil), [`floor`](/library/math#floor), [`max`](/library/math#max), [`min`](/library/math#min) |
| `std/meta` | [`std/meta`](/library/std-meta) | [`stdName`](/library/std-meta#stdName), [`stdOk`](/library/std-meta#stdOk) |
| `std/os` | [`std/os`](/library/std-os) | [`args`](/library/fs-os#args), [`env`](/library/fs-os#env), [`envOr`](/library/fs-os#envOr), [`run`](/library/fs-os#run) |
| `std/random` | [`std/random`](/library/std-random) | [`random`](/library/math#random), [`randomInt`](/library/math#randomInt) |
| `std/re` | [`std/re`](/library/std-re) | [`regexFind`](/library/re#regexFind), [`regexMatch`](/library/re#regexMatch), [`regexReplace`](/library/re#regexReplace), [`regexSplit`](/library/re#regexSplit) |
| `std/time` | [`std/time`](/library/std-time) | [`days`](/library/time#days), [`formatTime`](/library/time#formatTime), [`hours`](/library/time#hours), [`minutes`](/library/time#minutes), [`now`](/library/time#now), [`parseTime`](/library/time#parseTime), [`wait`](/library/io#wait) |
| `std/url` | [`std/url`](/library/std-url) | [`urlDecode`](/library/net#urlDecode), [`urlEncode`](/library/net#urlEncode), [`urlJoin`](/library/net#urlJoin), [`urlQuery`](/library/net#urlQuery) |
| `std/yaml` | [`std/yaml`](/library/std-yaml) | [`yamlParse`](/library/data#yamlParse), [`yamlParseOr`](/library/data#yamlParseOr), [`yamlWrite`](/library/data#yamlWrite) |
