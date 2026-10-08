ALTER TABLE public.reminders ADD COLUMN IF NOT EXISTS repeat VARCHAR NOT NULL DEFAULT 'NONE';
ALTER TABLE public.reminders ADD COLUMN IF NOT EXISTS anchor_day SMALLINT;
ALTER TABLE public.reminders ADD COLUMN IF NOT EXISTS tz VARCHAR;
ALTER TABLE public.reminders ADD COLUMN IF NOT EXISTS occurrences INTEGER NOT NULL DEFAULT 0;
ALTER TABLE public.reminders DROP CONSTRAINT IF EXISTS reminders_repeat_check;
ALTER TABLE public.reminders ADD CONSTRAINT reminders_repeat_check CHECK (repeat IN ('NONE','DAILY','WEEKDAYS','WEEKLY','MONTHLY','YEARLY'));
ALTER TABLE public.reminders DROP CONSTRAINT IF EXISTS reminders_lead_check;
ALTER TABLE public.reminders ADD CONSTRAINT reminders_lead_check CHECK (lead IN ('AT','H1','D1','CUSTOM','PLAN'));

ALTER TABLE public.reminder_drafts ADD COLUMN IF NOT EXISTS repeat VARCHAR NOT NULL DEFAULT 'NONE';
ALTER TABLE public.reminder_drafts ADD COLUMN IF NOT EXISTS anchor_day SMALLINT;

CREATE TABLE IF NOT EXISTS public.personal_lists (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
  title VARCHAR NOT NULL,
  kind VARCHAR NOT NULL DEFAULT 'LIST' CHECK (kind IN ('INBOX','LIST')),
  emoji VARCHAR,
  chat_id BIGINT,
  message_id BIGINT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_personal_lists_user ON public.personal_lists(user_id);

CREATE TABLE IF NOT EXISTS public.personal_items (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  list_id UUID NOT NULL REFERENCES public.personal_lists(id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  done BOOLEAN NOT NULL DEFAULT false,
  done_at TIMESTAMPTZ,
  due_at TIMESTAMPTZ,
  position INTEGER NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_personal_items_list ON public.personal_items(list_id);
CREATE INDEX IF NOT EXISTS ix_personal_items_user_done ON public.personal_items(user_id, done);

CREATE TABLE IF NOT EXISTS public.day_plans (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
  for_date DATE NOT NULL,
  blocks TEXT NOT NULL,
  accepted BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_day_plan_user_date UNIQUE (user_id, for_date)
);

CREATE TABLE IF NOT EXISTS public.focus_sessions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
  chat_id BIGINT NOT NULL,
  label TEXT,
  minutes SMALLINT NOT NULL,
  break_minutes SMALLINT NOT NULL DEFAULT 5,
  round SMALLINT NOT NULL DEFAULT 1,
  status VARCHAR NOT NULL DEFAULT 'RUNNING' CHECK (status IN ('RUNNING','BREAK','WAITING','DONE')),
  started_at TIMESTAMPTZ NOT NULL,
  ends_at TIMESTAMPTZ,
  focused_seconds INTEGER NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_focus_due ON public.focus_sessions(status, ends_at);
CREATE INDEX IF NOT EXISTS ix_focus_user ON public.focus_sessions(user_id, started_at);

ALTER TABLE public.personal_lists ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.personal_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.day_plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.focus_sessions ENABLE ROW LEVEL SECURITY
