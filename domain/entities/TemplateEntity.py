"""Template domain entities.

A template is a curated starting point for a project: two contrasting versions
of the same model plus the queries that highlight the differences. It is global
(no owner, no ``solution_id``) and identified publicly by its ``slug``; the
MongoDB ``_id`` never reaches the domain.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime

from domain.entities.SolutionPreview import SolutionPreview
from domain.entities.VersionEntity import Submodel

# Public identifier format (S1): lowercase letters, digits and hyphens only.
SLUG_PATTERN = re.compile(r'^[a-z0-9-]+$')

# Version descriptions carry the number the frontend parses: "<base> vX.Y".
VERSION_DESCRIPTION_PATTERN = re.compile(r'^.+ v\d+\.\d+$')

# Same limit QueryEntity enforces on `full_query`.
MAX_FULL_QUERY_LENGTH = 10000


@dataclass
class TemplateVersion:
    """Value object: a version ready to be cloned into a solution.

    Same shape as ``VersionEntity`` minus ``id`` and ``solution_id``: the ids are
    assigned when the template is cloned into a project.

    ``purpose`` is the one sentence the detail shows to explain how this version
    differs from the others, so it is authored with the version and required.
    ``preview`` is never authored: the seed computes it from ``submodels`` with
    ``domain.services.template_views.build_preview`` (the same builder a project
    uses when it saves a version), so the template card and the project card are
    drawn from identical data.
    """

    description: str
    purpose: str
    submodels: list[Submodel] = field(default_factory=list)
    preview: SolutionPreview | None = None


@dataclass
class TemplateQuery:
    """Value object: a query ready to be cloned into a solution.

    Same shape as ``QueryEntity`` minus ``id`` and ``solution_id``.
    """

    full_query: str
    collections: list[str] = field(default_factory=list)
    highlighted_words: list[str] = field(default_factory=list)


@dataclass
class TemplateSummary:
    """Value object: the listing read model (S3).

    Lives in the domain so the repository port can return it without depending
    on application DTOs.
    """

    slug: str
    name: str
    description: str
    versions_count: int
    queries_count: int


@dataclass
class TemplateEntity:
    """Pure domain entity for a Template. No infrastructure dependencies.

    ``created_at``/``updated_at`` stay ``None`` until the template is persisted:
    the repository owns them (``created_at`` only on insert).
    """

    slug: str
    name: str
    description: str
    versions: list[TemplateVersion] = field(default_factory=list)
    queries: list[TemplateQuery] = field(default_factory=list)
    order: int = 0
    is_active: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None

    # ------------------------------------------------------------------ #
    # Factory Methods
    # ------------------------------------------------------------------ #

    @classmethod
    def create(
        cls,
        slug: str,
        name: str,
        description: str,
        versions: list[TemplateVersion] | None,
        queries: list[TemplateQuery] | None = None,
        order: int = 0,
        is_active: bool = True,
    ) -> "TemplateEntity":
        """Create a new template, validating every spec rule."""
        if not slug or not slug.strip():
            raise ValueError("Slug is required")
        if not SLUG_PATTERN.match(slug.strip()):
            raise ValueError("Slug must match the format ^[a-z0-9-]+$")
        if not name or not name.strip():
            raise ValueError("Template name cannot be empty")
        if not description or not description.strip():
            raise ValueError("Template description cannot be empty")
        if not versions:
            raise ValueError("At least one version is required")

        for version in versions:
            TemplateEntity._validate_version_description(version.description)
            TemplateEntity._validate_version_purpose(version.purpose)

        for template_query in queries or []:
            TemplateEntity._validate_full_query(template_query.full_query)

        return cls(
            slug=slug.strip(),
            name=name.strip(),
            description=description.strip(),
            # Store the value that was validated: the stripped copy, exactly like
            # slug/name/description, so a padded JSON never reaches MongoDB.
            versions=[
                TemplateVersion(
                    description=version.description.strip(),
                    purpose=version.purpose.strip(),
                    submodels=version.submodels,
                    # The preview is computed by the seed, never by this factory.
                    preview=version.preview,
                )
                for version in versions
            ],
            queries=[
                TemplateQuery(
                    full_query=template_query.full_query.strip(),
                    collections=template_query.collections,
                    highlighted_words=template_query.highlighted_words,
                )
                for template_query in queries or []
            ],
            order=order,
            is_active=is_active,
        )

    # ------------------------------------------------------------------ #
    # Validation helpers
    # ------------------------------------------------------------------ #

    @staticmethod
    def _validate_version_description(description: str) -> None:
        if not description or not VERSION_DESCRIPTION_PATTERN.match(description.strip()):
            raise ValueError(
                "Version description must follow the '<base> vX.Y' format "
                f"(got: {description!r})"
            )

    @staticmethod
    def _validate_version_purpose(purpose: str) -> None:
        if not purpose or not purpose.strip():
            raise ValueError(f"Version purpose cannot be empty (got: {purpose!r})")

    @staticmethod
    def _validate_full_query(full_query: str) -> None:
        if not full_query or not full_query.strip():
            raise ValueError("full_query cannot be empty")
        if len(full_query) > MAX_FULL_QUERY_LENGTH:
            raise ValueError(
                f"full_query cannot exceed {MAX_FULL_QUERY_LENGTH} characters"
            )

    # ------------------------------------------------------------------ #
    # Business Mutation Methods
    # ------------------------------------------------------------------ #

    def deactivate(self) -> None:
        """Hide the template from the listing without deleting it."""
        self.is_active = False

    def activate(self) -> None:
        """Publish the template again."""
        self.is_active = True
