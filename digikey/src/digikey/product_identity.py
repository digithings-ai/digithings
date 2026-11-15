"""Project-scoped product identities. Provider subjects, never emails, link users."""

from digikey.store.errors import UniqueViolation
from digikey.store.protocol import DurableStore


class IdentityConflict(Exception):
    """This provider subject already has an identity in this project."""


class NotAMember(Exception):
    """The user has no membership in the requested project and workspace."""


def _check_project(project: str) -> None:
    if project not in ("core", "twelve-x"):
        raise ValueError("project must be core or twelve-x")


def put_user(store: DurableStore, *, project: str, user_id: str, email_verified: bool) -> None:
    """Insert an original user id in its project namespace."""
    _check_project(project)
    store.insert_product_user(
        {"project": project, "user_id": user_id, "email_verified": email_verified}
    )


def attach_identity(
    store: DurableStore, *, project: str, provider: str, provider_subject: str, user_id: str
) -> None:
    """Attach a provider subject once; never silently relink a duplicate."""
    _check_project(project)
    try:
        store.insert_provider_identity(
            {
                "project": project,
                "provider": provider,
                "provider_subject": provider_subject,
                "user_id": user_id,
            }
        )
    except UniqueViolation as exc:
        raise IdentityConflict("provider identity already exists") from exc


def user_for_subject(
    store: DurableStore, *, project: str, provider: str, provider_subject: str
) -> str | None:
    """Resolve a subject only within its project and provider."""
    _check_project(project)
    row = store.get_provider_identity(project, provider, provider_subject)
    return row["user_id"] if row is not None else None


def list_user_ids(store: DurableStore, *, project: str) -> list[str]:
    """List original user ids in stable order within one project."""
    _check_project(project)
    return store.list_product_user_ids(project)


def put_membership(
    store: DurableStore, *, project: str, workspace_id: str, user_id: str, role: str
) -> None:
    """Insert an explicit workspace membership."""
    _check_project(project)
    store.insert_membership(
        {"project": project, "workspace_id": workspace_id, "user_id": user_id, "role": role}
    )


def assert_member(store: DurableStore, *, project: str, user_id: str, workspace_id: str) -> None:
    """Deny access unless an exact project/workspace/user membership exists."""
    _check_project(project)
    if store.get_membership(project, workspace_id, user_id) is None:
        raise NotAMember("workspace membership required")
