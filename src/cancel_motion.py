"""Retain observed head totals across a trailing cancellation retract.

The printer's final counter selects an actually observed motion boundary. No
length is invented, scaled, or assigned to a head from the aggregate alone.
Only a recent retract-only suffix may be excluded; any forward move invalidates
earlier candidates. This is a consistency check, not a physical measurement.
"""
from collections import deque
import math

class CancellationMotionWindow:
    def __init__(self):
        self.retract_prefixes = deque(maxlen=256)

    @staticmethod
    def snapshot(summary, now):
        return (now, summary.result(), math.fsum(h['net_mm'] for h in summary.heads))

    def add(self, summary, head, rows, now):
        if not isinstance(rows, list):
            summary.add(head, rows)  # Preserve the normal validation failure.
            return
        for row in rows:
            # Keep the pre-segment state only for a retract. Validation remains
            # in HeadMotionSummary; no malformed segment can create a candidate.
            before = summary.result()
            before_total = math.fsum(h['net_mm'] for h in summary.heads)
            summary.add(head, [row])
            delta = math.fsum(h['net_mm'] for h in summary.heads) - before_total
            if delta > 1e-7:
                self.retract_prefixes.clear()
            elif delta < -1e-7:
                self.retract_prefixes.append((now, before, before_total))

    def select(self, summary, total_mm, now):
        current = summary.compare_printer_total(total_mm)  # Validate the counter.
        candidates = [self.snapshot(summary, now)]
        candidates.extend(p for p in self.retract_prefixes if 0 <= now - p[0] <= 30)
        _, heads, total = min(candidates, key=lambda p: abs(p[2] - total_mm))
        comparison = dict(head_total_mm=round(total, 3), printer_total_mm=round(total_mm, 3),
                          difference_mm=round(total - total_mm, 3),
                          matches=abs(total - total_mm) <= 0.1)
        if not comparison['matches']:
            return summary.result(), current
        return heads, comparison
