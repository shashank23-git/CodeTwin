"""Small, deliberately conservative replay model for single-line Python statements."""
import ast
from dataclasses import dataclass





class Conflict(ValueError):
    pass


@dataclass(frozen=True)
class Change:
    key: str
    sequence: int
    request: str | None
    origin: str
    function: str
    slot: int
    before: str
    after: str


def statements(source):
    """Map a unique function name and body position to a complete source line."""
    rows = {}
    seen = set()
    lines = source.splitlines()
    for fn in ast.parse(source).body:
        if not isinstance(fn, ast.FunctionDef) or fn.name in seen:
            raise Conflict("Expected unique top-level functions")
        seen.add(fn.name)
        for slot, stmt in enumerate(fn.body):
            if not isinstance(stmt, (ast.Assign, ast.Return)) or stmt.end_lineno != stmt.lineno:
                raise Conflict("Unsupported statement")
            if stmt.lineno in rows.values():
                raise Conflict("Ambiguous statement line")
            rows[fn.name, slot] = stmt.lineno
    return {key: (n - 1, lines[n - 1]) for key, n in rows.items()}


def split_event(old, new, event):
    left, right = statements(old), statements(new)
    if left.keys() != right.keys():
        raise Conflict("History changed function or statement structure")
    changes = []
    for (fn, slot), (_, before) in left.items():
        after = right[fn, slot][1]
        if before != after:
            changes.append(Change(f"{event['seq']}.{len(changes)+1}", event["seq"],
                                  event["request"], event["origin"], fn, slot, before, after))
    if replay(old, changes) != new:
        raise Conflict("History contains unrecorded text changes")
    return changes


def wrapped_assignment(before, after, current):
    """Allow a later 'flag or <old comparison>' around a changed comparison only."""
    old, new, now = [ast.parse(s.strip()).body[0] for s in (before, after, current)]
    if not all(isinstance(x, ast.Assign) and len(x.targets) == 1 and
               isinstance(x.targets[0], ast.Name) for x in (old, new, now)):
        raise Conflict("Not a simple assignment")
    if len({x.targets[0].id for x in (old, new, now)}) != 1:
        raise Conflict("Different assignment target")
    expr = new.value
    if not (isinstance(expr, ast.BoolOp) and isinstance(expr.op, ast.Or)
            and len(expr.values) == 2 and isinstance(expr.values[0], ast.Name)
            and isinstance(old.value, ast.Compare) and isinstance(now.value, ast.Compare)
            and ast.dump(expr.values[1]) == ast.dump(old.value)):
        raise Conflict("Later rewrite does not preserve the earlier expression")
    original = ast.get_source_segment(before.strip(), old.value)
    replacement = ast.get_source_segment(current.strip(), now.value)
    if after.count(original) != 1 or not after.endswith(original):
        raise Conflict("Missing or ambiguous comparison")
    return after[:-len(original)] + replacement


def replay(base, changes, omitted=()):
    source = base
    for change in changes:
        if change.key in omitted:
            continue
        site = (change.function, change.slot)
        row = statements(source).get(site)
        if row is None:
            raise Conflict(f"{change.key} missing target")
        index, text = row
        if text == change.before:
            revised = change.after
        else:
            try:
                revised = wrapped_assignment(change.before, change.after, text)
            except Conflict as exc:
                raise Conflict(f"{change.key} in {change.function}: {exc}") from exc
        lines = source.split("\n")
        lines[index] = revised
        source = "\n".join(lines)
    return source



