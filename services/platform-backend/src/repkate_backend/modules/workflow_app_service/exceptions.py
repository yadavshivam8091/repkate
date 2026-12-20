"""Workflow-app module exceptions."""

from __future__ import annotations

from repkate_backend.core.exceptions import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)


class AppNotFoundError(NotFoundError):
    code = "app_not_found"


class SectionNotFoundError(NotFoundError):
    code = "app_section_not_found"


class NothingToInstallError(ValidationError):
    """The public app exists, but none of its sections could be copied — every
    one is backed by a hand-built workflow with no template behind it. Distinct
    from "not found" so the caller can say which of the two happened."""

    code = "app_nothing_to_install"


class SectionCopyFailedError(ValidationError):
    """One part of a public app could not be copied into this account.

    Separate from `NothingToInstallError`, which means the whole app was
    uncopyable: this is the PARTIAL case, and it used to not exist — the part
    was skipped, the install returned 201, and the customer discovered later
    that half the app was missing. Carries the part's name and the validator's
    own words so the message says which part and why.
    """

    code = "app_section_copy_failed"


class NothingToListError(ValidationError):
    """The app cannot go in the gallery because none of its parts is switched on.

    Listing one anyway produced a shop entry that could not be bought: the
    gallery card showed 0 steps and no connectors, the detail page rendered an
    empty body with every part crossed out, and Install — still offered —
    failed on the first part it tried. A copy is made from a part's LIVE
    version, so an app with none has nothing to copy.
    """

    code = "app_nothing_to_list"


class AppSlugTakenError(ConflictError):
    code = "app_slug_taken"


class SectionBusyError(ConflictError):
    """A section cannot be removed while one of its runs is still in flight."""

    code = "app_section_busy"


class SectionDormantError(ConflictError):
    """The section's workflow is no longer published, so it cannot be run."""

    code = "app_section_dormant"


class UnrecognisedCursorError(AppError):
    """A rows cursor that no page ever handed out — refused, not page one."""

    status_code = 400
    code = "unrecognised_cursor"


class CommentNotFoundError(NotFoundError):
    code = "app_comment_not_found"


class NotYourCommentError(ForbiddenError):
    """Everyone may read a record's thread; only the author may delete a line
    of it. Nobody edits anyone's, including their own."""

    code = "app_comment_not_yours"
