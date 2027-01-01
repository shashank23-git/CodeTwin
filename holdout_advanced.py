"""Independent solution pairs with a distinguishing input and an exact answer."""


def pairs():
    good = """def keypad(digits):
    letters = {'2': 'abc', '3': 'def', '4': 'ghi', '5': 'jkl',
               '6': 'mno', '7': 'pqrs', '8': 'tuv', '9': 'wxyz'}
    answers = []
    path = []

    def visit(pos):
        if pos == len(digits):
            answers.append(''.join(path))
            return
        for c in letters[digits[pos]]:
            path.append(c)
            visit(pos + 1)
            path.pop()

    if digits:
        visit(0)
    return answers
"""
    bad = good.replace("            path.pop()\n", "")
    yield ("backtracking", "keypad", good, bad, ("23",),
           ["ad", "ae", "af", "bd", "be", "bf", "cd", "ce", "cf"])

    good = """def count_queens(n):
    cols = set()
    rising, falling = set(), set()

    def place(r):
        if r == n:
            return 1
        ways = 0
        for c in range(n):
            a, b = r + c, r - c
            if c in cols or a in rising or b in falling:
                continue
            cols.add(c)
            rising.add(a)
            falling.add(b)
            ways += place(r + 1)
            cols.remove(c)
            rising.remove(a)
            falling.remove(b)
        return ways

    return place(0)
"""
    bad = good.replace("r + c, r - c", "r + c, r + c")
    yield ("backtracking", "queens", good, bad, (4,), 2)

    good = """def unique_bundles(prices, budget):
    prices = sorted(prices)
    result = []

    def search(start, remaining, taken):
        if remaining == 0:
            result.append(taken)
            return
        for j in range(start, len(prices)):
            cost = prices[j]
            if cost > remaining:
                break
            if j > start and cost == prices[j - 1]:
                continue
            search(j + 1, remaining - cost, taken + [cost])

    search(0, budget, [])
    return result
"""
    bad = good.replace("j > start", "j > 0")
    yield ("backtracking", "bundles", good, bad, ([4, 2, 2, 3, 2, 1], 5),
           [[1, 2, 2], [1, 4], [2, 3]])

    good = """def window_max(nums, k):
    from collections import deque
    q = deque()
    out = []
    for i in range(len(nums)):
        if q and q[0] <= i - k:
            q.popleft()
        while q and nums[q[-1]] <= nums[i]:
            q.pop()
        q.append(i)
        if i >= k - 1:
            out.append(nums[q[0]])
    return out
"""
    bad = good.replace("q[0] <= i - k", "q[0] < i - k")
    yield ("monotonic_queue", "maxima", good, bad, ([8, 1, 4, 2, 6], 3), [8, 4, 6])

    good = """def trailing_lows(readings, width):
    from collections import deque
    candidates = deque()
    result = []
    for t, value in enumerate(readings):
        while candidates and candidates[-1][0] > value:
            candidates.pop()
        candidates.append((value, t))
        if candidates[0][1] < t - width + 1:
            candidates.popleft()
        result.append(candidates[0][0])
    return result
"""
    bad = good.replace("while candidates", "if candidates")
    yield ("monotonic_queue", "lows", good, bad, ([3, 5, 7, 1, 8], 4), [3, 3, 3, 1, 1])

    good = """def best_jump_score(points, reach):
    from collections import deque
    scores = [points[0]]
    best = deque([0])
    for idx, reward in enumerate(points[1:], 1):
        while best[0] < idx - reach:
            best.popleft()
        current = reward + scores[best[0]]
        scores.append(current)
        while best and scores[best[-1]] < current:
            best.pop()
        best.append(idx)
    return scores[-1]
"""
    bad = good.replace("reward + scores[best[0]]", "reward + scores[best[-1]]")
    yield ("monotonic_queue", "jumps", good, bad, ([5, -8, 4, 2], 2), 11)

    good = """def max_sessions(intervals):
    count = 0
    free = float('-inf')
    for begin, finish in sorted(intervals, key=lambda x: x[1]):
        if begin >= free:
            count += 1
            free = finish
    return count
"""
    bad = good.replace("lambda x: x[1]", "lambda x: x[0]")
    yield ("greedy", "sessions", good, bad, ([(0, 10), (1, 3), (4, 6), (6, 9)],), 3)

    good = """def fewest_boats(weights, limit):
    people = sorted(weights)
    low, high = 0, len(people) - 1
    boats = 0
    while low <= high:
        if people[low] + people[high] <= limit:
            low += 1
        high -= 1
        boats += 1
    return boats
"""
    bad = good.replace("while low <= high:", "while low < high:")
    yield ("greedy", "boats", good, bad, ([4, 1, 2], 5), 2)

    good = """def circuit_start(gas, costs):
    start = balance = total = 0
    for i, (supply, cost) in enumerate(zip(gas, costs)):
        total += supply - cost
        balance += supply - cost
        if balance < 0:
            start = i + 1
            balance = 0
    return start if total >= 0 else -1
"""
    bad = good.replace("if total >= 0", "if balance >= 0")
    yield ("greedy", "circuit", good, bad, ([1, 1, 4], [4, 2, 2]), -1)

    good = """def kth_biggest(values, k):
    import heapq
    top = []
    for value in values:
        heapq.heappush(top, value)
        if len(top) > k:
            heapq.heappop(top)
    return top[0]
"""
    bad = good.replace("len(top) > k", "len(top) >= k")
    yield ("heap", "rank", good, bad, ([12, 4, 7, 9, 6], 3), 7)

    good = """def joining_cost(lengths):
    from heapq import heapify, heappop, heappush
    ropes = list(lengths)
    heapify(ropes)
    total = 0
    while len(ropes) > 1:
        combined = heappop(ropes) + heappop(ropes)
        total += combined
        heappush(ropes, combined)
    return total
"""
    bad = good.replace("    heapify(ropes)\n", "")
    yield ("heap", "ropes", good, bad, ([8, 1, 2, 4],), 25)

    good = """def merge_sorted(rows):
    import heapq as h
    pending = [(row[0], i, 0) for i, row in enumerate(rows) if row]
    h.heapify(pending)
    merged = []
    while pending:
        item, i, j = h.heappop(pending)
        merged.append(item)
        j += 1
        if j < len(rows[i]):
            h.heappush(pending, (rows[i][j], i, j))
    return merged
"""
    bad = good.replace("h.heappush(pending, (rows[i][j], i, j))", "pending.append((rows[i][j], i, j))")
    yield ("heap", "merge", good, bad, ([[1, 2, 6], [], [4, 7], [3]],), [1, 2, 3, 4, 6, 7])

    good = """def inclusive_totals(data, queries):
    prefix = [0]
    for x in data:
        prefix.append(prefix[-1] + x)
    return [prefix[right + 1] - prefix[left] for left, right in queries]
"""
    bad = good.replace("prefix[right + 1]", "prefix[right]")
    yield ("prefix_sum", "totals", good, bad, ([7, -4, 2, 9], [(0, 2), (1, 1), (2, 3)]), [5, -4, 11])

    good = """def count_segments(nums, target):
    from collections import defaultdict
    seen = defaultdict(int)
    seen[0] = 1
    ans = running = 0
    for num in nums:
        running += num
        ans += seen[running - target]
        seen[running] += 1
    return ans
"""
    bad = good.replace("seen[running] += 1", "seen[running] = 1")
    yield ("prefix_sum", "segments", good, bad, ([2, -2, 2, 0], 2), 5)

    good = """def longest_balanced(bits):
    first = {0: -1}
    delta = best = 0
    for i, bit in enumerate(bits):
        delta += 1 if bit else -1
        first.setdefault(delta, i)
        best = max(best, i - first[delta])
    return best
"""
    bad = good.replace("first = {0: -1}", "first = {}")
    yield ("prefix_sum", "balanced", good, bad, ([1, 1, 0, 1, 0, 0],), 6)
