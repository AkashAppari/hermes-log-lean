"""Register the failure-focused terminal output filter."""

from typing import Any

from .lean import lean


def _transform_terminal_output(
    output: object = None, returncode: object = None, **kwargs: object
) -> str | None:
    # Leave successful commands alone. An unknown returncode is not a success.
    if not isinstance(output, str) or returncode == 0:
        return None
    return lean(output)


def register(ctx: Any) -> None:
    ctx.register_hook("transform_terminal_output", _transform_terminal_output)
