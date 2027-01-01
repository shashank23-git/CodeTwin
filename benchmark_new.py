"""Paired Python submissions with a single deliberate mistake per pair."""


def _backtracking():
    # All subsets of distinct items. [4] must yield both [] and [4].
    for slug, setup, snapshot, old, bad in (
        ("save-reference", "ans, path = [], []", "path.copy()", "path.copy()", "path"),
        ("skip-first", "path = []\n    ans = []", "path[:]", "visit(0)", "visit(1)"),
        ("skip-neighbor", "ans = []\n    path = []", "list(path)", "j + 1", "j + 2"),
    ):
        source = f"""def subsets(data):
    {setup}
    def visit(pos):
        ans.append({snapshot})
        for j in range(pos, len(data)):
            path.append(data[j])
            visit(j + 1)
            path.pop()
    visit(0)
    return ans
"""
        # Skipping a neighbor loses [4, 5] on input [4, 5].
        yield slug, source, source.replace(old, bad)

    # Include/exclude recursion. Aliasing or forgetting to unwind loses a subset.
    for slug, setup, stop, snapshot, old, bad in (
        ("leaf-alias", "chosen = []\n    out = []", "==", "chosen[:]", "chosen[:]", "chosen"),
        ("leaf-list", "out, chosen = [], []", ">=", "list(chosen)", "list(chosen)", "chosen"),
        ("keep-choice", "chosen, out = [], []", "==", "chosen.copy()", "        chosen.pop()\n", ""),
    ):
        source = f"""def power_set(values):
    {setup}
    def walk(i):
        if i {stop} len(values):
            out.append({snapshot})
            return
        chosen.append(values[i])
        walk(i + 1)
        chosen.pop()
        walk(i + 1)
    walk(0)
    return out
"""
        yield slug, source, source.replace(old, bad)


def _queues():
    # Width 2 on [8, 5, 3] must produce [8, 5], including the first full window.
    for slug, scan, guard, expiry, shrink, ready, error in (
        ("index", "i, x in enumerate(a)", "if", "q[0] <= i - k", "a[q[-1]] <= x",
         "i >= k - 1", "q[0] < i - k"),
        ("edge", "i in range(len(a))", "while", "i - k >= q[0]", "a[i] > a[q[-1]]",
         "i + 1 >= k", "i - k > q[0]"),
        ("age", "i in range(len(a))", "if", "i - q[0] >= k", "a[q[-1]] < a[i]",
         "i >= k - 1", "i - q[0] > k"),
        ("width", "i, x in enumerate(a)", "while", "k <= i - q[0]", "x >= a[q[-1]]",
         "i + 1 >= k", "k < i - q[0]"),
        ("window-start", "i, x in enumerate(a)", "while", "q[0] < i - k + 1", "a[q[-1]] < x",
         "i >= k - 1", "q[0] <= i - k + 1"),
        ("output-delay", "i in range(len(a))", "if", "q[0] == i - k", "a[i] >= a[q[-1]]",
         "i + 1 >= k", "i >= k"),
    ):
        source = f"""def window_max(a, k):
    from collections import deque
    q = deque()
    result = []
    for {scan}:
        {guard} q and {expiry}:
            q.popleft()
        while q and {shrink}:
            q.pop()
        q.append(i)
        if {ready}:
            result.append(a[q[0]])
    return result
"""
        yield slug, source, source.replace(ready if slug == "output-delay" else expiry, error)


