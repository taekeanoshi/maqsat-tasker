from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.errors import Forbidden, NotMember, TaskNotFound
from app.database.models import Group, GroupMember, Task, User

MANAGER_ROLES = ("ADMIN", "OWNER")


class PermissionService:
    @staticmethod
    async def get_membership(session: AsyncSession, group_id, user_id) -> GroupMember:
        m = (await session.execute(select(GroupMember).where(
            GroupMember.group_id == group_id, GroupMember.user_id == user_id))).scalar_one_or_none()
        if m is None:
            raise NotMember()
        return m

    @staticmethod
    async def load_task(session: AsyncSession, task_id, user: User) -> tuple[Task, GroupMember]:
        """IDOR-safe loader: task -> group -> group_members -> authenticated user.
        A missing task and a task from a foreign group produce the same TaskNotFound."""
        row = (await session.execute(
            select(Task, GroupMember).join(GroupMember, and_(
                GroupMember.group_id == Task.group_id, GroupMember.user_id == user.id))
            .where(Task.id == task_id))).first()
        if row is None:
            raise TaskNotFound()
        return row[0], row[1]

    @staticmethod
    def is_manager(task: Task, member: GroupMember, user: User) -> bool:
        return task.creator_id == user.id or member.role in MANAGER_ROLES

    @classmethod
    def ensure_manager(cls, task: Task, member: GroupMember, user: User) -> None:
        if not cls.is_manager(task, member, user):
            raise Forbidden()

    @classmethod
    def ensure_can_complete(cls, task: Task, member: GroupMember, user: User) -> None:
        if task.assignee_id != user.id and not cls.is_manager(task, member, user):
            raise Forbidden()

    @staticmethod
    def ensure_group_admin(member: GroupMember) -> None:
        if member.role not in MANAGER_ROLES:
            raise Forbidden()
