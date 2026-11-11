CREATE TABLE IF NOT EXISTS public.report_subscribers (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  group_id UUID NOT NULL REFERENCES public.groups(id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
  active BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_report_sub UNIQUE (group_id, user_id)
);

CREATE TABLE IF NOT EXISTS public.reports (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  group_id UUID NOT NULL REFERENCES public.groups(id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
  for_date DATE NOT NULL,
  done_text TEXT,
  plan_text TEXT,
  status VARCHAR NOT NULL DEFAULT 'DONE',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_report_day UNIQUE (group_id, user_id, for_date)
);
CREATE INDEX IF NOT EXISTS ix_reports_group_date ON public.reports(group_id, for_date DESC);

CREATE TABLE IF NOT EXISTS public.report_sessions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  group_id UUID NOT NULL REFERENCES public.groups(id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
  chat_id BIGINT NOT NULL,
  stage VARCHAR NOT NULL DEFAULT 'DONE',
  done_text TEXT,
  msg_ids TEXT NOT NULL DEFAULT '',
  for_date DATE NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL,
  CONSTRAINT uq_report_session UNIQUE (group_id, user_id)
);

ALTER TABLE public.report_subscribers ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.report_sessions ENABLE ROW LEVEL SECURITY;
