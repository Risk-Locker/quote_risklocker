-- 135_notification_portal_scope.sql
-- Scope in-app notifications by portal ('platform' | 'motor' | 'non_motor')
-- so Motor and Non-Motor portals surface clean portal-aware Inbox counts.

ALTER TABLE public.notifications
    ADD COLUMN IF NOT EXISTS portal VARCHAR(24) NOT NULL DEFAULT 'platform';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'notifications_portal_check'
          AND conrelid = 'public.notifications'::regclass
    ) THEN
        ALTER TABLE public.notifications
            ADD CONSTRAINT notifications_portal_check
            CHECK (portal IN ('platform', 'motor', 'non_motor'));
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS idx_notifications_recipient_portal_created
    ON public.notifications (recipient_id, portal, created_at DESC);
