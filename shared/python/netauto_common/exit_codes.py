"""Exit codes shared by every CLI in the library.

Schedulers (cron, AWX, CI) only see the exit code, so the codes must mean
the same thing everywhere.
"""

from enum import IntEnum


class ExitCode(IntEnum):
    OK = 0  # success (dry-run or apply)
    CHANGES_PENDING = 2  # dry-run found changes (useful as a CI drift gate)
    PRECHECK_FAILED = 10  # nothing was changed
    CHANGE_FAILED_ROLLED_BACK = 20  # change failed, rollback succeeded
    POSTCHECK_FAILED_ROLLED_BACK = 21  # post-check failed, rollback succeeded
    ROLLBACK_FAILED = 30  # needs a human immediately
    APPROVAL_DENIED = 40
    BLAST_RADIUS_EXCEEDED = 41
    NON_LAB_TARGET = 42  # lab guard blocked a target
    CONFIG_ERROR = 50  # bad input data / inventory / arguments
