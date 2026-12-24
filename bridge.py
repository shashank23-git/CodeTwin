"""Build alternatives from recorded changes. This process never executes project source."""
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from replay import split_event, replay, statements, Conflict


def alternatives(events, end):
    original = events[0]["files"]
    result = []
    # An immediately undone recovery is a no-op only when every tracked
    # file is exactly back at its old value. Retain the full session log.
    reversed_steps = set()
    for i in range(end + 1, len(events) - 1):
        if (events[i].get("reason") == "Verified recovery"
                and events[i + 1].get("reason") == "Undo recovery"
                and events[i - 1]["files"] == events[i + 1]["files"]):
            reversed_steps.update((i, i + 1))
    for name, base in original.items():
        if name.startswith("test_"):
            continue
        changes = []
        source = base
        for i, event in enumerate(events[1:], 1):
            if i in reversed_steps:
                continue
            revised = event["files"][name]
            if revised == source:
                continue
            try:
                changes.extend(split_event(source, revised, {
                    "seq": i, "origin": event["origin"], "request": None
                }))
            except (Conflict, SyntaxError) as exc:
                raise Conflict(f"{name} at #{event['id']}: {exc}") from exc
            source = revised
        if not changes:
            continue
        if replay(base, changes) != source:
            raise Conflict("Incomplete edit history")
        for change in changes:
            if change.sequence > end:
                continue
            line = statements(base)[change.function, change.slot][0]
            skip = dict(name=name, id=events[change.sequence]["id"], line=line,
                        function=change.function, before=change.before, after=change.after)
            try:
                replacement = replay(base, changes, [change.key])
                result.append(dict(skip=skip, text=replacement))
            except Conflict as exc:
                result.append(dict(skip=skip, conflict=str(exc)))
            if len(result) >= 10:
                break
    return sorted(result, key=lambda r: r["skip"]["id"])[:10]


if __name__ == "__main__":
    try:
        request = json.loads(sys.stdin.buffer.read())
        events = request["history"]
        # Normalize for the statement engine and restore original newline convention.
        endings = {}
        for event in events:
            for file, src in event["files"].items():
                ending = "\r\n" if "\r\n" in src else "\n"
                if endings.setdefault(file, ending) != ending or "\r" in src.replace("\r\n", "") or (
                        ending == "\r\n" and "\n" in src.replace("\r\n", "")):
                    raise Conflict("Inconsistent newlines")
                event["files"][file] = src.replace("\r\n", "\n")
        options = alternatives(events, request["end"])
        for option in options:
            if "text" in option:
                option["text"] = option["text"].replace("\n", endings[option["skip"]["name"]])
        print(json.dumps({"options": options}))
    except (Conflict, SyntaxError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}))
