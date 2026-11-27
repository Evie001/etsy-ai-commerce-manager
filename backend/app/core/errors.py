from typing import Any


class AppError(Exception):
    """Expected, user-facing error. `code` is stable and machine readable."""
    status = 400

    def __init__(self, code: str, message: str, details: Any = None, status: int | None = None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details
        if status:
            self.status = status


class NotFound(AppError):
    def __init__(self, what: str):
        super().__init__("not_found", f"{what} was not found", status=404)


class Blocked(AppError):
    """A safety, budget or compliance control refused the action."""
    def __init__(self, code: str, message: str, details: Any = None):
        super().__init__(code, message, details, status=409)


class ExternalError(AppError):
    def __init__(self, provider: str, message: str, details: Any = None, retryable: bool = False,
                 ambiguous: bool = False, http_status: int = 0):
        super().__init__("external_error", f"{provider}: {message}", details, status=502)
        self.provider, self.retryable, self.http_status = provider, retryable, http_status
        # The request may have been executed remotely (timeout after send). Never blindly retry these.
        self.ambiguous = ambiguous
