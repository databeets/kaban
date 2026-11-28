"""The two example workflows, as the specs' scenarios send them."""

from pathlib import Path
from typing import Any

import yaml

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "workflows"
DOCUMENT_REVIEW_FILE = EXAMPLES / "document-review.yaml"
FACTORY_FILE = EXAMPLES / "factory.yaml"


def _example(path: Path) -> dict[str, Any]:
    """A fresh copy of an example file's content, as JSON-like data."""
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


def document_review() -> dict[str, Any]:
    return _example(DOCUMENT_REVIEW_FILE)


def factory() -> dict[str, Any]:
    return _example(FACTORY_FILE)
