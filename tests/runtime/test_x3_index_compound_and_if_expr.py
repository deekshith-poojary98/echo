from helpers import assert_no_python_leak, run_echo


def test_index_compound_assignment_on_hash():
    result = run_echo(
        """
counts: hash = { a: 1 };
counts["a"] += 2;
say(counts["a"]);
"""
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "3"
    assert_no_python_leak(result)


def test_index_compound_assignment_on_list():
    result = run_echo(
        """
xs: list = [10, 20];
xs[0] += 5;
say(xs[0]);
"""
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "15"
    assert_no_python_leak(result)


def test_if_expression_value():
    result = run_echo(
        """
n: int = 3;
label: str = if n > 2 { "big" } else { "small" };
say(label);
say(if false { 1 } else if true { 2 } else { 3 });
"""
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "big\n2"
    assert_no_python_leak(result)


def test_if_expression_requires_else():
    result = run_echo("say(if true { 1 });\n")
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "else" in result.output.lower()
