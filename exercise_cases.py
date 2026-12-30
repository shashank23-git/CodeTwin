"""Small deterministic counterexamples and feedback for guided Python exercises."""


CASES = {
    "binary_search": [
        ([1, 3, 5, 7, 9], 7), ([2, 4, 6, 8], 2), ([2, 4, 6, 8], 8),
        ([1, 3, 5], 4), ([5], 5), ([5], 2), ([], 3), ([-8, -4, -1, 0], -4),
        ([0, 2, 2, 2, 4], 2), ([2, 3], 5), ([0, 1], 0), ([-2, -1, 0, 1], 0),
    ],
    "valid_parentheses": [
        ("()",), ("()[]{}",), ("{[()]}",), ("(]",), ("([)]",), (")(",),
        ("(()",), ("[]]",), ("",), ("[{}([])]",),
        ("{(})",), ("{{",), ("((()))",), ("[]][[]",),
    ],
    "is_palindrome": [
        ("racecar",), ("hello",), ("abba",), ("Level",), ("a b a!",),
        ("A man, a plan, a canal: Panama",), ("0P",), ("12,21",), (" .!",), ("",),
        ("abca",), ("abcxba",), ("x1y2x",),
    ],
    "max_subarray": [
        ([-2, 1, -3, 4, -1, 2, 1, -5, 4],), ([-4, -2, -7],), ([5],),
        ([-8],), ([0, 0],), ([1, 2, 3],), ([5, -10, 6],), ([-3, 1, 2, 6],),
        ([7, 2, -20],), ([4, -1, 4],),
        ([-10000, -2000, -5000],), ([-6, 4, -7],), ([-5, 0, -3],),
    ],
    "move_zeroes": [
        ([0, 1, 0, 3, 12],), ([1, 0, 0, -2, 4],), ([0, 0, 0],), ([3, 2, 1],),
        ([],), ([0],), ([5],), ([2, 0, 2, 0, 1],), ([0, 0, 7],), ([4, 3, 0],),
        ([0, 1, 0],), ([3, 0, -2, 0, 4, 0, 0],),
    ],
    "contains_duplicate": [
        ([1, 2, 3, 1],), ([1, 2, 3, 4],), ([4, 4],), ([],), ([-1],),
        ([-2, 0, -2],), ([0, 1, 0],), ([3, 3, 3],), ([1, -1, 0],), ([5, 5, 3, 2],),
        ([7, 4, 9, 4],), ([0, -1, -1, 8],),
    ],
    "daily_temperatures": [
        ([70, 70, 71],), ([73, 74, 75, 71, 69, 72, 76, 73],), ([30],),
        ([100, 90, 80, 70],), ([45, 45, 45],), ([30, 40, 50, 60],),
        ([60, 55, 50, 65],), ([77, 70, 77, 80],), ([35, 32, 33, 34, 36],),
        ([30, 100],), ([100, 30, 100, 30, 100],), ([61, 60, 63, 62, 63, 64],),
    ],
    "length_of_longest_substring": [
        ("abba",), ("",), ("a",), ("bbbbb",), ("abcabcbb",), ("pwwkew",),
        ("dvdf",), ("tmmzuxt",), ("aA1!",), ("a b a",), (" ",), ("abcadeaa",),
    ],
}


def _expected(name, args):
    data = args[0]
    if name == "binary_search":
        return [i for i, item in enumerate(data) if item == args[1]] or [-1]
    if name == "valid_parentheses":
        remaining = data
        while remaining:
            reduced = remaining.replace("()", "").replace("[]", "").replace("{}", "")
            if reduced == remaining:
                return False
            remaining = reduced
        return True
    if name == "is_palindrome":
        letters = "".join(c for c in data if c.isalnum()).casefold()
        return letters == letters[::-1]
    if name == "max_subarray":
        # Exhaustive oracle for the small inputs, independent of student strategy.
        return max(sum(data[i:j]) for i in range(len(data)) for j in range(i + 1, len(data) + 1))
    if name == "move_zeroes":
        return [v for v in data if v != 0] + [0] * data.count(0)
    if name == "contains_duplicate":
        return len(set(data)) < len(data)
    # Exhaustive checks over small inputs do not rely on a particular stack
    # or sliding-window implementation in the student's submission.
    if name == "daily_temperatures":
        return [next((j - i for j in range(i + 1, len(data)) if data[j] > temp), 0)
                for i, temp in enumerate(data)]
    if name == "length_of_longest_substring":
        return max((end - start for start in range(len(data)) for end in range(start + 1, len(data) + 1)
                    if len(set(data[start:end])) == end - start), default=0)
    raise ValueError("Unknown exercise")


