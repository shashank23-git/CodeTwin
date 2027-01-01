"""Paired loop implementations. Each mutation breaks the stated contract."""


def _pair(pattern, name, source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected a single edit site in {name}")
    return pattern, name, source, source.replace(old, new)


def pairs():
    # Sorted ascending. Looking up 6 in [2, 6] must keep the right half.
    yield _pair("binary_search", "exact-match", """\
def locate(values, key):
    lo, hi = 0, len(values) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if values[mid] == key:
            return mid
        if values[mid] < key:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1
""", "lo = mid + 1", "hi = mid - 1")

    # First insertion index. A singleton [3] with x=4 must terminate.
    yield _pair("binary_search", "left-insertion", """\
def insert_before(a, x):
    start = 0
    stop = len(a)
    while start < stop:
        i = start + (stop - start) // 2
        if a[i] < x:
            start = i + 1
        else:
            stop = i
    return start
""", "start = i + 1", "start = i")

    # Last value <= x. For [1, 5] and x=2, the upper midpoint must drop out.
    yield _pair("binary_search", "last-at-most", """\
def floor_index(a, x):
    left, right = 0, len(a) - 1
    while right > left:
        j = (left + right + 1) >> 1
        if x < a[j]:
            right = j - 1
        else:
            left = j
    return left if a and a[left] <= x else -1
""", "right = j - 1", "right = j")

    # Upper bound. On [2, 2, 7] the insertion position for 2 is 2.
    yield _pair("binary_search", "after-equals", """\
def insert_after(a, item):
    l, r = 0, len(a)
    while l < r:
        m = (l + r) // 2
        if a[m] <= item:
            l = m + 1
        else:
            r = m
    return l
""", "a[m] <= item", "a[m] < item")

    # A descending search needs reversed branch directions. Find 9 in [9, 5, 1].
    yield _pair("binary_search", "descending-match", """\
def contains_descending(numbers, query):
    low, high = 0, len(numbers) - 1
    while low <= high:
        pivot = (low + high) // 2
        if numbers[pivot] == query:
            return True
        elif numbers[pivot] < query:
            high = pivot - 1
        else:
            low = pivot + 1
    return False
""", "high = pivot - 1", "low = pivot + 1")

    # On [1, 3, 5] and x=1 the else branch has to preserve index 0.
    yield _pair("binary_search", "reverse-operands", """\
def index_of(a, x):
    high = len(a) - 1
    low = 0
    while high >= low:
        m = low + ((high - low) >> 1)
        if x == a[m]:
            return m
        elif x > a[m]:
            low = m + 1
        else:
            high = m - 1
    return None
""", "high = m - 1", "low = m + 1")

    # Longest unique substring of 'abbc' has length 2, not 3.
    yield _pair("sliding_window", "longest-unique", """\
def longest_unique(text):
    seen = set()
    left = 0
    best = 0
    for right, ch in enumerate(text):
        while ch in seen:
            seen.remove(text[left])
            left += 1
        seen.add(ch)
        best = max(best, right - left + 1)
    return best
""", "seen.remove(text[left])", "seen.remove(ch)")

    # 'abb' ends in the unique suffix 'b', not 'bb'.
    yield _pair("sliding_window", "unique-suffix", """\
def unique_suffix(word):
    letters, start = set(), 0
    for letter in word:
        while letter in letters:
            letters.discard(word[start])
            start += 1
        letters.add(letter)
    return word[start:]
""", "letters.discard(word[start])\n            start += 1",
                "start += 1\n            letters.discard(word[start])")

    # Count nonempty subarrays with distinct values. [1, 2, 2] has four.
    yield _pair("sliding_window", "count-distinct-runs", """\
def count_runs(nums):
    active = set()
    first, total = 0, 0
    for last in range(len(nums)):
        while nums[last] in active:
            active.remove(nums[first])
            first += 1
        active.add(nums[last])
        total += last - first + 1
    return total
""", "active.remove(nums[first])", "active.remove(nums[last])")

    # Return suffix lengths at each index. 'abb' gives [1, 2, 1].
    yield _pair("sliding_window", "prefix-widths", """\
def suffix_widths(s):
    marks = set()
    i, j = 0, 0
    widths = [0] * len(s)
    while j < len(s):
        c = s[j]
        while c in marks:
            marks.remove(s[i])
            i += 1
        marks.add(c)
        widths[j] = j - i + 1
        j += 1
    return widths
""", "marks.remove(s[i])\n            i += 1", "i += 1\n            marks.remove(s[i])")

    # The second 'a' in 'abba' must not send the left edge backwards.
    yield _pair("sliding_window", "last-position", """\
def longest_span(s):
    last = {}
    start, answer = 0, 0
    for end, c in enumerate(s):
        if c in last:
            start = max(start, last[c] + 1)
        last[c] = end
        answer = max(answer, end - start + 1)
    return answer
""", "max(start, last[c] + 1)", "last[c] + 1")

    # Fixed width, 1 <= k <= len(nums). For [2, 1, 5] and k=2, the maximum is 6.
    yield _pair("sliding_window", "fixed-total", """\
def max_total(nums, k):
    total = sum(nums[:k])
    best = total
    for i in range(k, len(nums)):
        total += nums[i]
        total -= nums[i - k]
        best = max(total, best)
    return best
""", "nums[i - k]", "nums[i - k + 1]")

    # First maximum index on nonempty input. [1, 3] must return 1, never -1.
    yield _pair("two_pointers", "keep-maximum", """\
def first_max(values):
    i, j = 0, len(values) - 1
    while i < j:
        if values[i] < values[j]:
            i += 1
        else:
            j -= 1
    return i
""", "i += 1", "i -= 1")

    # Return the first minimum index on nonempty input. [2, 2] tests the tie.
    yield _pair("two_pointers", "first-minimum", """\
def first_min(a):
    right = len(a) - 1
    left = 0
    while right > left:
        if a[right] < a[left]:
            left = left + 1
        else:
            right = right - 1
    return left
""", "right = right - 1", "right = right + 1")

    # Sorted input. Find distinct indices for sum 7 in [1, 3, 4].
    yield _pair("two_pointers", "sorted-sum", """\
def matching_pair(a, goal):
    l, r = 0, len(a) - 1
    while l < r:
        s = a[l] + a[r]
        if goal > s:
            l += 1
        elif s > goal:
            r -= 1
        else:
            return (l, r)
    return None
""", "l += 1", "l -= 1")

    # On sorted [2, 4, 7] and target 6, discard 7 before detecting 2 + 4.
    yield _pair("two_pointers", "discard-high", """\
def has_sum(nums, target):
    low, high = 0, len(nums) - 1
    while low < high:
        if nums[high] + nums[low] > target:
            high -= 1
        elif nums[high] + nums[low] < target:
            low += 1
        else:
            return True
    return False
""", "high -= 1", "high += 1")

    # Count index pairs with sum strictly below limit. [1, 3], limit=4 gives 0.
    yield _pair("two_pointers", "strict-limit", """\
def count_small_pairs(nums, limit):
    nums = sorted(nums)
    count = 0
    a, b = 0, len(nums) - 1
    while a < b:
        if nums[a] + nums[b] < limit:
            count += b - a
            a += 1
        else:
            b -= 1
    return count
""", "< limit", "<= limit")

    # A palindrome check must compare the innermost pair in 'abca'.
    yield _pair("two_pointers", "palindrome", """\
def symmetric(s):
    start, end = 0, len(s) - 1
    while start < end:
        if s[start] != s[end]:
            return False
        start += 1
        end -= 1
    return True
""", "start < end", "start + 1 < end")

    # Adjacent equal letters cancel. 'abba' reduces to the empty string.
    yield _pair("stack", "adjacent-cancel", """\
def reduce_pairs(text):
    chars = []
    for c in text:
        if chars and chars[-1] == c:
            chars.pop()
        else:
            chars.append(c)
    return ''.join(chars)
""", "chars and chars[-1] == c", "chars[-1] == c and chars")

    # Days to a strictly higher temperature. [17, 18] gives [1, 0].
    yield _pair("stack", "warmer-day", """\
def delays(temps):
    wait = [0] * len(temps)
    days: list[int] = []
    for i in range(len(temps)):
        while days and temps[i] > temps[days[-1]]:
            d = days.pop()
            wait[d] = i - d
        days.append(i)
    return wait
""", "days and temps[i]", "temps[i]")

    # Keep the rightmost visible buildings looking east. [3, 3] leaves index 1.
    yield _pair("stack", "east-view", """\
def skylines(heights):
    visible = []
    for i, h in enumerate(heights):
        while visible and heights[visible[-1]] <= h:
            visible.pop()
        visible.append(i)
    return visible
""", "visible and heights", "heights")

    # Collapse repeated tokens. [5, 5, 3] becomes [5, 3].
    yield _pair("stack", "collapse-runs", """\
def compress(tokens):
    output = []
    for token in tokens:
        if not output or token != output[-1]:
            output.append(token)
    return output
""", "not output or token != output[-1]", "token != output[-1] or not output")

    # A leading ')' is invalid and must return False without popping.
    yield _pair("stack", "balanced", """\
def balanced(s):
    opens = []
    for c in s:
        if c == '(':
            opens.append(c)
        elif not opens:
            return False
        else:
            opens.pop()
    return not opens
""", "elif not opens:\n            return False\n        ", "")

    # Previous strictly smaller element. Equal input [4, 4] gives [None, None].
    yield _pair("stack", "previous-smaller", """\
def previous_less(values):
    stack = []
    result = []
    for x in values:
        while stack and stack[-1] >= x:
            stack.pop()
        result.append(stack[-1] if stack else None)
        stack.append(x)
    return result
""", "stack[-1] >= x", "stack[-1] > x")
