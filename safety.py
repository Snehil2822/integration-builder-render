"""Static checks on generated code, run BEFORE the code is ever executed.

This is a first filter, not a real security boundary. In production the code
must also run in an isolated container with no open network access.
"""
import ast

ALLOWED_IMPORTS = {"json", "logging", "os", "sys", "time", "datetime", "requests",
                   "typing", "dataclasses", "urllib.parse", "random"}
BANNED_CALLS = {"eval", "exec", "compile", "__import__", "open", "input",
                "getattr", "setattr", "globals", "vars"}
BANNED_ATTRS = {"post", "put", "patch", "delete", "request", "send",
                "system", "popen", "modules"}


def check(code, allowed_hosts):
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [f"code does not parse: line {e.lineno}"]
    problems = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""])
            for name in names:
                if name not in ALLOWED_IMPORTS:
                    problems.add(f"import not allowed: {name}")
            if isinstance(node, ast.ImportFrom) and node.module == "os":
                problems.add("use 'import os', not 'from os import ...'")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in BANNED_CALLS:
                problems.add(f"call not allowed: {node.func.id}()")
        elif isinstance(node, ast.Attribute):
            if node.attr in BANNED_ATTRS or (node.attr.startswith("__") and node.attr != "__name__"):
                problems.add(f"not allowed (read-only connector): .{node.attr}")
            if (isinstance(node.value, ast.Name) and node.value.id == "os"
                    and node.attr not in {"environ", "getenv"}):
                problems.add(f"not allowed: os.{node.attr}")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
            if text.startswith(("http://", "https://")):
                host = text.split("/")[2]
                if host not in allowed_hosts:
                    problems.add(f"unknown host in code: {host}")
            if text.isupper() and text.startswith(("AWS_", "ANTHROPIC_")):
                problems.add(f"reads a secret it should not: {text}")
    return sorted(problems)
