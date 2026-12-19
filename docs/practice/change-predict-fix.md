# Practice — Change, predict, fix

Use these after [Lesson 1](/learn/first-program)–[Lesson 3](/learn/making-decisions). Run each program in the [Playground](/playground) or with `elang`.

This page is **practice**, not reference.

## Change it

### 1. Greeting

```echo
say("Hello, Echo!");
```

**Task:** Change the message to greet a friend.

### 2. Variable

```echo
name: str = "Echo";
say(name);
```

**Task:** Change the value so the program prints your name.

### 3. Decision

```echo
temp: int = 20;

if temp >= 25 {
    say("Warm");
} else {
    say("Cool");
}
```

**Task:** Change `temp` so the program prints `Warm`.

---

## Predict it

Do **not** run these until you write your guess.

### 4.

```echo
n: int = 2;
say(n + 3);
```

<details>
<summary>Answer</summary>

```text
5
```

</details>

### 5.

```echo
flag: bool = false;

if flag {
    say("yes");
} else {
    say("no");
}
```

<details>
<summary>Answer</summary>

```text
no
```

</details>

### 6.

```echo
i: int = 1;

while i <= 2 {
    say(i);
    i = i + 1;
}
```

<details>
<summary>Answer</summary>

```text
1
2
```

</details>

---

## Fix it

### 7. Missing semicolon

```echo error=E0001
say("Hello, Echo!") say("Again")
```

**Task:** Make it run. Hint: a newline can end a statement, and `;` is still required between statements on the same line.

<details>
<summary>Fixed</summary>

```echo
say("Hello, Echo!")
say("Again")
```

</details>

### 8. Missing type on a computed declaration

```echo error=E1011
base: int = 1;
total = base + 1;
say(total);
```

**Task:** Declare `total` with a type (`int`), since Echo only infers types directly from literals.

<details>
<summary>Fixed</summary>

```echo
base: int = 1;
total: int = base + 1;
say(total);
```

</details>

### 9. Missing braces

```echo error=E0001
if true
    say("ok");
```

<details>
<summary>Fixed</summary>

```echo
if true {
    say("ok");
}
```

</details>

---