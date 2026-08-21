ACTIVE_STATUSES = {"queued", "running"}
RESUMABLE_STATUSES = {"failed", "interrupted", "cancelled"}
TERMINAL_STATUSES = {"ready", "failed", "interrupted", "cancelled"}


def can_cancel(status: str) -> bool:
    return status in ACTIVE_STATUSES


def can_resume(status: str) -> bool:
    return status in RESUMABLE_STATUSES
