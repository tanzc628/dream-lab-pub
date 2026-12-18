"""Wall time of opted-in Python tools within a single script run."""
from collections import defaultdict
from contextlib import contextmanager, nullcontext
from functools import wraps
from itertools import count
from threading import local
from time import perf_counter_ns
import re

__all__ = ["stage"]
_active = None


def stage(name):
    """Mark a named interval. Outside the CLI this is a no-op."""
    if _active is None:
        return nullcontext()
    if not re.fullmatch(r"[\w.-]{1,80}", name):
        raise ValueError("Use a short public stage name without spaces or paths")
    return _active.span(name, is_stage=True)


def _merge(events):
    """Disjoint half-open intervals in script-relative nanoseconds."""
    result = []
    for start, end in sorted((e["start_ns"], e["end_ns"]) for e in events):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(result[-1][1], end))
        else:
            result.append((start, end))
    return result


def _duration(intervals):
    return sum(end - start for start, end in intervals)


def _overlap(left, right):
    i = j = total = 0
    while i < len(left) and j < len(right):
        a, b = left[i]
        c, d = right[j]
        total += max(0, min(b, d) - max(a, c))
        if b <= d:
            i += 1
        else:
            j += 1
    return total


def _summary(wall_ns, calls, stages, names):
    union = _merge(calls)
    tool_ns = _duration(union)
    by_name = defaultdict(list)
    for call in calls:
        by_name[call["name"]].append(call)
    tools = {}
    for name in names:
        group = by_name[name]
        tools[name] = dict(
            calls=len(group),
            errors=sum("error" in c for c in group),
            inclusive_ns=sum(c["end_ns"] - c["start_ns"] for c in group),
            exclusive_ns=sum(c["exclusive_ns"] for c in group),
            union_ns=_duration(_merge(group)),
        )

    by_stage = defaultdict(list)
    for span in stages:
        by_stage[span["name"]].append(span)
    stage_totals = {}
    for name, group in by_stage.items():
        intervals = _merge(group)
        stage_totals[name] = dict(
            spans=len(group), wall_ns=_duration(intervals), tool_ns=_overlap(union, intervals)
        )
    return dict(wall_ns=wall_ns, tool_ns=tool_ns,
                tool_share=tool_ns / wall_ns if wall_ns else None,
                tools=tools, stages=stage_totals)


class _Recorder:
    def __init__(self):
        self.calls = []
        self.stages = []
        self.threads = count()
        self.local = local()

    @contextmanager
    def span(self, name, is_stage=False):
        if not hasattr(self.local, "stack"):
            self.local.stack = []
            self.local.thread = next(self.threads)
        stack = self.local.stack
        event = dict(name=name, thread=self.local.thread)
        if is_stage:
            self.stages.append(event)
        else:
            self.calls.append(event)
            event["depth"] = len(stack)
            stack.append(event)
        event["start_ns"] = perf_counter_ns() - self.start_ns
        try:
            yield
        except BaseException as exc:
            event["error"] = type(exc).__name__
            raise
        finally:
            end = perf_counter_ns() - self.start_ns
            if not is_stage:
                duration = end - event["start_ns"]
                stack.pop()
                event["exclusive_ns"] = duration - event.pop("_children", 0)
                if stack:
                    parent = stack[-1]
                    parent["_children"] = parent.get("_children", 0) + duration
            event["end_ns"] = end

    def wrap(self, name, function):
        @wraps(function)
        def timed(*args, **kwargs):
            with self.span(name):
                return function(*args, **kwargs)
        return timed

    def finish(self, names):
        wall_ns = perf_counter_ns() - self.start_ns

        def completed(events):
            return [e.copy() for e in events if e.get("end_ns", wall_ns + 1) <= wall_ns]

        calls = completed(self.calls)
        stages = completed(self.stages)
        unfinished = len(self.calls) + len(self.stages) - len(calls) - len(stages)
        return dict(summary=_summary(wall_ns, calls, stages, names),
                    unfinished=unfinished, calls=calls, stage_spans=stages)
