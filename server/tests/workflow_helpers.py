"""The shipped example workflows, as the specs' scenarios send them."""

from pathlib import Path
from typing import Any

import yaml

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "workflows"
DOCUMENT_REVIEW_FILE = EXAMPLES / "document-review.yaml"
FACTORY_FILE = EXAMPLES / "factory.yaml"
AMY_FILE = EXAMPLES / "amy.yaml"
REVIEWS_FILE = EXAMPLES / "reviews.yaml"
WRITING_FILE = EXAMPLES / "writing.yaml"
INCIDENTS_FILE = EXAMPLES / "incidents.yaml"
PROJECTS_FILE = EXAMPLES / "projects.yaml"
PERSONAL_FILE = EXAMPLES / "personal.yaml"


def _example(path: Path) -> dict[str, Any]:
    """A fresh copy of an example file's content, as JSON-like data."""
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


def document_review() -> dict[str, Any]:
    return _example(DOCUMENT_REVIEW_FILE)


def factory() -> dict[str, Any]:
    return _example(FACTORY_FILE)


def amy() -> dict[str, Any]:
    return _example(AMY_FILE)


def reviews() -> dict[str, Any]:
    return _example(REVIEWS_FILE)


def writing() -> dict[str, Any]:
    return _example(WRITING_FILE)


def incidents() -> dict[str, Any]:
    return _example(INCIDENTS_FILE)


def projects() -> dict[str, Any]:
    return _example(PROJECTS_FILE)


def personal() -> dict[str, Any]:
    return _example(PERSONAL_FILE)
