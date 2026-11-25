"""Who may do what: the single place roles are mapped to capabilities.

Routes declare the *permission* they need (`require(Permission.X)`), never a role. Adding the next user group
(auditors) is therefore: one Role value, one entry in ROLE_PERMISSIONS, one new router. No existing route changes
and there is no `if role == ...` scattered through the code.
"""

from enum import StrEnum

from app.models.enums import Role


class Permission(StrEnum):
    # provider portal
    PROVIDER_WIZARD = "provider:wizard"  # reference data, eligibility checks, document upload
    CASE_CREATE = "case:create"
    CASE_READ_FACILITY = "case:read_facility"
    REGISTRY_ADD_MEMBER = "registry:add_member"  # own facility
    REGISTRY_ADD_PHYSICIAN = "registry:add_physician"  # own facility
    REGISTRY_APPROVE_PHYSICIAN = "registry:approve_physician"  # facility approval of its own requests
    REGISTRY_READ_FACILITY = "registry:read_facility"
    # member portal
    CASE_READ_OWN = "case:read_own"
    # reviewer portal
    REVIEW_READ = "review:read"
    REVIEW_CLAIM = "review:claim"
    REVIEW_DECIDE = "review:decide"
    # admin portal
    ADMIN_READ_ALL = "admin:read_all"
    ADMIN_ASSIGN = "admin:assign"
    ADMIN_READ_AUDIT = "admin:read_audit"
    ADMIN_READ_SUPPORT = "admin:read_support"  # submission attempts, eligibility checks, workload
    ADMIN_RELEASE_LETTERS = "admin:release_letters"  # approve sending decision letters (not held by reviewers)
    ADMIN_REGISTRY = (
        "admin:registry"  # register facilities; add/link physicians and members anywhere; enrollments, coverage
    )
    ADMIN_DELIVERY = "admin:delivery"  # letter delivery status and manual dispatch
    # shared
    DOCUMENT_READ = "document:read"  # scoped per case by visibility rules


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.MEMBER: frozenset({Permission.CASE_READ_OWN}),
    Role.PROVIDER_OFFICE: frozenset(
        {
            Permission.PROVIDER_WIZARD,
            Permission.CASE_CREATE,
            Permission.CASE_READ_FACILITY,
            Permission.REGISTRY_ADD_MEMBER,
            Permission.REGISTRY_ADD_PHYSICIAN,
            Permission.REGISTRY_APPROVE_PHYSICIAN,
            Permission.REGISTRY_READ_FACILITY,
            Permission.DOCUMENT_READ,
        }
    ),
    Role.REVIEWER: frozenset(
        {Permission.REVIEW_READ, Permission.REVIEW_CLAIM, Permission.REVIEW_DECIDE, Permission.DOCUMENT_READ}
    ),
    Role.ADMIN: frozenset(
        {
            Permission.ADMIN_READ_ALL,
            Permission.ADMIN_ASSIGN,
            Permission.ADMIN_READ_AUDIT,
            Permission.ADMIN_READ_SUPPORT,
            Permission.ADMIN_RELEASE_LETTERS,
            Permission.ADMIN_REGISTRY,
            Permission.ADMIN_DELIVERY,
            Permission.DOCUMENT_READ,
        }
    ),
}
