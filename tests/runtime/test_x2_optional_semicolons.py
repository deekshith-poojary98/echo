from helpers import assert_no_python_leak, run_echo


def test_newline_ends_statements():
    result = run_echo(
        """
say("a")
say("b")
n = 3
say(n)
"""
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "a\nb\n3"
    assert_no_python_leak(result)


def test_semicolon_still_works():
    result = run_echo('say(1); say(2);\n')
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "1\n2"


def test_same_line_without_semicolon_still_errors():
    result = run_echo('say(1) say(2)\n')
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "Expected ;" in result.output


def test_block_closing_brace_allows_omitted_semicolon():
    result = run_echo(
        """
fn f() -> int {
    return 7
}
say(f())
"""
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "7"


def test_bare_return_before_closing_brace():
    result = run_echo(
        """
fn f() -> void {
    return
}
f()
say("ok")
"""
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "ok"
    assert_no_python_leak(result)


def test_bare_return_in_if_before_closing_brace():
    result = run_echo(
        """
fn f() -> void {
    if true {
        return
    }
    say("no")
}
f()
say("after")
"""
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "after"
    assert_no_python_leak(result)


def test_newline_after_return_does_not_consume_next_statement():
    result = run_echo(
        """
fn f() -> void {
    return
    say("should not print")
}
f()
say("after")
"""
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "after"
    assert "should not print" not in result.output
    assert_no_python_leak(result)


def test_return_value_on_same_line_still_binds():
    result = run_echo(
        """
fn f() -> int {
    return 1 +
        2
}
say(f())
"""
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "3"
    assert_no_python_leak(result)
