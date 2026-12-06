import os

from core.config import parse_port


def local_port(variable: str, default: int) -> int:
    value = os.environ.get(variable)
    if value is None:
        return default
    return parse_port(value, variable)
