from helpers import assert_no_python_leak, run_echo


def test_infer_int_float_str_bool_list_hash():
    result = run_echo(
        """
n = 5;
f = 1.5;
s = "hi";
b = true;
xs = [1, 2];
h = { a: 1 };
say(n, f, s, b, xs.length(), h["a"]);
"""
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "5 1.5 hi true 2 1"
    assert_no_python_leak(result)


def test_infer_rejects_null():
    result = run_echo("x = null;\n")
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "infer" in result.output.lower() or "type" in result.output.lower()


def test_infer_rejects_call_without_annotation():
    result = run_echo(
        """
fn id(n: int) -> int { return n; }
x = id(1);
"""
    )
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "infer" in result.output.lower() or "type" in result.output.lower()


def test_annotated_form_still_works():
    result = run_echo("x: int = 5;\nsay(x);\n")
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "5"


def test_reassign_after_inferred_declare():
    result = run_echo(
        """
n = 1;
n = 2;
say(n);
"""
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "2"
