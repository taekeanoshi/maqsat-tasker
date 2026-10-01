from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.errors import AppError
from app.database.models import Group, GroupMember, User


class GroupNotFound(AppError):
    user_message = "Группа не найдена."


async def load_group(session: AsyncSession, group_id, user: User) -> tuple[Group, GroupMember]:
    """IDOR-safe: a missing group and a group the user is not a member of give the same error."""
    row = (await session.execute(
        select(Group, GroupMember).join(GroupMember, and_(GroupMember.group_id == Group.id,
                                                          GroupMember.user_id == user.id))
        .where(Group.id == group_id))).first()
    if row is None:
        raise GroupNotFound()
    return row[0], row[1]
