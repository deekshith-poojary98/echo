from helpers import run_echo


def test_for_expression_bounds_and_negative_start():
    result = run_echo(
        """
        n: int = 2;
for i: int in -1..n {
    say(i);
}
"""
    )
    assert result.exit_code == 0
    assert result.lines == ["-1", "0", "1", "2"]


def test_for_by_zero_is_an_error():
    result = run_echo("for i: int in 0..3 by 0 { say(i); }\n")
    assert result.exit_code == 1
    assert "by 0" in result.output


def test_for_non_integral_float_bounds_are_an_error():
    # int(1.9) used to silently start the loop at 1.
    result = run_echo("for i: int in 1.9..4 { say(i); }\n")
    assert result.exit_code == 1
    assert "convertible to int" in result.output


def test_range_list_non_integral_float_bounds_are_an_error():
    result = run_echo("say(rangeList(1.9, 4));\n")
    assert result.exit_code == 1
    assert "convertible to int" in result.output


def test_compound_assignment():
    result = run_echo("x: int = 1;\nx += 2;\nsay(x);\n")
    assert result.exit_code == 0
    assert result.output.strip() == "3"


def test_exclusive_range_and_step():
    result = run_echo(
        """
for i: int in 0...5 by 2 {
    say(i);
}
"""
    )
    assert result.exit_code == 0
    assert result.lines == ["0", "2", "4"]


def test_break_and_continue_inside_while():
    result = run_echo(
        """
i: int = 0;
while true {
    i = i + 1;
    if i == 2 { continue; }
    say(i);
    if i == 3 { break; }
}
"""
    )
    assert result.exit_code == 0
    assert result.lines == ["1", "3"]


def test_nested_function_can_break_its_own_loop_inside_outer_loop():
    result = run_echo(
        """
for i: int in 0..2 {
    fn inner() -> int {
        n: int = 0;
        while true {
            if n == 1 {
                break;
            }
            n = n + 1;
        }
        return n;
    }
    say(inner());
}
"""
    )
    assert result.exit_code == 0, result.output
    assert result.lines == ["1", "1", "1"]


def test_foreach_over_hash_iterates_keys():
    result = run_echo(
        """
data: hash = { "b": 2, "a": 1 };
foreach key: str in data {
    say(key);
}
"""
    )
    assert result.exit_code == 0
    assert set(result.lines) == {"a", "b"}


def test_foreach_over_hash_does_not_visit_keys_added_during_loop():
    result = run_echo(
        """
data: hash = { a: 1 };
foreach key: str in data {
    data["b"] = 2;
    say(key);
}
say(length(data));
"""
    )
    assert result.exit_code == 0
    assert result.lines == ["a", "2"]


def test_foreach_over_list_does_not_visit_items_pushed_during_loop():
    result = run_echo(
        """
xs: list = [1, 2];
foreach x: int in xs {
    xs.push(x);
    say(x);
}
say(xs.asString());
"""
    )
    assert result.exit_code == 0
    assert result.lines == ["1", "2", "[1, 2, 1, 2]"]


def test_foreach_over_list_still_visits_items_pulled_during_loop():
    result = run_echo(
        """
xs: list = [1, 2, 3];
foreach x: int in xs {
    say(x.asString());
    xs.pull();
}
say(xs.asString());
"""
    )
    assert result.exit_code == 0
    assert result.lines == ["1", "2", "3", "[]"]


def test_else_if():
    result = run_echo(
        """
x: int = 2;
if x == 1 {
    say("one");
} else if x == 2 {
    say("two");
} else {
    say("other");
}
"""
    )
    assert result.exit_code == 0
    assert result.output.strip() == "two"
