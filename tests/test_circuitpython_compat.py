"""Static guard: the pure modules must also run on CircuitPython."""

import ast
import os

import pytest

PURE = ["config", "jpeginfo", "geometry", "schedule", "library", "store", "httpd", "web",
        "photodate", "render", "rtc_rx8025", "sntp", "log", "app", "panels"]
ALLOWED_IMPORTS = {"struct", "math", "random", "os", "time", "json", "binascii"}
FRAME = os.path.join(os.path.dirname(__file__), "..", "circuitpy", "frame")


def tree(mod):
    with open(os.path.join(FRAME, mod + ".py"), encoding="utf-8") as f:
        return ast.parse(f.read())


@pytest.mark.parametrize("mod", PURE)
def test_only_circuitpython_imports(mod):
    for node in ast.walk(tree(mod)):
        if isinstance(node, ast.Import):
            assert {a.name for a in node.names} <= ALLOWED_IMPORTS
        elif isinstance(node, ast.ImportFrom):
            assert node.module in ALLOWED_IMPORTS or node.module.split(".")[0] == "frame"


# Present in CPython but missing or limited on CircuitPython. bytearray has no
# find()/decode() there either; that is checked by review, not here.
FORBIDDEN_ATTRS = {"isalnum", "isascii", "isidentifier", "splitlines",
                   "removeprefix", "removesuffix", "casefold", "format_map", "hex"}


@pytest.mark.parametrize("mod", PURE)
def test_no_unsupported_methods(mod):
    for node in ast.walk(tree(mod)):
        if isinstance(node, ast.Attribute):
            assert node.attr not in FORBIDDEN_ATTRS, node.attr
            if isinstance(node.value, ast.Name) and node.value.id == "random":
                assert node.attr != "shuffle"
        # startswith/endswith with a tuple argument
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in ("startswith", "endswith") and node.args):
            assert not isinstance(node.args[0], ast.Tuple)
