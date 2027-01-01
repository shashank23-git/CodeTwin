"""Bounded, best-effort backward slices from an existing graded execution."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    line: int
    parents: tuple[int, ...]
    label: str


def _value(value):
    # Do not call repr, comparisons, or iteration on student-defined objects.
    if type(value) is int and value.bit_length() <= 64:
        return str(value)
    if type(value) is bool or value is None:
        return str(value)
    if type(value) is str:
        return repr(value[:10]) + ("..." if len(value) > 10 else "")
    if type(value) is list or type(value) is tuple:
        if len(value) <= 5 and all(type(v) is int and v.bit_length() <= 32 for v in value):
            return repr(value)
        return f"{type(value).__name__} of length {len(value)}"
    if type(value) is dict or type(value) is set:
        return f"{type(value).__name__} of size {len(value)}"
    return "?"


class LogicPath:
    """Version each observed write separately, even on repeated loop lines.

    Statement reads are potential dependencies. Do not attribute blame to a
    line solely because it contributes to a wrong answer. Skip ambiguous traces.
    """
    def __init__(self, sites):
        self.sites = sites
        self.events = []
        self.writers = {}
        self.controls = {}
        self.pending = None
        self.returned = False
        self.enabled = bool(sites)

    def observe(self, frame, event, arg):
        if not self.enabled:
            return
        if event == "exception" or len(self.events) >= 256:
            self.enabled = False
            return
        line = frame.f_lineno
        if event == "return":
            if self.pending == line and self.sites[line].kind == "return":
                self._record(line, None, frame.f_locals, arg)
                self.returned = True
            self.enabled = False
            return
        if event != "line":
            return
        if line not in self.sites:
            self.enabled = False
            return
        if self.pending is not None:
            self._record(self.pending, line, frame.f_locals, None)
        self.pending = line

    def _record(self, line, following, values, result):
        site = self.sites[line]
        parents = [self.writers[n] for n in site.reads if n in self.writers]
        parents.extend(self.controls[n] for n in site.controls if n in self.controls)
        # Include a fall-through decision e.g. the loop guard immediately
        # preceding a not-found return. It is absent from lexical controls.
        if self.events and self.sites[self.events[-1].line].kind in ("branch", "for"):
            parents.append(len(self.events) - 1)
        writes = site.writes
        if site.kind in ("branch", "for"):
            entered = following in site.yes
            if site.kind == "for" and not entered:
                writes = ()
            self.controls[line] = len(self.events)
            if site.kind == "for":
                label = "next item" if entered else "iteration finished"
            else:
                label = f"condition was {entered}"
        elif site.kind == "return":
            label = "returned " + _value(result)
        else:
            label = ""
        if writes:
            rendered = [f"{n} = {_value(values[n])}" for n in writes[:3] if n in values]
            label = ", ".join(filter(None, (label, *rendered)))
            for n in writes:
                self.writers[n] = len(self.events)
        if site.reads:
            label += " (inputs: " + ", ".join(site.reads[:4]) + ")"
        self.events.append(Event(line, tuple(sorted(set(parents))), f"Line {line}  {label}"[:180]))

    def explain(self, focus=None):
        if not self.returned:
            return []
        # Walk the result's data and control dependencies in reverse time.
        selected = set()
        pending = [len(self.events) - 1]
        while pending:
            index = pending.pop()
            if index in selected:
                continue
            selected.add(index)
            pending.extend(self.events[index].parents)
        if len(selected) < 2:
            return []
        ordered = sorted(selected)
        if len(ordered) > 8:
            keep = set(ordered[-7:])
            focused = next((i for i in reversed(ordered) if self.events[i].line == focus), None)
            keep.add(focused if focused is not None and focused not in keep else ordered[-8])
            ordered = sorted(keep)
        return [self.events[i].label for i in ordered]
