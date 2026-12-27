"""Errors shown to people. The API returns a code; the web app turns it into plain words."""


class AppError(Exception):
    def __init__(
        self,
        code: str,
        status: int = 400,
        field: str | None = None,
        details: dict[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.code = code
        self.status = status
        self.field = field
        self.details = details or {}  # short facts for the screen, such as who answered first


class InvalidInput(AppError):
    """Several fields are wrong. Each entry is (field, code); submitted values are never echoed."""

    def __init__(
        self, fields: list[tuple[str, str]], code: str = "invalid_input", status: int = 422
    ) -> None:
        super().__init__(code, status=status)
        self.fields = fields


# Pydantic error types mapped to the codes the web app explains in plain words.
PYDANTIC_CODES = {
    "int_parsing": "not_a_number",
    "int_from_float": "not_a_whole_number",
    "decimal_parsing": "not_a_number",
    "decimal_type": "not_a_number",
    "float_parsing": "not_a_number",
    "greater_than_equal": "negative",
    "decimal_max_digits": "too_large",
    "decimal_max_places": "too_many_decimals",
    "less_than_equal": "too_large",
    "string_too_long": "too_long",
    "too_long": "too_many",
    "extra_forbidden": "unknown_field",
    "uuid_parsing": "invalid",
    "list_type": "invalid",
    "missing": "required",
}


def pydantic_code(error_type: str) -> str:
    return PYDANTIC_CODES.get(error_type, "invalid")
