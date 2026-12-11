"""Role → permission map (PDF §2 Roles and permissions). Extended sprint by sprint."""

ALL_ROLES = frozenset({"owner", "admin", "sales_manager", "sales_member", "approver", "analyst"})
MANAGERS = frozenset({"owner", "admin"})

PERMISSION_ROLES: dict[str, frozenset[str]] = {
    "tenant.read": ALL_ROLES,
    "tenant.update": MANAGERS,
    "business.read": ALL_ROLES,
    "business.write": MANAGERS,
    "catalog.read": ALL_ROLES,
    "catalog.write": MANAGERS,
    "agent.read": ALL_ROLES,
    "agent.manage": MANAGERS,
    "governance.evaluate": frozenset({"owner", "admin", "sales_manager"}),
    "governance.read": ALL_ROLES,
    "knowledge.read": ALL_ROLES,
    "knowledge.manage": MANAGERS,
    "lead.read": ALL_ROLES,
    "lead.write": frozenset({"owner", "admin", "sales_manager", "sales_member"}),
    "lead.import": frozenset({"owner", "admin", "sales_manager"}),
    "lead.research": frozenset({"owner", "admin", "sales_manager", "sales_member"}),
    "lead.qualify": frozenset({"owner", "admin", "sales_manager", "sales_member"}),
    "lead.score_override": frozenset({"owner", "admin", "sales_manager"}),
    "icp.read": ALL_ROLES,
    "icp.manage": frozenset({"owner", "admin", "sales_manager"}),
}


def role_has(role: str, permission: str) -> bool:
    return role in PERMISSION_ROLES.get(permission, frozenset())
