CREATE TABLE IF NOT EXISTS public.reminders (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
  origin_chat_id BIGINT,
  text TEXT NOT NULL,
  event_at TIMESTAMPTZ NOT NULL,
  remind_at TIMESTAMPTZ NOT NULL,
  lead VARCHAR NOT NULL DEFAULT 'AT' CHECK (lead IN ('AT','H1','D1','CUSTOM')),
  status VARCHAR NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','SENT','FAILED','CANCELLED')),
  sent_at TIMESTAMPTZ,
  retry_count INTEGER NOT NULL DEFAULT 0,
  last_error TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_reminders_due ON public.reminders(status, remind_at);
CREATE INDEX IF NOT EXISTS ix_reminders_user ON public.reminders(user_id, status);

CREATE TABLE IF NOT EXISTS public.reminder_drafts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  chat_id BIGINT NOT NULL,
  user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
  step VARCHAR NOT NULL DEFAULT 'WHEN' CHECK (step IN ('WHEN','TEXT','LEAD','CUSTOM')),
  event_at TIMESTAMPTZ,
  text TEXT,
  message_id BIGINT,
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_reminder_draft_chat_user UNIQUE (chat_id, user_id)
);

CREATE INDEX IF NOT EXISTS ix_tasks_group_status_deadline ON public.tasks(group_id, status, deadline);
CREATE INDEX IF NOT EXISTS ix_tasks_assignee_status ON public.tasks(assignee_id, status);

ALTER TABLE public.digest_log DROP CONSTRAINT IF EXISTS digest_log_kind_check;
ALTER TABLE public.digest_log ADD CONSTRAINT digest_log_kind_check CHECK (kind IN ('DAILY','WEEKLY','DBCHECK','SETUP'));

ALTER TABLE public.reminders ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.reminder_drafts ENABLE ROW LEVEL SECURITY