def _search_hints(nums, target, got):
    if type(got) is not int:
        clue = ("Can a yes or no answer tell the caller where the target occurred?"
                if type(got) is bool else "Does every exit path return an integer position or the missing marker?")
        return ("index_type", "What kind of result does the caller need?", clue)
    if not nums or target not in nums:
        return ("missing_target", "Is the target present anywhere in this input?",
                "What should the search report when no positions remain to check?")
    if target == 0 and got == -1:
        return ("zero_target", "Is zero a valid value to search for here?",
                "Does a truth check discard a zero target or an index of zero?")
    if got == target:
        return ("value_instead_of_index", "Did you return the target or its position?",
                "Which zero-based position in the original list contains that value?")
    if target in (nums[0], nums[-1]):
        return ("search_boundary", "Did the search examine both ends of the list?",
                "What happens when only one possible position remains?")
    return ("search_interval", "Which positions can still contain the target after the first comparison?",
            "Does each update keep the correct half and make progress?")


def _bracket_hints(text, expected):
    if not text:
        return ("empty_brackets", "What remains unmatched in an empty string?",
                "Can an empty sequence contain a mismatched pair?")
    if expected:
        return ("balanced_brackets", "Which pairs form complete groups here?",
                "After each group closes, which opening brackets are still waiting?")
    # Locate the first mismatch. Equal totals alone can hide an early closer.
    partners = {")": "(", "]": "[", "}": "{"}
    openings = []
    for index, bracket in enumerate(text):
        if bracket in "([{":
            openings.append(bracket)
        elif not openings:
            return ("unexpected_closer", "Which closing bracket has no opening partner?",
                    f"At index {index}, is there an earlier opening bracket still waiting?")
        elif openings.pop() != partners[bracket]:
            return ("bracket_order", "Do the matching brackets close in the right order?",
                    f"At index {index}, which opening bracket was most recently left unmatched?")
    return ("unclosed_bracket", "Are any opening brackets still waiting at the end?",
            "Is checking each closing bracket enough to validate the whole string?")


def _temperature_hints(data, got, expected):
    if type(got) is not list or any(type(days) is not int for days in got):
        return ("return_type", "What kind of result should each day contribute?",
                "Does the function return a list of integer waiting times for all days?")
    if len(got) != len(data):
        return ("result_length", "How many days were in the input?",
                "Is there a result for every day, even those still waiting at the end?")
    i = next(k for k, wait in enumerate(got) if wait != expected[k])
    j = i + got[i]
    if i < j < len(data) and data[j] == data[i]:
        return ("equal_temperature", "Can an equally hot day end the wait?",
                f"Indices {i} and {j} both have temperature {data[i]}. What comparison ended this wait?")
    if expected[i] == 0:
        return ("no_warmer_day", f"Is there any warmer day after index {i}?",
                "What waiting time represents a day whose temperature is never exceeded?")
    if i < j < len(data) and data[j] > data[i]:
        return ("skipped_warmer_day", f"Which later day first exceeds the temperature at index {i}?",
                f"Is any temperature between indices {i} and {j} already warmer than {data[i]}?")
    return ("warmer_distance", f"How long should the day at index {i} wait?",
            "Does the result count days from the starting position to the first warmer day?")


def _substring_hints(text, got, expected):
    if not text:
        return ("empty_window", "How many characters can you choose from an empty string?",
                "What value survives if the loop never runs?")
    if not 1 <= got <= len(text):
        return ("window_length", "Can a nonempty string have that longest substring length?",
                "How many characters does a window contain if both ends refer to the same position?")
    if got > expected:
        return ("repeated_window", "Can you find a contiguous stretch of that length without a repeated character?",
                "When an older occurrence is already outside the current window, should the left edge move backward?")
    return ("missed_window", "Did you keep the longest valid stretch seen anywhere in the string?",
            "When a character repeats, which characters from the previous stretch can still be used?")


