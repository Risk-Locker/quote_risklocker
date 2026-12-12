-- 130_gemini_call_log_job_traceability.sql
-- Additive nullable traceability columns on gemini_api_call_logs so AI Fleet telemetry
-- rows link directly to the originating extraction job, upload run, filename, and session.

ALTER TABLE public.gemini_api_call_logs
    ADD COLUMN IF NOT EXISTS job_id UUID NULL,
    ADD COLUMN IF NOT EXISTS upload_run_id UUID NULL,
    ADD COLUMN IF NOT EXISTS filename VARCHAR(255) NULL,
    ADD COLUMN IF NOT EXISTS session_id UUID NULL;

CREATE INDEX IF NOT EXISTS ix_gemini_call_logs_job_id
    ON public.gemini_api_call_logs (job_id)
    WHERE job_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS ix_gemini_call_logs_status_created
    ON public.gemini_api_call_logs (is_success, created_at DESC);
