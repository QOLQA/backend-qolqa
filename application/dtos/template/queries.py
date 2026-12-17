from dataclasses import dataclass


@dataclass(frozen=True)
class GetTemplateDetailQuery:
    """Input of ``GET /templates/{slug}``: the template's public identifier.

    Plain and framework-agnostic on purpose: the router translates the path
    parameter into this query, and the format rule is applied by the use case so
    the 422 body is the domain message instead of a transport validation error.
    """

    slug: str
