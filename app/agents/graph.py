# app/agents/graph.py
from app.agents.models import SubTask


def get_ready_tasks(subtasks: list[SubTask], completed_ids: set[int]) -> list[tuple[int, SubTask]]:
    ready = []
    for i, task in enumerate(subtasks):
        if i in completed_ids:
            continue
        if all(dep in completed_ids for dep in task.depends_on):
            ready.append((i, task))
    return ready


def validate_graph(subtasks: list[SubTask]) -> None:
    """
    Kahn's algorithm — raises ValueError if the dependency graph has a cycle.
    Each subtask may have an optional `depends_on: list[int]` field (indexes).
    """
    n = len(subtasks)

    # Build adjacency list and in-degree count
    in_degree = [0] * n
    adjacency: list[list[int]] = [[] for _ in range(n)]

    for i, task in enumerate(subtasks):
        deps = getattr(task, "depends_on", [])
        for dep in deps:
            if dep < 0 or dep >= n:
                raise ValueError(f"Task {i} has invalid dependency index {dep}")
            adjacency[dep].append(i)
            in_degree[i] += 1

    # Start with all nodes that have no dependencies
    queue = [i for i in range(n) if in_degree[i] == 0]
    processed = 0

    while queue:
        node = queue.pop(0)
        processed += 1
        for neighbor in adjacency[node]:
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    if processed != n:
        raise ValueError(
            f"Cycle detected in task graph: only {processed}/{n} tasks could be resolved."
        )