def _hints(name, args, got, after, expected):
    data = args[0]
    if name == "binary_search":
        return _search_hints(data, args[1], got)
    if name == "daily_temperatures":
        return _temperature_hints(data, got, expected)
    if name == "move_zeroes":
        if got is not None:
            return ("in_place_return", "Should this function return a list or change the supplied one?",
                    "What should the caller receive as the return value after an in-place update?")
        if len(after[0]) != len(data) or not all(type(x) is int for x in after[0]) or sorted(after[0]) != sorted(data):
            return ("preserve_elements", "Did any number disappear or get duplicated?",
                    "Which original value was first overwritten before it was kept?")
        if [x for x in after[0] if x] != [x for x in data if x]:
            return ("relative_order", "Did two nonzero values switch places?",
                    "What order do the nonzero values have when you read the original list left to right?")
        first = after[0].index(0)
        later = next(i for i in range(first + 1, len(data)) if after[0][i] != 0)
        return ("zero_position", "After the call, are all zeroes together at the end of the supplied list?",
                f"Why does the caller still see a zero at index {first} before a nonzero value at index {later}?")
    if type(got) is not type(expected):
        return ("return_type", "What type of result does this task require?",
                "Does every path through your function return that type?")
    if name == "length_of_longest_substring":
        return _substring_hints(data, got, expected)
    if name == "valid_parentheses":
        return _bracket_hints(data, expected)
    if name == "is_palindrome":
        if any(c.isdigit() for c in data):
            return ("palindrome_digits", "Which digits belong in the comparison?",
                    "Could ignoring numbers change the result for this input?")
        if not any(c.isalnum() for c in data):
            return ("empty_palindrome", "How many letters or digits remain here?",
                    "Can there be a mismatch if there are no characters to compare?")
        if any(not c.isalnum() for c in data):
            return ("palindrome_punctuation", "Which punctuation or spaces appear in this input?",
                    "What are the first and last characters that actually count?")
        if not expected:
            text = data.casefold()
            index = next(i for i, c in enumerate(text) if c != text[-i-1])
            return ("mirror_positions", "Did you check every mirrored pair before returning?",
                    f"Which characters are at positions {index} and {len(text)-index-1} after ignoring case?")
        if data != data.casefold():
            return ("palindrome_case", "Should uppercase and lowercase versions of a letter match?",
                    "Which comparison changes if you ignore letter case?")
        return ("mirror_positions", "Which characters are opposite each other?",
                "Did the comparison reach every mirrored pair before returning?")
    if name == "max_subarray":
        if max(data) < 0:
            if got and got > max(data):
                return ("range_initialization", "Can any nonempty range beat every value in this negative list?",
                        f"Could the initial best sum of your search leave {got} as an unreachable result?")
            return ("nonempty_range", "What happens when every number is negative?",
                    "Which single value gives the best starting candidate here?")
        if len(data) == 1:
            return ("single_item", "Which nonempty ranges exist in a one-item list?",
                    "Does your initial result include the first value even when no loop runs?")
        if got == sum(x for x in data if x > 0):
            return ("contiguous_range", "Did your sum skip any elements between the two endpoints?",
                    "Which negative values lie between the positive numbers you selected?")
        return ("best_range", "Which running total was highest before the final element?",
                "At each position, would starting a new range beat extending the previous one?")
    if len(data) < 2:
        return ("too_few_items", "How many positions are available in this list?",
                "Can one position provide evidence of a repeat?")
    if expected and data.count(data[0]) == 1:
        return ("interior_duplicate", "Could a repeated value appear entirely after the first position?",
                "Which positions have you compared with one another after moving past the first number?")
    if expected:
        return ("duplicate_distance", "Do equal values have to be next to each other?",
                "Did the first comparison decide the result before later values were checked?")
    return ("distinct_positions", "Did you compare a position with itself?",
            "Can you point to two different positions that contain exactly the same number?")


def assess(name, args, got, after, error):
    """Report a display answer and two progressive questions for the first failure."""
    expected = _expected(name, args)
    if name == "binary_search":
        display = str(expected[0]) if len(expected) == 1 else f"any index in {expected}"
        ok = type(got) is int and got in expected
    elif name == "move_zeroes":
        display = f"None with nums={expected}"
        ok = (got is None and len(after[0]) == len(expected)
              and all(type(x) is int for x in after[0]) and after[0] == expected)
    elif name == "daily_temperatures":
        display = str(expected)
        ok = (type(got) is list and len(got) == len(expected)
              and all(type(x) is int for x in got) and got == expected)
    else:
        display = str(expected)
        ok = type(got) is type(expected) and got == expected
    if error is not None:
        return (False, display, "runtime_error", f"Which operation raised {error} for this input?",
                "At the last traced line, what assumption about the input might fail?")
    if ok:
        return True, display, "passed", "", ""
    return False, display, *_hints(name, args, got, after, expected)
