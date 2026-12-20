"""Register the failure-focused terminal output filter."""

from typing import Any

from .lean import lean


def _transform_terminal_output(output: object = None, **kwargs: object) -> str | None:
    if not isinstance(output, str):
        return None
    return lean(output)


def register(ctx: Any) -> None:
    ctx.register_hook("transform_terminal_output", _transform_terminal_output)
