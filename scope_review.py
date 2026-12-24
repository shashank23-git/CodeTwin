"""Compare Python checkpoints without importing or executing their code."""
import ast
import json
import sys

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def definitions(tree, source):
    """Separate top-level functions from edits to other module statements."""
    body = source.splitlines()
    functions = {}
    other = []
    for node in tree.body:
        if isinstance(node, FUNCTIONS):
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            if node.name in functions:
                raise ValueError(f"ambiguous duplicate definition of {node.name}")
            functions[node.name] = (node, body[start - 1:node.end_lineno])
        else:
            other.append(ast.dump(node))
    return functions, other


def bindings(tree, filename):
    """Resolve explicit top-level names only. Ignore ambiguous bindings."""
    names = {}
    for node in tree.body:
        if isinstance(node, FUNCTIONS):
            names[node.name] = (filename, node.name)
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            for alias in node.names:
                names[alias.asname or alias.name] = (node.module + ".py", alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                names[alias.asname or alias.name] = (alias.name + ".py", None)
        elif isinstance(node, ast.ClassDef):
            names.pop(node.name, None)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            # A possible reassignment makes the target uncertain.
            names.pop(node.id, None)
    return names


def direct_calls(node, names):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        names = names.copy()
        for arg in ast.walk(node.args):
            if isinstance(arg, ast.arg):
                names.pop(arg.arg, None)
        for child in ast.walk(node):
            if child is not node and isinstance(child, (*FUNCTIONS, ast.ClassDef)):
                names.pop(child.name, None)
            elif isinstance(child, ast.alias):
                names.pop(child.asname or child.name, None)
    if isinstance(node, ast.Call):
        callee = node.func
        if isinstance(callee, ast.Name):
            target = names.get(callee.id)
            if target and target[1] is not None:
                yield target, node
        elif isinstance(callee, ast.Attribute) and isinstance(callee.value, ast.Name):
            target = names.get(callee.value.id)
            if target and target[1] is None:
                yield (target[0], callee.attr), node
    for child in ast.iter_child_nodes(node):
        yield from direct_calls(child, names)


def missing_args(fn, call):
    if (fn.decorator_list or any(isinstance(a, ast.Starred) for a in call.args)
            or any(k.arg is None for k in call.keywords)):
        return None
    args = fn.args
    supplied = {k.arg for k in call.keywords}
    positionals = args.posonlyargs + args.args
    required = len(positionals) - len(args.defaults)
    missing = [a.arg for i, a in enumerate(positionals[:required])
               if i >= len(call.args) and (i < len(args.posonlyargs) or a.arg not in supplied)]
    missing.extend(a.arg for a, default in zip(args.kwonlyargs, args.kw_defaults)
                   if default is None and a.arg not in supplied)
    return missing


def review(before, after, scope=""):
    scope = scope.strip()
    allowed, _, function = scope.partition(":")
    files = sorted(before.keys() | after.keys())
    if scope and (allowed not in files or (":" in scope and not function.isidentifier())):
        return ["Unknown scope. Choose a tracked file or file.py:function."]
    result = [f"Scope · {scope}" if scope else "Scope unspecified"]
    current, changes = {}, {}

    def record(file, name, action):
        target = file + (":" + name if name else "")
        outside = scope and (file != allowed or (function and name != function))
        result.append(f"{action} · {target}" + (" · Outside scope" if outside else ""))

    for file in files:
        old, new = before.get(file, ""), after.get(file, "")
        try:
            tree = ast.parse(new)
            right, rest = definitions(tree, new)
            current[file] = tree
            if file in before and file in after and old == new:
                continue
            left, prior = definitions(ast.parse(old), old)
        except (SyntaxError, ValueError, RecursionError) as exc:
            result.append(f"Review incomplete · {file} · {exc}")
            continue
        found = False
        for name in sorted(left.keys() | right.keys()):
            if name in left and name in right and left[name][1] == right[name][1]:
                continue
            action = "Added" if name not in left else "Removed" if name not in right else "Changed"
            record(file, name, action)
            changes[file, name] = right[name][0] if name in right else None
            found = True
        if rest != prior or not found:
            record(file, "", "Module or text changed")

    if len(result) == 1:
        result.append("No edits between these checkpoints.")
    for file, tree in current.items():
        calls = direct_calls(tree, bindings(tree, file))
        for target, call in sorted(calls, key=lambda pair: pair[1].lineno):
            if target not in changes:
                continue
            fn = changes[target]
            line = f"Direct caller · {file}:{call.lineno} → {target[0]}:{target[1]}"
            if fn is None:
                line += " · Target removed"
            else:
                missing = missing_args(fn, call)
                if missing:
                    line += " · Possibly missing required argument: " + ", ".join(missing)
                elif missing is None:
                    line += " · Argument matching unknown"
            result.append(line)
    result.append("Static review only. Dynamic or ambiguous calls may be unresolved.")
    return result


if __name__ == "__main__":
    try:
        payload = json.loads(sys.stdin.buffer.read())
        lines = review(payload["before"], payload["after"], payload.get("scope", ""))
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        lines = ["Review incomplete. Expected two Python file maps and an optional scope."]
    print(json.dumps({"lines": lines}))
