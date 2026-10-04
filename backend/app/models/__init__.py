"""
Import every model here so Alembic's autogenerate can discover them
via Base.metadata, and so `from app.models import User` works elsewhere.
"""
from app.models.user import User, RoleEnum  # noqa: F401
from app.models.refresh_token import RefreshToken  # noqa: F401
from app.models.audit_log import AuditLog  # noqa: F401
