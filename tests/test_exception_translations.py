"""Every exception the integration raises is translated."""

from __future__ import annotations

import ast
import json
from pathlib import Path

INTEGRATION = Path(__file__).parents[1] / "custom_components" / "ha_hatch"
EXCEPTIONS = json.loads((INTEGRATION / "strings.json").read_text())["exceptions"]
# Home Assistant's exceptions that take translations; others (TypeError and the
# like) are internal and never reach the user as such.
TRANSLATABLE = {
    "ConfigEntryAuthFailed",
    "ConfigEntryNotReady",
    "HomeAssistantError",
    "ServiceValidationError",
    "UpdateFailed",
}


def _raised() -> list[tuple[str, int, ast.Call]]:
    """Return each ``raise X(...)`` of a translatable exception, with where it is."""
    return [
        (path.name, node.lineno, node.exc)
        for path in sorted(INTEGRATION.glob("*.py"))
        for node in ast.walk(ast.parse(path.read_text(), str(path)))
        if isinstance(node, ast.Raise)
        and isinstance(node.exc, ast.Call)
        and isinstance(node.exc.func, ast.Name)
        and node.exc.func.id in TRANSLATABLE
    ]


def test_every_raised_exception_has_a_translation() -> None:
    """Each raise names a translation key that strings.json has, and no plain message."""
    raised = _raised()
    assert raised
    for file, line, call in raised:
        where = f"{file}:{line}"
        keywords = {keyword.arg: keyword.value for keyword in call.keywords}
        assert not call.args, f"{where} passes a plain message"
        key = keywords.get("translation_key")
        assert isinstance(key, ast.Constant), f"{where} has no translation_key"
        assert key.value in EXCEPTIONS, f"{where}: {key.value} is not in strings.json"
        domain = keywords.get("translation_domain")
        assert isinstance(domain, ast.Name) and domain.id == "DOMAIN", where


def test_every_exception_translation_is_used() -> None:
    """strings.json has no exception message that nothing raises."""
    used = {
        keyword.value.value
        for _, _, call in _raised()
        for keyword in call.keywords
        if keyword.arg == "translation_key" and isinstance(keyword.value, ast.Constant)
    }
    assert set(EXCEPTIONS) == used
