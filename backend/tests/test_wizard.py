from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import pytest
from sqlalchemy import select
from app.core.errors import DeadlineInPast, InvalidDeadline, NotMember, UserNotRegistered
from app.database.models import RecurringTask, Task, TaskDraft
from app.services.group_service import GroupService
from app.services.wizard_service import WizardService

NOW = datetime.now(timezone.utc)
CHAT = -100  # G1


async def test_full_flow_creates_task_and_weekly_rule(session, world):
    d, old = await WizardService.start(session, CHAT, world["alice"], world["g1"])
    assert old is None and d.step == "DEADLINE"
    await WizardService.set_deadline_text(session, d, "завтра 18:00")
    assert d.step == "ASSIGNEE"
    await WizardService.set_assignee(session, d, world["bob"].id)
    assert d.step == "TEXT"
    WizardService.set_title(d, "  Сделать презентацию  ")
    assert d.step == "CONFIRM" and d.title == "Сделать презентацию"
    WizardService.cycle_repeat(d)
    WizardService.cycle_repeat(d)
    WizardService.cycle_priority(d)
    assert d.repeat == "WEEKLY" and d.priority == "HIGH"
    task, rule = await WizardService.confirm(session, d, world["alice"])
    await session.commit()
    assert task.assignee_id == world["bob"].id and task.priority == "HIGH"
    assert rule.frequency == "WEEKLY" and rule.next_deadline_at == task.deadline + timedelta(days=7)
    assert (await session.execute(select(TaskDraft))).scalars().all() == []


async def test_other_people_cannot_touch_the_draft(session, world):
    await WizardService.start(session, CHAT, world["alice"], world["g1"])
    assert await WizardService.get_active(session, CHAT, world["bob"].id) is None   # bob's messages/clicks ignored
    d_bob, _ = await WizardService.start(session, CHAT, world["bob"], world["g1"])   # bob gets his own wizard
    d_alice = await WizardService.get_active(session, CHAT, world["alice"].id)
    assert d_alice is not None and d_alice.id != d_bob.id


async def test_restart_returns_old_message_id(session, world):
    d, _ = await WizardService.start(session, CHAT, world["alice"], world["g1"])
    d.message_id = 77
    await session.flush()
    _, old = await WizardService.start(session, CHAT, world["alice"], world["g1"])
    assert old == 77


async def test_reply_prefill_skips_text_step_and_prefers_author(session, world):
    d, _ = await WizardService.start(session, CHAT, world["alice"], world["g1"], title="Текст из сообщения",
                                     preferred_assignee_id=world["bob"].id, source="REPLY")
    people = await WizardService.candidates(session, d, world["alice"])
    assert [u.id for u in people][:2] == [world["alice"].id, world["bob"].id]
    await WizardService.set_deadline_preset(session, d, "tom18")
    await WizardService.set_assignee(session, d, world["bob"].id)
    assert d.step == "CONFIRM"
    tz = ZoneInfo("Asia/Almaty")
    local = d.deadline.astimezone(tz)
    assert local.hour == 18 and (local.date() - datetime.now(timezone.utc).astimezone(tz).date()).days == 1


async def test_private_chat_group_selection(session, world):
    d, _ = await WizardService.start(session, 1, world["alice"], None)  # alice is only in G1
    assert d.group_id == world["g1"].id and d.step == "DEADLINE"
    await GroupService.ensure_member(session, world["g2"], world["alice"])
    d2, _ = await WizardService.start(session, 1, world["alice"], None)
    assert d2.step == "GROUP"
    with pytest.raises(NotMember):
        await WizardService.set_group(session, d2, world["g2"].id, world["bob"])  # bob is not in G2
    await WizardService.set_group(session, d2, world["g2"].id, world["alice"])
    assert d2.step == "DEADLINE"


async def test_validation_keeps_step(session, world):
    d, _ = await WizardService.start(session, CHAT, world["alice"], world["g1"])
    with pytest.raises(InvalidDeadline):
        await WizardService.set_deadline_text(session, d, "когда-нибудь")
    assert d.step == "DEADLINE"


async def test_deadline_in_past_and_non_member_assignee(session, world):
    d, _ = await WizardService.start(session, CHAT, world["alice"], world["g1"])
    d.deadline = None
    with pytest.raises(DeadlineInPast):
        WizardService._apply_deadline(d, NOW - timedelta(minutes=1), NOW)
    await WizardService.set_deadline_text(session, d, "завтра 10:00")
    with pytest.raises(UserNotRegistered):
        await WizardService.set_assignee(session, d, world["carol"].id)


async def test_edit_returns_to_confirm(session, world):
    d, _ = await WizardService.start(session, CHAT, world["alice"], world["g1"], title="X")
    await WizardService.set_deadline_text(session, d, "завтра 10:00")
    await WizardService.set_assignee(session, d, world["alice"].id)
    WizardService.edit(d, "dl")
    assert d.step == "DEADLINE"
    await WizardService.set_deadline_text(session, d, "послезавтра 12:00")
    assert d.step == "CONFIRM"


async def test_draft_expires(session, world):
    await WizardService.start(session, CHAT, world["alice"], world["g1"], now=NOW)
    assert await WizardService.get_active(session, CHAT, world["alice"].id, now=NOW + timedelta(minutes=14))
    assert await WizardService.get_active(session, CHAT, world["alice"].id, now=NOW + timedelta(minutes=16)) is None


async def test_no_groups_at_all(session, world):
    from app.services.group_service import GroupService as GS
    stranger = await GS.upsert_user(session, 99, "x", "X", None)
    with pytest.raises(NotMember):
        await WizardService.start(session, 99, stranger, None)
