---
title: Builtin Inventory
description: Auto-generated list of Echo prelude builtins
---

# Builtin Inventory

Auto-generated from `builtin_names()` by `tools/sync_builtins.py`.
Do not edit by hand — run `python tools/sync_builtins.py` after adding a builtin.

Behavioral docs: [Library index](/library/index).
Install-tree modules: [Std Inventory](/reference/std-inventory).


**Count:** 125

| Name | Reference |
| --- | --- |
| `abs` | [`abs`](/library/math#abs) |
| `args` | [`args`](/library/fs-os#args) |
| `asBool` | [`asBool`](/library/conversion#asBool) |
| `asFloat` | [`asFloat`](/library/conversion#asFloat) |
| `asFloatOr` | [`asFloatOr`](/library/conversion#asFloatOr) |
| `asInt` | [`asInt`](/library/conversion#asInt) |
| `asIntOr` | [`asIntOr`](/library/conversion#asIntOr) |
| `asString` | [`asString`](/library/conversion#asString) |
| `ask` | [`ask`](/library/io#ask) |
| `assert` | [`assert`](/library/testing#assert) |
| `base64Decode` | [`base64Decode`](/library/net#base64Decode) |
| `base64Encode` | [`base64Encode`](/library/net#base64Encode) |
| `ceil` | [`ceil`](/library/math#ceil) |
| `chunk` | [`chunk`](/library/list#chunk) |
| `clone` | [`clone`](/library/list#clone) |
| `contains` | [`contains`](/library/string#contains) |
| `copyFile` | [`copyFile`](/library/fs-os#copyFile) |
| `countOf` | [`countOf`](/library/list#countOf) |
| `cwd` | [`cwd`](/library/fs-os#cwd) |
| `days` | [`days`](/library/time#days) |
| `default` | [`default`](/library/conversion#default) |
| `empty` | [`empty`](/library/list#empty) |
| `endsWith` | [`endsWith`](/library/string#endsWith) |
| `ensure` | [`ensure`](/library/hash#ensure) |
| `env` | [`env`](/library/fs-os#env) |
| `envOr` | [`envOr`](/library/fs-os#envOr) |
| `eprint` | [`eprint`](/library/io#eprint) |
| `every` | [`every`](/library/list#every) |
| `exit` | [`exit`](/library/fs-os#exit) |
| `expect` | [`expect`](/library/testing#expect) |
| `expectEq` | [`expectEq`](/library/testing#expectEq) |
| `expectNeq` | [`expectNeq`](/library/testing#expectNeq) |
| `fail` | [`fail`](/library/testing#fail) |
| `fileExists` | [`fileExists`](/library/fs-os#fileExists) |
| `filter` | [`filter`](/library/list#filter) |
| `find` | [`find`](/library/list#find) |
| `findIndex` | [`findIndex`](/library/list#findIndex) |
| `flatMap` | [`flatMap`](/library/list#flatMap) |
| `flatten` | [`flatten`](/library/list#flatten) |
| `floor` | [`floor`](/library/math#floor) |
| `forEach` | [`forEach`](/library/list#forEach) |
| `format` | [`format`](/library/string#format) |
| `formatTime` | [`formatTime`](/library/time#formatTime) |
| `has` | [`has`](/library/hash#has) |
| `hours` | [`hours`](/library/time#hours) |
| `httpGet` | [`httpGet`](/library/net#httpGet) |
| `httpGetOr` | [`httpGetOr`](/library/net#httpGetOr) |
| `httpOk` | [`httpOk`](/library/net#httpOk) |
| `httpPost` | [`httpPost`](/library/net#httpPost) |
| `httpPostOr` | [`httpPostOr`](/library/net#httpPostOr) |
| `httpRedirect` | [`httpRedirect`](/library/net#httpRedirect) |
| `indexOf` | [`indexOf`](/library/string#indexOf) |
| `insertAt` | [`insertAt`](/library/list#insertAt) |
| `isDir` | [`isDir`](/library/fs-os#isDir) |
| `join` | [`join`](/library/string#join) |
| `keys` | [`keys`](/library/hash#keys) |
| `lastIndexOf` | [`lastIndexOf`](/library/string#lastIndexOf) |
| `length` | [`length`](/library/string#length) |
| `listFiles` | [`listFiles`](/library/fs-os#listFiles) |
| `lowerCase` | [`lowerCase`](/library/string#lowerCase) |
| `map` | [`map`](/library/list#map) |
| `mapValues` | [`mapValues`](/library/hash#mapValues) |
| `max` | [`max`](/library/math#max) |
| `merge` | [`merge`](/library/list#merge) |
| `min` | [`min`](/library/math#min) |
| `minutes` | [`minutes`](/library/time#minutes) |
| `mkdir` | [`mkdir`](/library/fs-os#mkdir) |
| `mkdirAll` | [`mkdirAll`](/library/fs-os#mkdirAll) |
| `now` | [`now`](/library/time#now) |
| `order` | [`order`](/library/list#order) |
| `padEnd` | [`padEnd`](/library/string#padEnd) |
| `padStart` | [`padStart`](/library/string#padStart) |
| `pairs` | [`pairs`](/library/hash#pairs) |
| `parseJson` | [`parseJson`](/library/data#parseJson) |
| `parseJsonOr` | [`parseJsonOr`](/library/data#parseJsonOr) |
| `parseTime` | [`parseTime`](/library/time#parseTime) |
| `partition` | [`partition`](/library/list#partition) |
| `pathJoin` | [`pathJoin`](/library/fs-os#pathJoin) |
| `pull` | [`pull`](/library/list#pull) |
| `push` | [`push`](/library/list#push) |
| `random` | [`random`](/library/math#random) |
| `randomInt` | [`randomInt`](/library/math#randomInt) |
| `rangeList` | [`rangeList`](/library/list#rangeList) |
| `rangeListInclusive` | [`rangeListInclusive`](/library/list#rangeListInclusive) |
| `readFile` | [`readFile`](/library/fs-os#readFile) |
| `readFileOr` | [`readFileOr`](/library/fs-os#readFileOr) |
| `readLine` | [`readLine`](/library/io#readLine) |
| `reduce` | [`reduce`](/library/list#reduce) |
| `regexFind` | [`regexFind`](/library/re#regexFind) |
| `regexMatch` | [`regexMatch`](/library/re#regexMatch) |
| `regexReplace` | [`regexReplace`](/library/re#regexReplace) |
| `regexSplit` | [`regexSplit`](/library/re#regexSplit) |
| `removeFile` | [`removeFile`](/library/fs-os#removeFile) |
| `removeTree` | [`removeTree`](/library/fs-os#removeTree) |
| `removeValue` | [`removeValue`](/library/list#removeValue) |
| `repeat` | [`repeat`](/library/string#repeat) |
| `replace` | [`replace`](/library/string#replace) |
| `replaceFirst` | [`replaceFirst`](/library/string#replaceFirst) |
| `reverse` | [`reverse`](/library/string#reverse) |
| `run` | [`run`](/library/fs-os#run) |
| `say` | [`say`](/library/io#say) |
| `slice` | [`slice`](/library/string#slice) |
| `some` | [`some`](/library/list#some) |
| `split` | [`split`](/library/string#split) |
| `startsWith` | [`startsWith`](/library/string#startsWith) |
| `take` | [`take`](/library/hash#take) |
| `take_last` | [`take_last`](/library/hash#take_last) |
| `trace` | [`trace`](/library/io#trace) |
| `trim` | [`trim`](/library/string#trim) |
| `type` | [`type`](/library/conversion#type) |
| `unique` | [`unique`](/library/list#unique) |
| `upperCase` | [`upperCase`](/library/string#upperCase) |
| `urlDecode` | [`urlDecode`](/library/net#urlDecode) |
| `urlEncode` | [`urlEncode`](/library/net#urlEncode) |
| `urlJoin` | [`urlJoin`](/library/net#urlJoin) |
| `urlQuery` | [`urlQuery`](/library/net#urlQuery) |
| `values` | [`values`](/library/hash#values) |
| `wait` | [`wait`](/library/io#wait) |
| `wipe` | [`wipe`](/library/hash#wipe) |
| `writeFile` | [`writeFile`](/library/fs-os#writeFile) |
| `writeJson` | [`writeJson`](/library/data#writeJson) |
| `yamlParse` | [`yamlParse`](/library/data#yamlParse) |
| `yamlParseOr` | [`yamlParseOr`](/library/data#yamlParseOr) |
| `yamlWrite` | [`yamlWrite`](/library/data#yamlWrite) |
| `zip` | [`zip`](/library/list#zip) |
