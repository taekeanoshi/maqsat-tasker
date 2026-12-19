CREATE TABLE IF NOT EXISTS public.ai_spend (
  month VARCHAR PRIMARY KEY,
  usd NUMERIC(12, 6) NOT NULL DEFAULT 0,
  calls INTEGER NOT NULL DEFAULT 0,
  input_tokens BIGINT NOT NULL DEFAULT 0,
  output_tokens BIGINT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS public.ai_requests (
  id BIGSERIAL PRIMARY KEY,
  chat_id BIGINT NOT NULL,
  message_id BIGINT NOT NULL,
  user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_ai_request UNIQUE (chat_id, message_id)
);
CREATE INDEX IF NOT EXISTS ix_ai_requests_user_id ON public.ai_requests(user_id, created_at);

CREATE TABLE IF NOT EXISTS public.synthesia_watch (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  group_id UUID NOT NULL REFERENCES public.groups(id) ON DELETE CASCADE,
  active BOOLEAN NOT NULL DEFAULT true,
  since TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT uq_synthesia_watch UNIQUE (group_id)
);

CREATE TABLE IF NOT EXISTS public.synthesia_seen (
  video_id VARCHAR PRIMARY KEY,
  status VARCHAR NOT NULL,
  seen_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE public.ai_spend ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.synthesia_watch ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.synthesia_seen ENABLE ROW LEVEL SECURITY;
