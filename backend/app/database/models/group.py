import uuid
from datetime import datetime
from sqlalchemy import BigInteger, Boolean, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, IdMixin, TimestampMixin, UTCDateTime


class Group(Base, IdMixin, TimestampMixin):
    __tablename__ = "groups"
    telegram_chat_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    title: Mapped[str | None] = mapped_column(String)
    timezone: Mapped[str] = mapped_column(String, default="Asia/Almaty")
    digest_enabled: Mapped[bool] = mapped_column(Boolean, default=False)


class GroupMember(Base, IdMixin):
    __tablename__ = "group_members"
    __table_args__ = (UniqueConstraint("group_id", "user_id"),)
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String, default="MEMBER")  # MEMBER | ADMIN | OWNER
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now())
