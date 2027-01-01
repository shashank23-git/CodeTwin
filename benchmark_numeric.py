"""Paired examples for distinct-index searches and small recurrences."""


def pairs():
    # Every search must return different positions. [3, 3], 6 exposes reuse.
    for name, init, scan, setup, write, lookup in (
        ("current", "{}", "i, x in enumerate(nums)", "", "seen[x] = i",
         "if goal-x in seen:\n            return seen[goal-x], i"),
        ("needed", "dict()", "i in range(len(nums))", "need = goal - nums[i]\n        ",
         "seen[need] = i", "if nums[i] in seen:\n            return [i, seen[nums[i]]]"),
        ("get-index", "{}", "i, x in enumerate(nums)", "other = goal - x\n        ",
         "seen[x] = i", "if seen.get(other) is not None:\n            return [seen[other], i]"),
    ):
        head = f"def pair(nums, goal):\n    seen = {init}\n    for {scan}:\n        {setup}"
        yield ("pair_search", name,
               head + lookup + "\n        " + write + "\n    return []",
               head + write + "\n        " + lookup + "\n    return []")

    for name, size, scan, condition in (
        ("diagonal", "", "i in range(len(nums))", "nums[i] + nums[j] == goal"),
        ("all-indices", "n = len(nums)\n    ", "i in range(n)", "goal == nums[j] + nums[i]"),
        ("outer-value", "", "i, x in enumerate(nums)", "x + nums[j] == goal"),
    ):
        stop = "n" if size else "len(nums)"
        good = f"""def pair(nums, goal):
    {size}for {scan}:
        for j in range(i+1, {stop}):
            if {condition}:
                return [i, j]
    return []"""
        yield "pair_search", name, good, good.replace("i+1, ", "" if size else "i, ")

    # n=3: F(3)=2. Three stairs have three one/two-step climbs.
    fib = """def fibonacci(n):
    a, b = 0, 1
    for _ in range(n):
        a, b = b, a + b
    return a"""
    yield "dynamic_programming", "rolling", fib, fib.replace("a, b = b, a + b", "a = b\n        b = a + b")
    stairs = """def climb(n):
    a = 1
    b = 1
    for i in range(2, n+1):
        old = a
        a = b
        b += old
    return b"""
    yield "dynamic_programming", "temporary", stairs, stairs.replace("old = a\n        ", "").replace("+= old", "+= a")

    # Seeded arrays for n >= 1. At n=3 an early update reads the tail
    # instead of a previous term. At n=2 a short allocation has no slot 2.
    table = """def term(n):
    dp = [0] * (n + 1)
    dp[0], dp[1] = 0, 1
    for k in range(2, n+1):
        dp[k] = dp[k-1] + dp[k-2]
    return dp[n]"""
    yield "dynamic_programming", "negative-index", table, table.replace("range(2", "range(1")
    ways = table.replace("0, 1", "1, 1").replace("term(", "climb(")
    yield "dynamic_programming", "short-table", ways, ways.replace("(n + 1)", "n")

    # Distances from the top left, and a path-count table seeded only at
    # the origin. On a 2-by-2 grid the two rows must differ in each case.
    for name, body in (
        ("distances", "for i in range(m):\n        for j in range(n):\n            grid[i][j] = i + j"),
        ("origin", "grid[0][0] = 1"),
    ):
        grid = f"""def {name}(m, n):
    grid = [[0] * n for _ in range(m)]
    {body}
    return grid"""
        yield "dynamic_programming", name, grid, grid.replace(" for _ in range(m)]", "] * m")
