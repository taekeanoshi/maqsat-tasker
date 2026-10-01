ALTER TABLE public.groups ADD COLUMN digest_enabled BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE public.users ADD COLUMN digest_dm BOOLEAN NOT NULL DEFAULT TRUE;

CREATE TABLE public.task_drafts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  chat_id BIGINT NOT NULL,
  user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
  group_id UUID REFERENCES public.groups(id) ON DELETE CASCADE,
  step VARCHAR NOT NULL DEFAULT 'DEADLINE' CHECK (step IN ('GROUP','DEADLINE','ASSIGNEE','TEXT','CONFIRM')),
  deadline TIMESTAMPTZ,
  assignee_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
  preferred_assignee_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
  title TEXT,
  repeat VARCHAR NOT NULL DEFAULT 'NONE' CHECK (repeat IN ('NONE','DAILY','WEEKLY','MONTHLY')),
  priority VARCHAR NOT NULL DEFAULT 'MEDIUM' CHECK (priority IN ('LOW','MEDIUM','HIGH','URGENT')),
  message_id BIGINT,
  source VARCHAR NOT NULL DEFAULT 'COMMAND',
  hint TEXT,
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_draft_chat_user UNIQUE (chat_id, user_id)
);
CREATE INDEX ix_task_drafts_expires ON public.task_drafts(expires_at);

CREATE TABLE public.recurring_tasks (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  group_id UUID NOT NULL REFERENCES public.groups(id) ON DELETE CASCADE,
  creator_id UUID NOT NULL REFERENCES public.users(id),
  assignee_id UUID REFERENCES public.users(id),
  title VARCHAR NOT NULL,
  description TEXT,
  priority VARCHAR NOT NULL DEFAULT 'MEDIUM' CHECK (priority IN ('LOW','MEDIUM','HIGH','URGENT')),
  frequency VARCHAR NOT NULL CHECK (frequency IN ('DAILY','WEEKLY','MONTHLY')),
  month_day SMALLINT,
  lead_hours INTEGER NOT NULL DEFAULT 24,
  next_deadline_at TIMESTAMPTZ NOT NULL,
  active BOOLEAN NOT NULL DEFAULT TRUE,
  last_created_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_recurring_due ON public.recurring_tasks(next_deadline_at) WHERE active;
CREATE INDEX ix_recurring_group ON public.recurring_tasks(group_id);

CREATE TABLE public.subtasks (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id UUID NOT NULL REFERENCES public.tasks(id) ON DELETE CASCADE,
  title VARCHAR NOT NULL,
  done BOOLEAN NOT NULL DEFAULT FALSE,
  position INTEGER NOT NULL DEFAULT 0,
  done_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_subtasks_task ON public.subtasks(task_id);

CREATE TABLE public.digest_log (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  chat_id BIGINT NOT NULL,
  kind VARCHAR NOT NULL CHECK (kind IN ('DAILY','WEEKLY','DBCHECK')),
  for_date DATE NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_digest_once UNIQUE (chat_id, kind, for_date)
);

CREATE TABLE public.scheduled_deletions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  chat_id BIGINT NOT NULL,
  message_id BIGINT NOT NULL,
  delete_at TIMESTAMPTZ NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_scheduled_deletions_due ON public.scheduled_deletions(delete_at);

ALTER TABLE public.task_drafts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.recurring_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.subtasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.digest_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.scheduled_deletions ENABLE ROW LEVEL SECURITY;
