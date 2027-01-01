"""Independent loop examples. Each pair differs at one source location."""


def _pair(pattern, slug, source, original, replacement, args, expected):
    if source.count(original) != 1:
        raise ValueError(slug)
    return pattern, slug, source, source.replace(original, replacement), args, expected


def pairs():
    """Yield pattern, slug, correct source, faulty source, arguments and result."""
    yield _pair(
        "binary_search", "ticket",
        """def find_ticket(tickets, wanted):
    low = 0
    high = len(tickets) - 1
    while low <= high:
        mid = (low + high) // 2
        if tickets[mid] == wanted:
            return mid
        if tickets[mid] < wanted:
            low = mid + 1
        else:
            high = mid - 1
    return -1
""",
        "low <= high", "low < high",
        ([11, 14, 19, 22, 30, 53], 53), 5,
    )
    yield _pair(
        "binary_search", "first_ge",
        """def first_at_least(scores, cutoff):
    start, stop = 0, len(scores)
    while start < stop:
        pos = start + (stop - start) // 2
        if scores[pos] < cutoff:
            start = pos + 1
        else:
            stop = pos
    return start
""",
        "scores[pos] < cutoff", "scores[pos] <= cutoff",
        ([20, 25, 25, 25, 36], 25), 1,
    )
    yield _pair(
        "binary_search", "packing",
        """def smallest_box_size(piles, box_limit):
    left, right = 1, max(piles)
    while left < right:
        size = (left + right) // 2
        boxes = sum((n + size - 1) // size for n in piles)
        if boxes > box_limit:
            left = size + 1
        else:
            right = size
    return left
""",
        "(n + size - 1) // size", "n // size",
        ([5, 8, 11], 7), 4,
    )

    yield _pair(
        "sliding_window", "sales",
        """def best_sales(sales, days):
    total = sum(sales[:days])
    best = total
    for i in range(days, len(sales)):
        total += sales[i]
        total -= sales[i - days]
        if total > best:
            best = total
    return best
""",
        "sales[i - days]", "sales[i - days + 1]",
        ([1, 7, 3, 9, 2], 3), 19,
    )
    yield _pair(
        "sliding_window", "budget",
        """def longest_affordable_run(costs, budget):
    start = spent = longest = 0
    for end, cost in enumerate(costs):
        spent += cost
        while spent > budget:
            spent -= costs[start]
            start += 1
        longest = max(longest, end - start + 1)
    return longest
""",
        "spent > budget", "spent >= budget",
        ([6, 2, 1, 4, 5], 7), 3,
    )
    yield _pair(
        "sliding_window", "unique",
        """def longest_unique(text):
    last_seen = {}
    left = 0
    best = 0
    for right, letter in enumerate(text):
        if letter in last_seen:
            left = max(left, last_seen[letter] + 1)
        last_seen[letter] = right
        best = max(best, right + 1 - left)
    return best
""",
        "max(left, last_seen[letter] + 1)", "last_seen[letter] + 1",
        ("cabbaec",), 4,
    )

    yield _pair(
        "two_pointers", "mirror",
        """def is_mirrored(word):
    i = 0
    j = len(word) - 1
    while i < j:
        if word[i] != word[j]:
            return False
        i += 1
        j -= 1
    return True
""",
        "i < j", "i + 1 < j",
        ("abdcba",), False,
    )
    yield _pair(
        "two_pointers", "common",
        """def common_sorted(a, b):
    common = []
    x, y = 0, 0
    while x < len(a) and y < len(b):
        if a[x] < b[y]:
            x += 1
        elif b[y] < a[x]:
            y += 1
        else:
            common.append(a[x])
            x += 1
            y += 1
    return common
""",
        "elif b[y] < a[x]:\n            y += 1",
        "elif b[y] < a[x]:\n            x += 1",
        ([2, 4, 7, 10], [1, 2, 5, 7]), [2, 7],
    )
    yield _pair(
        "two_pointers", "squares",
        """def sorted_squares(nums):
    result = [0] * len(nums)
    lo, hi = 0, len(nums) - 1
    for slot in reversed(range(len(nums))):
        if abs(nums[lo]) > abs(nums[hi]):
            result[slot] = nums[lo] ** 2
            lo += 1
        else:
            result[slot] = nums[hi] ** 2
            hi -= 1
    return result
""",
        "abs(nums[lo])", "nums[lo]",
        ([-8, -1, 0, 3, 5],), [0, 1, 9, 25, 64],
    )

    yield _pair(
        "stack", "brackets",
        """def balanced(s):
    stack = []
    for c in s:
        if c == '(':
            stack.append(c)
        elif c == ')':
            if not stack:
                return False
            stack.pop()
    return len(stack) == 0
""",
        "return len(stack) == 0", "return True",
        ("(()()",), False,
    )
    yield _pair(
        "stack", "backspace",
        """def typed_text(keys):
    chars = []
    for key in keys:
        if key != '#':
            chars.append(key)
        elif chars:
            chars.pop()
    return ''.join(chars)
""",
        "chars.pop()", "chars.pop(0)",
        ("pea#n",), "pen",
    )
    yield _pair(
        "stack", "warmer",
        """def wait_for_warmer(temps):
    waiting = []
    days = [0] * len(temps)
    for today, temp in enumerate(temps):
        while waiting and temps[waiting[-1]] < temp:
            prev = waiting.pop()
            days[prev] = today - prev
        waiting.append(today)
    return days
""",
        "while waiting", "if waiting",
        ([17, 15, 14, 19, 18],), [3, 2, 1, 0, 0],
    )

    yield _pair(
        "pair_search", "indices",
        """def two_indices(nums, goal):
    for i in range(len(nums)):
        for j in range(i + 1, len(nums)):
            if nums[i] + nums[j] == goal:
                return (i, j)
    return None
""",
        "range(i + 1, len(nums))", "range(i, len(nums))",
        ([5, 3, 8, 7], 10), (1, 3),
    )
    yield _pair(
        "pair_search", "gift_card",
        """def can_spend_exactly(prices, amount):
    seen = set()
    for price in prices:
        other = amount - price
        if other in seen:
            return True
        seen.add(price)
    return False
""",
        "if other in seen:", "if other in seen and other != price:",
        ([7, 4, 3, 4], 8), True,
    )
    yield _pair(
        "pair_search", "count_sums",
        """def count_pairs(numbers, target):
    freq = {}
    pairs = 0
    for n in numbers:
        pairs += freq.get(target - n, 0)
        freq[n] = freq.get(n, 0) + 1
    return pairs
""",
        "freq[n] = freq.get(n, 0) + 1", "freq[n] = 1",
        ([2, 2, 6, 6, 4, 4], 8), 5,
    )
