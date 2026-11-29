The stockroom test suite started failing after a recent refactor of the library.
Find and fix the root causes in the library code under `stockroom/` so the whole
suite passes again (`python -m pytest`). Do not modify, skip or delete tests and
do not change test expectations; the tests describe the intended behaviour.
Fix causes rather than special-casing individual test inputs. When you are done,
reply with a short summary of each root cause you fixed.
