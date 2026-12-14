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
    "governance.emergency_stop": MANAGERS,
    "agent.run": frozenset({"owner", "admin", "sales_manager", "sales_member"}),
    "agent.control": frozenset({"owner", "admin", "sales_manager"}),
    "approval.read": ALL_ROLES,
    "approval.decide": frozenset({"owner", "admin", "sales_manager", "approver"}),
    "knowledge.read": ALL_ROLES,
    "knowledge.manage": MANAGERS,
    "usage.read": frozenset({"owner", "admin", "sales_manager"}),
    "analytics.read": frozenset({"owner", "admin", "sales_manager", "analyst"}),
    "lead.read": ALL_ROLES,
    "lead.write": frozenset({"owner", "admin", "sales_manager", "sales_member"}),
    "lead.import": frozenset({"owner", "admin", "sales_manager"}),
    "lead.research": frozenset({"owner", "admin", "sales_manager", "sales_member"}),
    "lead.qualify": frozenset({"owner", "admin", "sales_manager", "sales_member"}),
    "lead.score_override": frozenset({"owner", "admin", "sales_manager"}),
    "icp.read": ALL_ROLES,
    "icp.manage": frozenset({"owner", "admin", "sales_manager"}),
    "conversation.read": ALL_ROLES,
    "conversation.send": frozenset({"owner", "admin", "sales_manager", "sales_member"}),
    "suppression.read": frozenset({"owner", "admin", "sales_manager"}),
    # Anyone who may contact a person may record that they asked not to be contacted (J-05).
    "suppression.manage": frozenset({"owner", "admin", "sales_manager", "sales_member"}),
    "chat.configure": MANAGERS,
    "demo.read": ALL_ROLES,
    "demo.manage": frozenset({"owner", "admin", "sales_manager"}),
    "demo.schedule": frozenset({"owner", "admin", "sales_manager", "sales_member"}),
    "schedule.manage": MANAGERS,
}


def role_has(role: str, permission: str) -> bool:
    return role in PERMISSION_ROLES.get(permission, frozenset())
