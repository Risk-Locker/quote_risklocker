-- 134_per_quotation_checked_and_task_override.sql
-- Per-quotation Checked tracking on sessions & tenure_quote_tasks,
-- plus assignment_overridden flag so manual Unassigned / reassigned PIC persists cleanly.

-- 1. Per-session Checked metadata (strictly per quotation workspace)
ALTER TABLE public.sessions
    ADD COLUMN IF NOT EXISTS checked_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS checked_by_id UUID REFERENCES public.users(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS ix_sessions_checked_at
    ON public.sessions (checked_at)
    WHERE checked_at IS NOT NULL;

-- 2. Per-quote-task Checked metadata & explicit assignment override flag
ALTER TABLE public.tenure_quote_tasks
    ADD COLUMN IF NOT EXISTS checked_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS checked_by_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS assignment_overridden BOOLEAN NOT NULL DEFAULT FALSE;

-- 3. Idempotent backfill from tenure.checked_session_id -> sessions.checked_at / checked_by_id
UPDATE public.sessions AS s
SET
    checked_at = COALESCE(s.checked_at, t.checked_at, NOW()),
    checked_by_id = COALESCE(s.checked_by_id, t.checked_by_id)
FROM public.insurance_tenures AS t
WHERE t.checked_session_id = s.id
  AND t.deleted_at IS NULL
  AND s.checked_at IS NULL;
