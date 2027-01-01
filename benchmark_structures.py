"""Static review fixtures for graphs, lists, trees and numeric recursion."""


def _pair(pattern, slug, source, original, mutation):
    if source.count(original) != 1:
        raise ValueError(f"Ambiguous mutation in {slug}")
    return pattern, slug, source, source.replace(original, mutation)


def pairs():
    # Adjacency lists include sinks. A single edge 0 -> 1 must reach both nodes.
    yield _pair("bfs", "bfs-filter", """def reachable(graph, start):
    pending = [start]
    found = {start}
    while pending:
        vertex = pending.pop(0)
        for child in graph[vertex]:
            if child not in found:
                found.add(child)
                pending.append(child)
    return found
""", "child not in found", "child in found")

    # Marking the parent leaves the sink out of the count on 0 -> 1.
    yield _pair("bfs", "bfs-count", """def component_size(edges, root):
    visited = set([root])
    queue = [root]
    while queue:
        current = queue.pop(0)
        for other in edges[current]:
            if other in visited:
                continue
            queue.append(other)
            visited.add(other)
    return len(visited)
""", "visited.add(other)", "visited.add(current)")

    # The second hop on 0 -> 1 -> 2 needs vertex 1 in the queue.
    yield _pair("bfs", "bfs-target", """def can_reach(g, src, target):
    seen = {src}
    todo = [src]
    while todo:
        x = todo.pop(0)
        for y in g[x]:
            if y in seen:
                continue
            seen.add(y)
            todo.append(y)
    return target in seen
""", "todo.append(y)", "todo.append(x)")

    # Never recording neighbors allows a 1 -> 2 -> 1 cycle to run forever.
    yield _pair("bfs", "bfs-cycle", """def connected(graph, source):
    frontier: list = [source]
    processed: set = {source}
    while frontier:
        a = frontier.pop(0)
        for b in graph[a]:
            if b not in processed:
                frontier.append(b)
                processed.add(b)
    return len(processed) == len(graph)
""", "                processed.add(b)\n", "")

    # The local deque import is part of the submission. On 0 -> 1, 0 is known.
    yield _pair("bfs", "bfs-local-deque", """def other_stops(routes, origin):
    from collections import deque
    seen = {origin}
    queue = deque([origin])
    while queue:
        stop = queue.popleft()
        for dest in routes[stop]:
            if dest not in seen:
                seen.add(dest)
                queue.append(dest)
    return seen - {origin}
""", "dest not in seen", "stop not in seen")

    # On 0 -> 1 -> 2, distances must increase on every discovery.
    yield _pair("bfs", "bfs-distances", """def distances(graph, source):
    from collections import deque
    hops = {source: 0}
    queue = deque([source])
    while queue:
        u = queue.popleft()
        for v in graph[u]:
            if v not in hops:
                hops[v] = hops[u] + 1
                queue.append(v)
    return hops
""", "hops[u] + 1", "hops[source] + 1")

    # In-place flood fill, starting with an empty set. A back edge needs early marking.
    yield _pair("dfs", "dfs-postorder", """def flood(g, u, seen):
    if u in seen:
        return
    seen.add(u)
    for v in g[u]:
        flood(g, v, seen)
""", "    seen.add(u)\n    for v in g[u]:\n        flood(g, v, seen)",
                "    for v in g[u]:\n        flood(g, v, seen)\n    seen.add(u)")

    # Visiting the same parent on 0 -> 1 fails to include 1.
    yield _pair("dfs", "dfs-helper", """def explore(edges, first):
    marked = set()
    def visit(node):
        marked.add(node)
        for child in edges[node]:
            if child not in marked:
                visit(child)
    visit(first)
    return marked
""", "visit(child)", "visit(node)")

    # Start with an empty set. At 0 -> 1 the current node is already marked.
    yield _pair("dfs", "dfs-argument", """def collect(point, adj, reached):
    if point in reached:
        return
    reached.add(point)
    for step in adj[point]:
        collect(step, adj, reached)
""", "collect(step, adj, reached)", "collect(point, adj, reached)")

    # Returning a set of reachable vertices requires processing 1 on 0 -> 1 -> 2.
    yield _pair("dfs", "dfs-stack", """def descendants(g, parent):
    stack = [parent]
    known = {parent}
    while stack:
        item = stack.pop()
        for nxt in g[item]:
            if nxt not in known:
                stack.append(nxt)
                known.add(nxt)
    return known - {parent}
""", "stack.append(nxt)", "stack.append(item)")

    # A reversed skip guard filters out all new vertices, even on 0 -> 1.
    yield _pair("dfs", "dfs-continue", """def spans(adj, root):
    visited = {root}
    stack = [root]
    while stack:
        top = stack.pop()
        for neighbor in adj[top]:
            if neighbor in visited:
                continue
            visited.add(neighbor)
            stack.append(neighbor)
    return len(visited) == len(adj)
""", "neighbor in visited", "neighbor not in visited")

    # Marking on removal is safe with a guard. Skipping unseen nodes loses even the root.
    yield _pair("dfs", "dfs-pop-check", """def visit_order(graph, start):
    order = []
    seen = set()
    stack = [start]
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        order.append(cur)
        stack.extend(reversed(graph[cur]))
    return order
""", "cur in seen", "cur not in seen")

    # List nodes are truthy and end in None. A -> B has no cycle.
    yield _pair("linked_list", "list-speed", """def has_cycle(head):
    runner, walker = head, head
    while runner and runner.next:
        runner = runner.next.next
        walker = walker.next
        if runner is walker:
            return True
    return False
""", "runner.next.next", "runner.next")

    # Return the second middle on even lengths. A single node has no second link.
    yield _pair("linked_list", "list-middle", """def middle(first):
    mid = end = first
    while end is not None and end.next is not None:
        mid = mid.next
        end = end.next.next
    return mid
""", " and end.next is not None", "")

    # A saved pointer is wasted if the reversed link is followed on A -> B.
    yield _pair("linked_list", "list-save", """def reverse_chain(head):
    result = None
    while head is not None:
        successor = head.next
        head.next = result
        result = head
        head = successor
    return result
""", "head = successor", "head = head.next")

    # Atomic update versus losing B while reversing A -> B.
    yield _pair("linked_list", "list-parallel", """def backwards(start):
    prev, node = None, start
    while node:
        node.next, prev, node = prev, node, node.next
    return prev
""", "node.next, prev, node = prev, node, node.next",
                "node.next = prev\n        prev = node\n        node = node.next")

    # A -> B -> C lets slow.next exist even when fast.next no longer does.
    yield _pair("linked_list", "list-guard-owner", """def cycle_exists(root):
    slow = root
    fast = root
    while fast and fast.next:
        slow = slow.next
        fast = fast.next.next
        if fast is slow:
            return True
    return False
""", "while fast and fast.next", "while slow and slow.next")

    # An acyclic list A -> B must yield both values, including the tail.
    yield _pair("linked_list", "list-tail", """def values(head):
    out = []
    while head:
        out.append(head.val)
        head = head.next
    return out
""", "while head:", "while head and head.next:")

    # Binary tree nodes are truthy. A lone right child contributes to the count.
    yield _pair("binary_tree", "tree-size", """def size(root):
    if not root:
        return 0
    return 1 + size(root.left) + size(root.right)
""", "size(root.right)", "size(root.left)")

    # Even a leaf recurses forever when passed as its own right subtree.
    yield _pair("binary_tree", "tree-height", """def height(node):
    if node is None:
        return 0
    else:
        return max(height(node.left), height(node.right)) + 1
""", "height(node.right)", "height(node)")

    # Count missing links. A leaf has two, a parent with one left leaf has three.
    yield _pair("binary_tree", "tree-empty-links", """def missing_links(root):
    def count(tree):
        if tree is None:
            return 1
        return count(tree.right) + count(tree.left)
    return count(root)
""", "count(tree.left)", "count(tree.right)")

    # Depth of the first missing child. With only a left child, the answer is 1.
    yield _pair("binary_tree", "tree-first-gap", """def gap_depth(root):
    if root is None:
        return 0
    return 1 + min(gap_depth(root.left), gap_depth(root.right))
""", "gap_depth(root.right)", "gap_depth(root.left)")

    # A leaf of value 7 must sum to 7 without revisiting its parent.
    yield _pair("binary_tree", "tree-sum", """def subtree_sum(root):
    if not root:
        return 0
    return root.val + subtree_sum(root.left) + subtree_sum(root.right)
""", "subtree_sum(root.left)", "subtree_sum(root)")

    # On a right-only chain the two depths differ. The second assignment matters.
    yield _pair("binary_tree", "tree-temporaries", """def levels(root):
    if root is None:
        return 0
    left = levels(root.left)
    right = levels(root.right)
    return 1 + max(left, right)
""", "levels(root.right)", "levels(root.left)")

    # Numeric examples take small nonnegative integers. 2! requires calling with 1.
    yield _pair("recursion", "rec-factorial", """def factorial(n):
    if n <= 1:
        return 1
    return n * factorial(n - 1)
""", "n - 1", "n + 1")

    # A recursive branch can stall even when the first branch reaches its base.
    yield _pair("recursion", "rec-fibonacci", """def fib(k):
    if k < 2:
        return k
    return fib(k - 1) + fib(k - 2)
""", "k - 2", "k")

    # Distance to 10, clamped at zero. Starting at 9 should take just one step.
    yield _pair("recursion", "rec-up", """def to_ten(position):
    if 10 <= position:
        return 0
    else:
        return 1 + to_ten(position + 1)
""", "position + 1", "position - 1")

    # Even an initial zero needs its base case before the first call.
    yield _pair("recursion", "rec-early", """def triangular(n):
    if n == 0:
        return 0
    subtotal = triangular(n - 1)
    return subtotal + n
""", "    if n == 0:\n        return 0\n    subtotal = triangular(n - 1)",
                "    subtotal = triangular(n - 1)\n    if n == 0:\n        return 0")

    # Ceiling of n / 2. An unchanged input of one never reaches zero.
    yield _pair("recursion", "rec-zero-step", """def pairs_needed(n):
    if n <= 0:
        return 0
    rest = pairs_needed(n - 2)
    return 1 + rest
""", "n - 2", "n - 0")

    # Digit count for 10 should yield two. Recursing on 10 again stalls.
    yield _pair("recursion", "rec-digits", """def digit_count(num):
    return 1 if num < 10 else 1 + digit_count(num // 10)
""", "num // 10", "num")
