"""Errors shown to people. The API returns a code; the web app turns it into plain words."""


class AppError(Exception):
    def __init__(self, code: str, status: int = 400, field: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.status = status
        self.field = field
