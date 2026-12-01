"""Versioned model coordinate definitions, separate from live device poses.

The registry contains nominal source dimensions and project coordinate rules.
Looking up a definition does not resolve device orientation, perform calibration,
or manufacture a transform to a world frame.
"""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
from importlib.resources import files
import json
import re
from typing import Any


class UnknownDefinitionError(LookupError):
    """The exact model, coordinate definition or revision is not registered."""


# Explicit keys are intentional. Never turn caller text into a resource path or
# infer a model key by editing a marketing name or lowercasing it.
@lru_cache(maxsize=1)
def _catalog() -> dict[str, Any]:
    path = files(__package__).joinpath("data", "models", "catalog.json")
    return json.loads(path.read_text(encoding="utf-8"))


def _registry() -> dict[str, Any]:
    return {**_catalog()["legacy_models"], **_catalog()["models"]}


def list_models(*, family: str | None = None) -> tuple[str, ...]:
    """List exact model keys; optionally select ``iPhone`` or ``iPad``."""
    if family not in (None, "iPhone", "iPad"):
        raise ValueError("family must be iPhone or iPad")
    return tuple(key for key, entry in _catalog()["models"].items() if family is None or entry["family"] == family)


def _revision(model_key: str, revision: int | None) -> int:
    if not isinstance(model_key, str):
        raise ValueError("model_key must be a string")
    if model_key not in _registry():
        raise UnknownDefinitionError(f"model {model_key!r} is not registered (keys are case-sensitive)")
    if revision is None:
        return _registry()[model_key]["latest_revision"]
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise ValueError("revision must be a positive integer")
    return revision


_FULL_NAME_PATTERN = re.compile(r"([A-Za-z][A-Za-z0-9]*(?:-[1-9][0-9]*in)?)_([0-9]{2}('{0,3}))", re.ASCII)
_PRIME_ALIASES = str.maketrans({"′": "'", "″": "''", "‴": "'''"})
_COMMON_FIELDS = (
    "schema_version", "spec_version", "model_key", "display_name",
    "definition_revision", "unit", "measurement_status", "default_orientation",
    "dimensions", "dimension_provenance", "coordinate_rule_provenance", "sources",
    "chip", "apple_model_name", "screen_size_inches",
)


def _name_parts(name: str) -> tuple[str, str, str, int]:
    if not isinstance(name, str):
        raise ValueError("definition name must be a string")
    canonical = name.translate(_PRIME_ALIASES)
    match = _FULL_NAME_PATTERN.fullmatch(canonical)
    if match is None:
        raise ValueError(
            "definition name must match a registered ModelKey_XX identifier; "
            "only Unicode ′, ″ and ‴ are accepted as prime aliases"
        )
    model_key, coordinate, primes = match.groups()
    return canonical, model_key, coordinate, len(primes)


@lru_cache(maxsize=None)
def _load_model(model_key: str, revision: int) -> dict[str, Any]:
    if not isinstance(model_key, str) or model_key not in _registry():
        raise UnknownDefinitionError(f"model {model_key!r} is not registered (keys are case-sensitive)")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise ValueError("revision must be a positive integer")
    filename = _registry()[model_key]["revisions"].get(str(revision))
    if filename is None:
        raise UnknownDefinitionError(f"model {model_key!r} has no definition revision {revision}")
    path = files(__package__).joinpath("data", "models", filename)
    model = json.loads(path.read_text(encoding="utf-8"))
    if model["model_key"] != model_key or model["definition_revision"] != revision:
        raise ValueError("packaged model registry identity does not match its registered key")
    return model


def get_model(model_key: str, revision: int | None = None) -> dict[str, Any]:
    """Return an independent copy of one exact registered model revision.

    Unknown revisions never fall back to a newer or older one. The returned
    ``screen_to_back_m`` may be ``None`` even when the 01 definition is complete.
    """
    return deepcopy(_load_model(model_key, _revision(model_key, revision)))


def normalize_definition_name(name: str, *, revision: int | None = None) -> str:
    """Return a canonical name for a currently registered coordinate definition.

    Unicode prime glyphs ′, ″ and ‴ are explicit aliases. Whitespace, curly
    apostrophes, wrong-case model keys, and unregistered frame codes are rejected.
    """
    canonical, model_key, coordinate, _ = _name_parts(name)
    model = get_model(model_key, revision=revision)
    if coordinate not in model["frame_definitions"]:
        raise UnknownDefinitionError(f"definition {canonical!r} is not registered at revision {revision}")
    return canonical


def get_definition(name: str, revision: int | None = None) -> dict[str, Any]:
    """Look up the exact model coordinate definition, not an instance pose.

    The independent result combines the frame's origin/axes/status with its
    model dimensions, nominal provenance and source documents. Reserved and
    provisional definitions retain their actual status; missing quantities stay
    ``None`` and no world or camera transform is invented.
    """
    canonical, model_key, coordinate, prime_count = _name_parts(name)
    model = get_model(model_key, revision)
    frame = model["frame_definitions"].get(coordinate)
    if frame is None:
        raise UnknownDefinitionError(f"definition {canonical!r} is not registered at revision {revision}")
    if frame["definition_name"] != canonical:
        raise ValueError("packaged definition name does not match its registered coordinate")
    result = {key: model[key] for key in _COMMON_FIELDS if key in model}
    result.update(frame)
    result["frame_code"] = coordinate[:2]
    result["prime_count"] = prime_count
    return deepcopy(result)


def list_definitions(model_key: str = "iPhone17Pro", *, revision: int | None = None, defined_only: bool = False) -> tuple[str, ...]:
    """List one exact revision's registered names, including reserved roles."""
    model = get_model(model_key, revision=revision)
    coordinates = sorted(model["frame_definitions"], key=lambda code: (int(code[:2]), len(code) - 2))
    return tuple(model["frame_definitions"][code]["definition_name"] for code in coordinates
                 if not defined_only or model["frame_definitions"][code]["status"] in {"defined", "contextual"})
