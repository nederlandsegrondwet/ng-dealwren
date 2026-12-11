"""Speed guards that hold up when the suite runs in parallel.

A guard against quadratic or catastrophic-backtracking code checks that a
pure function finishes within a time budget. Busy sibling test workers slow
the wall clock and, on a loaded machine, even this process's CPU time, so a
single measurement can miss the budget without any regression. Like timeit,
take the best of a few attempts: noise only ever adds time, while a real
regression misses the budget every time.
"""

import time


def within_cpu_budget(fn, seconds, attempts=3):
    """True if fn() runs within `seconds` of CPU time in any of `attempts` tries."""
    for _ in range(attempts):
        started = time.process_time()
        fn()
        if time.process_time() - started < seconds:
            return True
    return False
