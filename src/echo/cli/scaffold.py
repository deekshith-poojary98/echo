"""Project scaffold for `elang new`."""

from __future__ import annotations

from pathlib import Path

MAIN_ECHO = '''say("Hello, Echo!");
'''

MAIN_TEST_ECHO = '''fn testHello() {
    expectEq(1 + 1, 2, "add");
}
'''

README_MD = '''# {name}

Echo project created with `elang new`.

```bash
elang main.echo
elang test .
```

Peeled stdlib names (`readFile`, `httpGet`, …) are not in the default prelude — import them from `std/…`, or run with `--full-prelude`.
'''


def scaffold_project(target: Path) -> list[Path]:
    """Create a new Echo project directory. Returns created paths.

    Raises ValueError on invalid destination (exists and not empty, or is a file).
    """
    name = target.name or "echo-project"
    if target.exists():
        if target.is_file():
            raise ValueError(f"destination is a file: {target}")
        if any(target.iterdir()):
            raise ValueError(f"destination is not empty: {target}")
    else:
        target.mkdir(parents=True)

    created: list[Path] = []
    main_path = target / "main.echo"
    main_path.write_text(MAIN_ECHO, encoding="utf-8")
    created.append(main_path)

    test_path = target / "main_test.echo"
    test_path.write_text(MAIN_TEST_ECHO, encoding="utf-8")
    created.append(test_path)

    readme_path = target / "README.md"
    readme_path.write_text(README_MD.format(name=name), encoding="utf-8")
    created.append(readme_path)
    return created
