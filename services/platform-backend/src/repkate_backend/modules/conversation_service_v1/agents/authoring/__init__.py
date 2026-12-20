"""What the document authors (workflow, agent) share: their contract, deps, and
one runner. Not an agent itself."""

from .contract import AuthorInput, AuthorOutput
from .deps import AuthorDeps, AuthorPorts
from .run import DocumentAuthor

__all__ = ["AuthorDeps", "AuthorInput", "AuthorOutput", "AuthorPorts", "DocumentAuthor"]