def _greedy():
    # Nonnegative maximum jump lengths. [2, 0, 1] can jump straight to index two.
    for slug, scan, guard, update, error in (
        ("jump-value", "i, n in enumerate(a)", "i > end", "max(end, i + n)", "i + n"),
        ("jump-index", "i in range(len(a))", "end < i", "max(a[i] + i, end)", "a[i] + i"),
        ("jump-guard", "i in range(len(a))", "i > end", "max(end, i + a[i])", "i >= end"),
        ("jump-min", "i, n in enumerate(a)", "end < i", "max(i + n, end)", "min(i + n, end)"),
        # With [1, 1, 0] the second jump starts at index 1.
        ("jump-offset", "i, n in enumerate(a)", "i > end", "max(n + i, end)", "max(n, end)"),
    ):
        source = f"""def can_jump(a):
    end = 0
    for {scan}:
        if {guard}:
            return False
        end = {update}
    return True
"""
        yield slug, source, source.replace(guard if slug == "jump-guard" else update, error)

    # [2, 0, 1, 0] requires retaining the earlier option to reach index two.
    source = """def reaches_last(nums):
    best = 0
    for pos, step in enumerate(nums):
        if pos > best:
            return False
        best = max(best, pos + step)
        if best >= len(nums) - 1:
            return True
    return False
"""
    yield "jump-early-return", source, source.replace("max(best, pos + step)", "pos + step")


def _heaps():
    # k-th largest with multiplicity. [1, 2, 3], k=2 should yield 2.
    for slug, module, decl, guard, result, error in (
        ("root", "heapq", "h = []", "len(h) > k", "h[0]", "h.pop()"),
        ("pop-answer", "", "h = []", "k < len(h)", "heappop(h)", "h.pop()"),
        ("typed-heap", "heapq", "h: list[int] = []", "k < len(h)", "heapq.heappop(h)", "h.pop()"),
        ("size-limit", "", "h = []", "len(h) > k", "h[0]", "len(h) >= k"),
        ("tail-answer", "heapq", "h = []", "len(h) > k", "heapq.heappop(h)", "h[-1]"),
        ("alias", "heapq as hq", "h = []", "len(h) > k", "h[0]", "h.pop()"),
    ):
        imports = f"import {module}" if module else "from heapq import heappop, heappush"
        prefix = module.split()[-1] + "." if module else ""
        source = f"""def kth(values, k):
    {imports}
    {decl}
    for x in values:
        {prefix}heappush(h, x)
        if {guard}:
            {prefix}heappop(h)
    return {result}
"""
        if slug == "size-limit":
            buggy = source.replace(guard, error)
        elif slug == "tail-answer":
            buggy = source.replace("return " + result, "return " + error)
        else:
            buggy = source.replace(prefix + "heappop(h)", error, 1)
        yield slug, source, buggy


def _prefixes():
    # Count nonempty subarrays summing to k. [2], k=0 has none, [2], k=2 has one.
    read = "count += freq.get(total - k, 0)"
    write = "freq[total] = freq.get(total, 0) + 1"
    for slug, setup, seed, lookup in (
        ("literal", "total = count = 0", "freq = {0: 1}", read),
        ("seed", "total, count = 0, 0", "freq = {0: 1}", read),
        ("explicit", "count = 0\n    total = 0", "freq = {}\n    freq[0] = 1", read),
        ("membership", "count = total = 0", "freq = {0: 1}",
         "if total - k in freq:\n            count += freq[total - k]"),
        ("wrong-sign", "count, total = 0, 0", "freq = {0: 1}", read),
        # [0, 0], k=0 has three matches, so repeated prefixes must accumulate.
        ("frequency", "total = 0\n    count = 0", "freq = {0: 1}", read),
    ):
        source = f"""def count_ranges(nums, k):
    {setup}
    {seed}
    for x in nums:
        total += x
        {lookup}
        {write}
    return count
"""
        if slug == "seed":
            buggy = source.replace(seed, "freq = {}")
        elif slug == "wrong-sign":
            buggy = source.replace("total - k", "total + k")
        elif slug == "frequency":
            buggy = source.replace(write, "freq[total] = 1")
        else:
            buggy = source.replace(f"{lookup}\n        {write}", f"{write}\n        {lookup}")
        yield slug, source, buggy


def pairs():
    for pattern, examples in (("backtracking", _backtracking), ("monotonic_queue", _queues),
                              ("greedy", _greedy), ("heap", _heaps), ("prefix_sum", _prefixes)):
        for slug, correct, buggy in examples():
            yield pattern, slug, correct, buggy
