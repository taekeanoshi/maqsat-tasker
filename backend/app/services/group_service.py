from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models import Group, GroupMember, User


class GroupService:
    @staticmethod
    async def upsert_user(session: AsyncSession, telegram_id: int, username: str | None,
                          first_name: str | None, last_name: str | None, enable_notifications: bool = False) -> User:
        user = (await session.execute(select(User).where(User.telegram_id == telegram_id))).scalar_one_or_none()
        if user is None:
            user = User(telegram_id=telegram_id, username=username, first_name=first_name,
                        last_name=last_name, notifications_enabled=enable_notifications)
            session.add(user)
        else:
            user.username, user.first_name, user.last_name = username, first_name, last_name
            if enable_notifications:
                user.notifications_enabled = True
        await session.flush()
        return user

    @staticmethod
    async def get_or_create_group(session: AsyncSession, chat_id: int, title: str | None, default_tz: str) -> Group:
        group = (await session.execute(select(Group).where(Group.telegram_chat_id == chat_id))).scalar_one_or_none()
        if group is None:
            group = Group(telegram_chat_id=chat_id, title=title, timezone=default_tz)
            session.add(group)
        elif title and group.title != title:
            group.title = title
        await session.flush()
        return group

    @staticmethod
    async def ensure_member(session: AsyncSession, group: Group, user: User, role: str = "MEMBER") -> GroupMember:
        m = (await session.execute(select(GroupMember).where(
            GroupMember.group_id == group.id, GroupMember.user_id == user.id))).scalar_one_or_none()
        if m is None:
            m = GroupMember(group_id=group.id, user_id=user.id, role=role)
            session.add(m)
        elif role in ("ADMIN", "OWNER") and m.role != role:
            m.role = role
        await session.flush()
        return m

    @staticmethod
    async def find_member_by_username(session: AsyncSession, group_id, username: str) -> User | None:
        return (await session.execute(
            select(User).join(GroupMember, GroupMember.user_id == User.id)
            .where(GroupMember.group_id == group_id, User.username.ilike(username.lstrip("@")))
        )).scalar_one_or_none()

    @staticmethod
    async def list_members(session: AsyncSession, group_id) -> list[tuple[User, GroupMember]]:
        rows = await session.execute(select(User, GroupMember).join(GroupMember, GroupMember.user_id == User.id)
                                     .where(GroupMember.group_id == group_id))
        return [(u, m) for u, m in rows.all()]

    @staticmethod
    async def list_user_groups(session: AsyncSession, user_id) -> list[tuple[Group, GroupMember]]:
        rows = await session.execute(select(Group, GroupMember).join(GroupMember, GroupMember.group_id == Group.id)
                                     .where(GroupMember.user_id == user_id))
        return [(g, m) for g, m in rows.all()]
