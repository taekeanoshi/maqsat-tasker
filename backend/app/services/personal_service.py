"""Personal lists: the INBOX ("Входящие") with personal tasks plus named checklists (shopping, packing...)."""
from datetime import datetime
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.errors import InvalidInput, NotFound
from app.core.timeutils import utcnow
from app.database.models import PersonalItem, PersonalList

INBOX_TITLE = "Входящие"
MAX_LISTS = 30
MAX_ITEMS = 200
EMOJI = (("покуп", "🛒"), ("продукт", "🛒"), ("магаз", "🛒"), ("дорог", "🧳"), ("поезд", "🧳"), ("отпуск", "🧳"),
         ("сбор", "🎒"), ("книг", "📚"), ("фильм", "🎬"), ("кино", "🎬"), ("идеи", "💡"), ("иде", "💡"),
         ("подар", "🎁"), ("дом", "🏠"), ("ремонт", "🛠"), ("работ", "💼"), ("учёб", "🎓"), ("учеб", "🎓"),
         ("спорт", "🏋️"), ("зал", "🏋️"), ("здоров", "🍏"), ("финанс", "💰"), ("деньг", "💰"))


def guess_emoji(title: str) -> str:
    t = title.lower()
    return next((e for stem, e in EMOJI if stem in t), "📋")


def list_label(lst: PersonalList) -> str:
    return f"{lst.emoji or ('📥' if lst.kind == 'INBOX' else '📋')} {lst.title}"


class PersonalService:
    @staticmethod
    async def inbox(session: AsyncSession, user_id) -> PersonalList:
        lst = (await session.execute(select(PersonalList).where(
            PersonalList.user_id == user_id, PersonalList.kind == "INBOX"))).scalars().first()
        if lst is None:
            lst = PersonalList(user_id=user_id, title=INBOX_TITLE, kind="INBOX", emoji="📥")
            session.add(lst)
            await session.flush()
        return lst

    @classmethod
    async def lists(cls, session: AsyncSession, user_id) -> list[PersonalList]:
        await cls.inbox(session, user_id)
        rows = list((await session.execute(select(PersonalList).where(PersonalList.user_id == user_id)
                                           .order_by(PersonalList.created_at))).scalars())
        return sorted(rows, key=lambda l: (l.kind != "INBOX",))

    @classmethod
    async def get_or_create(cls, session: AsyncSession, user_id, title: str) -> tuple[PersonalList, bool]:
        title = " ".join((title or "").split())[:60]
        if not title:
            raise InvalidInput("Напишите название списка.")
        if title.lower() in ("входящие", "inbox"):
            return await cls.inbox(session, user_id), False
        for lst in await cls.lists(session, user_id):
            if lst.title.lower() == title.lower():
                return lst, False
        if len(await cls.lists(session, user_id)) >= MAX_LISTS:
            raise InvalidInput(f"Слишком много списков (больше {MAX_LISTS}). Удалите ненужные в приложении.")
        lst = PersonalList(user_id=user_id, title=title[:1].upper() + title[1:], kind="LIST",
                           emoji=guess_emoji(title))
        session.add(lst)
        await session.flush()
        return lst, True

    @staticmethod
    async def get_list(session: AsyncSession, list_id, user_id) -> PersonalList:
        lst = await session.get(PersonalList, list_id)
        if lst is None or lst.user_id != user_id:  # IDOR-safe
            raise NotFound("Список не найден.")
        return lst

    @staticmethod
    async def get_item(session: AsyncSession, item_id, user_id) -> PersonalItem:
        it = await session.get(PersonalItem, item_id)
        if it is None or it.user_id != user_id:
            raise NotFound("Пункт не найден.")
        return it

    @staticmethod
    async def items(session: AsyncSession, list_id) -> list[PersonalItem]:
        rows = list((await session.execute(select(PersonalItem).where(PersonalItem.list_id == list_id)
                                           .order_by(PersonalItem.position, PersonalItem.created_at))).scalars())
        return sorted(rows, key=lambda i: i.done)  # open first, finished sink to the bottom (stable)

    @staticmethod
    async def add(session: AsyncSession, lst: PersonalList, titles: list[str], due_at: datetime | None = None
                  ) -> list[PersonalItem]:
        titles = [" ".join(t.split())[:500] for t in titles if t and t.strip()]
        if not titles:
            raise InvalidInput("Пустой пункт.")
        count, last = (await session.execute(select(func.count(PersonalItem.id), func.max(PersonalItem.position))
                                             .where(PersonalItem.list_id == lst.id))).one()
        if count + len(titles) > MAX_ITEMS:
            raise InvalidInput(f"В списке не больше {MAX_ITEMS} пунктов. Очистите выполненные.")
        out = []
        for i, t in enumerate(titles):
            it = PersonalItem(list_id=lst.id, user_id=lst.user_id, title=t, done=False,
                              due_at=due_at if len(titles) == 1 else None, position=(last or 0) + i + 1)
            session.add(it)
            out.append(it)
        await session.flush()
        return out

    @staticmethod
    def set_done(it: PersonalItem, done: bool, now: datetime | None = None) -> None:
        it.done = done
        it.done_at = (now or utcnow()) if done else None

    @staticmethod
    async def clear_done(session: AsyncSession, lst: PersonalList) -> int:
        res = await session.execute(delete(PersonalItem).where(PersonalItem.list_id == lst.id,
                                                               PersonalItem.done.is_(True)))
        return res.rowcount or 0

    @staticmethod
    async def delete_list(session: AsyncSession, lst: PersonalList) -> None:
        if lst.kind == "INBOX":
            raise InvalidInput("«Входящие» удалить нельзя.")
        await session.delete(lst)
        await session.flush()

    @staticmethod
    async def due_between(session: AsyncSession, user_ids, start: datetime, end: datetime) -> list[PersonalItem]:
        """Open personal items due in [start, end) or overdue before `end` (for /today, plan, digest)."""
        return list((await session.execute(select(PersonalItem).where(
            PersonalItem.user_id.in_(list(user_ids)), PersonalItem.done.is_(False),
            PersonalItem.due_at.is_not(None), PersonalItem.due_at < end).order_by(PersonalItem.due_at))).scalars())

    @staticmethod
    async def undated_open(session: AsyncSession, list_id, limit: int = 5) -> list[PersonalItem]:
        return list((await session.execute(select(PersonalItem).where(
            PersonalItem.list_id == list_id, PersonalItem.done.is_(False), PersonalItem.due_at.is_(None))
            .order_by(PersonalItem.created_at).limit(limit))).scalars())
