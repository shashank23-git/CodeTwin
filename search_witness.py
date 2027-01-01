"""Find a sorted input that loses the target in one modeled search step."""


def direction_witness(*, low, high, pivot, array, target, inclusive, offset,
                      relation, bound, delta, line, branch_line, taken=True, descending=False):
    """Compare array[pivot] to target on the selected path, without executing it.

    Only relative order matters. Try distinct consecutive values in increasing
    length order. Even a half-open interval with a rounded-up midpoint has a
    candidate strictly to its right at length four.
    """
    if offset not in (0, 1) or low == high:
        return
    if relation not in ("<", ">"):
        return
    target_on_right = (relation == "<") != descending
    if not ((target_on_right and bound == high and delta in (-1, 0)) or
            (not target_on_right and bound == low and delta in (0, 1))):
        return

    order = "descending" if descending else "ascending"
    for size in range(2, 5):
        values = list(range(1, size + 1))
        if descending:
            values.reverse()
        lo, hi = 0, size - int(inclusive)
        mid = (lo + hi + offset) // 2
        if not lo <= mid < size:
            continue
        updated = mid + delta
        left, right = (updated, hi) if bound == low else (lo, updated)
        for index, value in enumerate(values):
            if not (values[mid] < value if relation == "<" else values[mid] > value):
                continue
            if left <= index < right + int(inclusive):
                continue
            example = dict(values=values, target=value, index=index, pivot=mid,
                           inclusive=inclusive, low=lo, high=hi, next_low=left, next_high=right)
            before = f"{low} = {lo}, {high} = {hi}"
            after = f"{low} = {left}, {high} = {right}"
            reason = (f"With {order} {array} = {values}, {target} = {value} is at index {index}. "
                      f"The new bounds exclude that index.")
            trace = [
                f"Assume {order} {array} = {values}, {target} = {value}.",
                f"Start with {before} ({high} {'included' if inclusive else 'excluded'}).",
                f"{pivot} = {mid}, so {array}[{mid}] {relation} {target} ({values[mid]} {relation} {value}).",
                f"Line {branch_line}: the condition would be {taken}.",
                f"Line {line}: {bound} would become {updated}, excluding index {index}.",
            ]
            return dict(counterexample=example, trace=trace,
                        evidence=dict(line=line, before=before, after=after, reason=reason))
