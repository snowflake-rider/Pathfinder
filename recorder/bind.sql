-- recorder/bind.sql: experiment.bind (design doc › Mac mini › Recorder › Session API, Processes).
-- Applied after recorder/schema.sql. Safe to run again: CREATE OR REPLACE, then REVOKE and GRANT.
--
-- Called for the session of every /view reply Bun proxies (recorder/session.ts) and for every
-- GridState, in the statement that writes its row (nats/consumer/). Returns the
-- experiment.sessions.id of the recording that session belongs to:
--   a session that names a recording gets it, open or closed;
--   a new session binds the open recording if it has no stream_id yet (a Restart's);
--   otherwise it closes the open recording and opens one for itself with no name.
-- The lock orders every bind against every Restart, which takes the same lock.

BEGIN;

CREATE OR REPLACE FUNCTION experiment.bind(session text) RETURNS uuid
LANGUAGE plpgsql STRICT
SET search_path = pg_catalog
AS $$
DECLARE
  recording uuid;
  open_id uuid;
  open_stream text;
  open_started timestamptz;
  cut timestamptz;
BEGIN
  LOCK TABLE experiment.sessions IN SHARE ROW EXCLUSIVE MODE;

  SELECT id INTO recording FROM experiment.sessions WHERE stream_id = bind.session;
  IF FOUND THEN
    RETURN recording;
  END IF;

  SELECT id, stream_id, started_at INTO open_id, open_stream, open_started
  FROM experiment.sessions WHERE ended_at IS NULL;

  IF FOUND AND open_stream IS NULL THEN
    UPDATE experiment.sessions SET stream_id = bind.session WHERE id = open_id;
    RETURN open_id;
  END IF;

  -- Read after the lock, so the close follows every earlier writer; greatest() keeps the CHECK.
  cut := clock_timestamp();
  IF open_id IS NOT NULL THEN
    cut := greatest(cut, open_started);
    UPDATE experiment.sessions SET ended_at = cut WHERE id = open_id;
  END IF;

  INSERT INTO experiment.sessions (started_at, stream_id) VALUES (cut, bind.session)
  RETURNING id INTO recording;
  RETURN recording;
END
$$;

REVOKE ALL ON FUNCTION experiment.bind(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION experiment.bind(text) TO recorder;

COMMIT;
