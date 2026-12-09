"""Read views of a template version, built from its submodels (S12).

The template detail shows, per version, its tables and its thumbnail. Both are
pure transformations, so they live in the domain and stay free of persistence and
transport concerns:

- ``build_tables``: one ``TemplateTable`` per top-level node of the version.
- ``build_preview``: the thumbnail of the version, delegated to
  ``SolutionPreview.from_submodels`` — the very function that builds a project's
  preview when a version is saved. Reusing it (instead of a second
  implementation) is what keeps the template card and the project card identical:
  same node positions, same submodel index, same ``nested_rows`` accounting.

Both accept the typed dataclasses and the plain dicts MongoDB returns, because
``SolutionPreview`` accepts either.
"""
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from domain.entities.SolutionPreview import SolutionPreview


def _read(item: Any, key: str, default: Any = None) -> Any:
    """Read ``key`` from a dataclass or from the plain dict Mongo returns.

    Mirrors the accessor ``SolutionPreview`` uses internally, so a version read
    from a document and one built in memory produce the same views.
    """
    if isinstance(item, Mapping):
        return item.get(key, default)
    return getattr(item, key, default)


@dataclass(frozen=True)
class TemplateTable:
    """One table of a template version: its name and how many fields it has."""

    name: str
    fields_count: int


def build_tables(submodels: Iterable[Any] | None) -> list[TemplateTable]:
    """One table per top-level node, in submodel then node order.

    ``fields_count`` is the node's own columns plus one field per document it
    embeds (its direct ``nested_nodes``). The columns of an embedded document
    belong to that document, not to the table, so they are never added here.
    """
    tables: list[TemplateTable] = []
    for submodel in submodels or []:
        for node in _read(submodel, 'nodes') or []:
            tables.append(
                TemplateTable(
                    name=_read(node, 'name'),
                    fields_count=len(_read(node, 'cols') or [])
                    + len(_read(node, 'nested_nodes') or []),
                )
            )
    return tables


def build_preview(submodels: Iterable[Any] | None) -> SolutionPreview:
    """The preview of a version: exactly what saving it into a project stores."""
    return SolutionPreview.from_submodels(submodels)
