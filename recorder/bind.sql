-- recorder/bind.sql: experiment.bind (design doc › Server › Recorder › Session API, Processes).
-- Applied after recorder/schema.sql. Safe to run again: DROP IF EXISTS and CREATE OR REPLACE, then
-- REVOKE and GRANT.
--
-- Called for the session of every /view reply Bun proxies (recorder/session.ts) and for every
-- GridState, in the statement that writes its row (nats/consumer/). seen_at is when that message
-- reached the Server: the consumer passes its JetStream store time, so a replayed backlog keeps its own
-- order; the /view proxy passes none, which means now. Returns the experiment.sessions.id of the
-- recording that session belongs to:
--   a session that names a recording gets it, open or closed;
--   a new session seen before the open recording's own session (or, for a Restart's recording
--   with no stream_id yet, before that Restart) is a dead one from the backlog: it gets a closed,
--   empty recording of its own at its seen_at, and the open recording is left alone;
--   otherwise a new session binds the open recording if it has no stream_id yet (a Restart's);
--   otherwise it closes the open recording and opens one for itself with no name.
-- The lock orders every bind against every Restart, which takes the same lock.

BEGIN;

DROP FUNCTION IF EXISTS experiment.bind(text);

CREATE OR REPLACE FUNCTION experiment.bind(session text, seen_at timestamptz DEFAULT NULL) RETURNS uuid
LANGUAGE plpgsql
SET search_path = pg_catalog
AS $$
DECLARE
  recording uuid;
  open_id uuid;
  open_stream text;
  open_started timestamptz;
  open_seen timestamptz;
  seen timestamptz;
  cut timestamptz;
BEGIN
  IF session IS NULL THEN
    RETURN NULL;
  END IF;

  LOCK TABLE experiment.sessions IN SHARE ROW EXCLUSIVE MODE;

  SELECT id INTO recording FROM experiment.sessions s WHERE s.stream_id = bind.session;
  IF FOUND THEN
    RETURN recording;
  END IF;

  -- Read after the lock, so the close follows every earlier writer; greatest() keeps the CHECK.
  cut := clock_timestamp();
  seen := coalesce(bind.seen_at, cut);

  SELECT s.id, s.stream_id, s.started_at, s.seen_at INTO open_id, open_stream, open_started, open_seen
  FROM experiment.sessions s WHERE s.ended_at IS NULL;

  IF FOUND AND seen < coalesce(open_seen, open_started) THEN
    INSERT INTO experiment.sessions (started_at, ended_at, seen_at, stream_id)
    VALUES (seen, seen, seen, bind.session)
    RETURNING id INTO recording;
    RETURN recording;
  END IF;

  IF FOUND AND open_stream IS NULL THEN
    UPDATE experiment.sessions s SET stream_id = bind.session, seen_at = seen WHERE s.id = open_id;
    RETURN open_id;
  END IF;

  IF open_id IS NOT NULL THEN
    cut := greatest(cut, open_started);
    UPDATE experiment.sessions s SET ended_at = cut WHERE s.id = open_id;
  END IF;

  INSERT INTO experiment.sessions (started_at, seen_at, stream_id) VALUES (cut, seen, bind.session)
  RETURNING id INTO recording;
  RETURN recording;
END
$$;

REVOKE ALL ON FUNCTION experiment.bind(text, timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION experiment.bind(text, timestamptz) TO recorder;

COMMIT;
