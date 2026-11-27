"""
Import every model here so Alembic's autogenerate can discover them
via Base.metadata, and so `from app.models import User` works elsewhere.
"""
from app.models.user import User, RoleEnum  # noqa: F401
from app.models.refresh_token import RefreshToken  # noqa: F401
from app.models.audit_log import AuditLog  # noqa: F401
from app.models.paper import Paper, PaperSourceType, IngestStatus  # noqa: F401
from app.models.structural_block import StructuralBlock, BlockType  # noqa: F401
from app.models.claim import Claim, ClaimDependency  # noqa: F401
from app.models.reference import Reference  # noqa: F401
from app.models.embedding import BlockEmbedding  # noqa: F401
from app.models.novelty import NoveltyCheck, NoveltyCandidate  # noqa: F401
