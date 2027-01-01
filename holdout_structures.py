"""Independent examples, each with one input that distinguishes two solutions."""

from textwrap import dedent


class Node:
    def __init__(self, val, left=None, right=None, next=None):
        self.val = val
        self.left = left
        self.right = right
        self.next = next


def _chain(*values):
    head = None
    for val in reversed(values):
        head = Node(val, next=head)
    return head


def _pair(pattern, slug, source, old, new, args, expected):
    good = dedent(source).strip() + "\n"
    if good.count(old) != 1:
        raise ValueError(slug)
    return pattern, slug, good, good.replace(old, new), args, expected


def pairs():
    yield _pair(
        "dfs", "reachable_count",
        """
        def reachable_count(graph, start, visited=None):
            if visited is None:
                visited = set()
            if start in visited:
                return 0
            visited.add(start)
            total = 1
            for v in graph[start]:
                total += reachable_count(graph, v, visited)
            return total
        """,
        "graph, v, visited", "graph, v",
        ([[1, 2], [3], [3], []], 0), 4,
    )

    yield _pair(
        "dfs", "friend_groups",
        """
        def friend_groups(friends):
            seen = set()
            groups = 0
            for person in friends:
                if person in seen:
                    continue
                groups += 1
                stack = [person]
                while stack:
                    u = stack.pop()
                    if u in seen:
                        continue
                    seen.add(u)
                    stack.extend(friends[u])
            return groups
        """,
        "stack.extend(friends[u])", "stack.extend(friends[person])",
        ({"a": ["b"], "b": ["a", "c"], "c": ["b"], "d": []},), 2,
    )

    yield _pair(
        "dfs", "simple_routes",
        """
        def simple_routes(adj, src, dst, path=None):
            if path is None:
                path = []
            path.append(src)
            routes = []
            if src == dst:
                routes.append(path[:])
            else:
                for nxt in adj[src]:
                    if nxt not in path:
                        routes.extend(simple_routes(adj, nxt, dst, path))
            path.pop()
            return routes
        """,
        "routes.append(path[:])", "routes.append(path)",
        ([[1, 2], [0, 3], [1, 3], []], 0, 3),
        [[0, 1, 3], [0, 2, 1, 3], [0, 2, 3]],
    )

    yield _pair(
        "bfs", "fewest_hops",
        """
        def fewest_hops(graph, src, target):
            from collections import deque
            queue = deque([(src, 0)])
            seen = {src}
            while queue:
                node, hops = queue.popleft()
                if node == target:
                    return hops
                for child in graph[node]:
                    if child not in seen:
                        seen.add(child)
                        queue.append((child, hops + 1))
            return -1
        """,
        "queue.popleft()", "queue.pop()",
        ([[1, 2], [4], [3], [4], []], 0, 4), 2,
    )

    yield _pair(
        "bfs", "within_radius",
        """
        def within_radius(roads, home, radius):
            reached = {home}
            frontier = [home]
            for _ in range(radius):
                layer = []
                for place in frontier:
                    for neighbor in roads[place]:
                        if neighbor in reached:
                            continue
                        reached.add(neighbor)
                        layer.append(neighbor)
                frontier = layer
            return sorted(reached)
        """,
        "range(radius)", "range(radius + 1)",
        ([[1, 2], [0, 3], [0], [1, 4], [3]], 0, 2), [0, 1, 2, 3],
    )

    yield _pair(
        "bfs", "distance_to_zero",
        """
        def distance_to_zero(grid):
            from collections import deque
            rows, cols = len(grid), len(grid[0])
            dist = [[-1] * cols for _ in range(rows)]
            q = deque()
            for r in range(rows):
                for c in range(cols):
                    if grid[r][c] == 0:
                        q.append((r, c))
                        dist[r][c] = 0
            while q:
                r, c = q.popleft()
                for i, j in ((r-1, c), (r+1, c), (r, c-1), (r, c+1)):
                    if 0 <= i < rows and 0 <= j < cols and dist[i][j] == -1:
                        dist[i][j] = dist[r][c] + 1
                        q.append((i, j))
            return dist
        """,
        "j < cols", "j < rows",
        ([[0, 1, 1, 1], [1, 1, 0, 1]],), [[0, 1, 1, 2], [1, 1, 0, 1]],
    )

    yield _pair(
        "binary_tree", "leaf_count",
        """
        def leaf_count(root):
            if root is None:
                return 0
            if root.left is None and root.right is None:
                return 1
            return leaf_count(root.left) + leaf_count(root.right)
        """,
        "and root.right", "or root.right",
        (Node(9, Node(3, Node(2), Node(4))),), 2,
    )

    yield _pair(
        "binary_tree", "inorder_values",
        """
        def inorder_values(root):
            values = []
            stack = []
            curr = root
            while curr or stack:
                while curr:
                    stack.append(curr)
                    curr = curr.left
                curr = stack.pop()
                values.append(curr.val)
                curr = curr.right
            return values
        """,
        "while curr or stack", "while curr and stack",
        (Node(5, Node(8, right=Node(2)), Node(3)),), [8, 2, 5, 3],
    )

    yield _pair(
        "binary_tree", "bst_valid",
        """
        def bst_valid(root, lo=float('-inf'), hi=float('inf')):
            if not root:
                return True
            if not lo < root.val < hi:
                return False
            return (bst_valid(root.left, lo, root.val)
                    and bst_valid(root.right, root.val, hi))
        """,
        "root.left, lo, root.val", "root.left, float('-inf'), root.val",
        (Node(6, Node(1), Node(10, Node(5), Node(12))),), False,
    )

    yield _pair(
        "linked_list", "middle_value",
        """
        def middle_value(head):
            # For even lengths use the second middle node.
            if not head:
                return None
            slow = head
            fast = head
            while fast and fast.next:
                fast = fast.next.next
                slow = slow.next
            return slow.val
        """,
        "fast = head", "fast = head.next",
        (_chain(12, 7, 4, 9),), 4,
    )

    yield _pair(
        "linked_list", "kth_from_tail",
        """
        def kth_from_tail(head, k):
            # k = 1 means the last node
            if k < 1:
                return None
            ahead = head
            for _ in range(k):
                if ahead is None:
                    return None
                ahead = ahead.next
            curr = head
            while ahead:
                curr = curr.next
                ahead = ahead.next
            return curr.val
        """,
        "range(k)", "range(k - 1)",
        (_chain(1, 6, 8, 5, 11), 3), 8,
    )

    yield _pair(
        "linked_list", "cycle_length",
        """
        def cycle_length(head):
            positions = {}
            index = 0
            node = head
            while node is not None:
                if node in positions:
                    return index - positions[node]
                positions[node] = index
                index += 1
                node = node.next
            return 0
        """,
        "index - positions[node]", "index - positions[node] + 1",
        (_loop_fixture(),), 3,
    )

    yield _pair(
        "dynamic_programming", "best_loot",
        """
        def best_loot(houses):
            two_back = last = 0
            for money in houses:
                best = max(last, two_back + money)
                two_back = last
                last = best
            return last
        """,
        "two_back = last\n", "two_back = best\n",
        ([2, 9, 4, 7, 3],), 16,
    )

    yield _pair(
        "dynamic_programming", "pack_once",
        """
        def pack_once(weights, scores, limit):
            dp = [0] * (limit + 1)
            for w, score in zip(weights, scores):
                for space in range(limit, w - 1, -1):
                    dp[space] = max(dp[space], score + dp[space - w])
            return dp[limit]
        """,
        "range(limit, w - 1, -1)", "range(w, limit + 1)",
        ([2, 3, 5], [5, 6, 9], 6), 11,
    )

    yield _pair(
        "dynamic_programming", "lcs_length",
        """
        def lcs_length(a, b):
            dp = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
            for i, x in enumerate(a, 1):
                for j, y in enumerate(b, 1):
                    if x == y:
                        dp[i][j] = dp[i-1][j-1] + 1
                    else:
                        dp[i][j] = max(dp[i-1][j], dp[i][j-1])
            return dp[-1][-1]
        """,
        "dp[i-1][j-1] + 1", "dp[i][j-1] + 1",
        ("cat", "ccaatt"), 3,
    )

    yield _pair(
        "recursion", "digit_total",
        """
        def digit_total(n):
            n = abs(n)
            if n < 10:
                return n
            return n % 10 + digit_total(n // 10)
        """,
        "return n\n", "return 0\n",
        (-7031,), 11,
    )

    yield _pair(
        "recursion", "flatten_lists",
        """
        def flatten_lists(seq):
            result = []
            for item in seq:
                if isinstance(item, list):
                    result.extend(flatten_lists(item))
                else:
                    result.append(item)
            return result
        """,
        "result.extend", "result.append",
        ([1, [2, [3], 4], [], 5],), [1, 2, 3, 4, 5],
    )

    yield _pair(
        "recursion", "int_power",
        """
        def int_power(x, n):
            if n == 0:
                return 1
            if n < 0:
                return 1 / int_power(x, -n)
            half = int_power(x, n // 2)
            if n % 2:
                return x * half * half
            return half * half
        """,
        "return x * half * half", "return x * half",
        (3, 7), 2187,
    )


def _loop_fixture():
    head = _chain(2, 3, 5, 7)
    head.next.next.next.next = head.next
    return head
