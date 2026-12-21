-- recorder/schema.sql: the rebuild's one migration (design doc › Server › Recorder › Tables).
-- Tables, the timeline view, the role and its grants. No functions: experiment.bind lives in
-- recorder/bind.sql, applied after this file, which also grants EXECUTE on it to recorder.
-- Field-to-column rules: Server › Protobuf plan › Field to column mapping. Unknown or absent
-- values are NULL, or 'UNKNOWN' in the NOT NULL route_status and signal, never 0.
-- Safe to run again: every statement is IF NOT EXISTS or OR REPLACE.

BEGIN;

CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE SCHEMA IF NOT EXISTS experiment;

-- One row per recording. experiment.bind and the Restart in recorder/session.ts are its only writers.
CREATE TABLE IF NOT EXISTS experiment.sessions (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name       text CHECK (name ~ '[^[:space:]]'),            -- the Restart's optional name; NULL when no Restart opened it
  started_at timestamptz NOT NULL DEFAULT now(),            -- Server clock
  ended_at   timestamptz CHECK (ended_at >= started_at),    -- Server clock; NULL while open
  stream_id  text CHECK (stream_id ~ '^[a-f0-9]{32}$'),     -- the SessionId; NULL on a Restart's recording until its session is first seen
  seen_at    timestamptz                                    -- Server clock: when that session's first message reached the Server; NULL while stream_id is
);
-- At most one recording is open.
CREATE UNIQUE INDEX IF NOT EXISTS one_active_session
  ON experiment.sessions ((true)) WHERE ended_at IS NULL;
-- One SessionId names one recording.
CREATE UNIQUE INDEX IF NOT EXISTS one_session_per_stream
  ON experiment.sessions (stream_id) WHERE stream_id IS NOT NULL;

-- The duplicate claim for grid rows; it outlives the JetStream duplicate window. Light rows claim nothing.
CREATE TABLE IF NOT EXISTS experiment.event_ids (
  event_id uuid PRIMARY KEY
);

-- One row per GridState.
CREATE TABLE IF NOT EXISTS experiment.detections (
  event_id        uuid NOT NULL,                                          -- the Nats-Msg-Id header, never derived
  session_id      uuid NOT NULL REFERENCES experiment.sessions (id),      -- the recording experiment.bind picks
  session         text NOT NULL CHECK (session ~ '^[a-f0-9]{32}$'),        -- GridState.session_id, the SessionId
  frame_seq       bigint NOT NULL CHECK (frame_seq >= 0),                 -- GridState.frame_seq
  cam_id          text NOT NULL DEFAULT 'grid-cam' CHECK (cam_id = 'grid-cam'),
  captured_at     timestamptz NOT NULL,                                   -- GridState.captured_at_ms, Pi160 wall clock
  received_at     timestamptz NOT NULL DEFAULT now(),                     -- set by the consumer, Server clock
  obstacle_count  integer CHECK (obstacle_count >= 0),                    -- NULL when absent
  person_detected boolean,                                                -- SEEN true, NONE false, UNKNOWN NULL
  route_status    text NOT NULL CHECK (route_status IN ('READY', 'HIDDEN', 'NO_PATH', 'UNKNOWN')),
  route_points    jsonb NOT NULL DEFAULT '[]'::jsonb,                     -- [[x, y], ...] in grid cells, START [0, 0] to GOAL [8, 10]
  CHECK (CASE WHEN jsonb_typeof(route_points) = 'array'
              THEN (route_status = 'READY') = (jsonb_array_length(route_points) > 0)
              ELSE false END),
  PRIMARY KEY (event_id, captured_at)
);

-- One row per SignalState. Not bound to a session; the timeline joins it by received_at.
CREATE TABLE IF NOT EXISTS experiment.traffic (
  node_id           text NOT NULL,                                        -- SignalState.node_id
  frame_seq         bigint NOT NULL CHECK (frame_seq >= 0),               -- SignalState.frame_seq (uint32)
  cam_id            text NOT NULL DEFAULT 'traffic-cam' CHECK (cam_id = 'traffic-cam'),
  captured_at       timestamptz NOT NULL,                                 -- SignalState.ts_ms, Pi 5 clock, data only
  received_at       timestamptz NOT NULL,                                 -- set by the consumer, Server clock
  signal            text NOT NULL CHECK (signal IN ('RED', 'GREEN', 'UNKNOWN')),
  remaining_seconds smallint,                                             -- NULL when -1 or the signal is UNKNOWN
  confidence        real CHECK (confidence BETWEEN 0 AND 1),              -- NULL when the signal is UNKNOWN
  CHECK (signal <> 'UNKNOWN' OR remaining_seconds IS NULL),
  PRIMARY KEY (node_id, captured_at, frame_seq)                           -- drops a redelivered reading
);

SELECT create_hypertable('experiment.detections', by_range('captured_at', INTERVAL '1 day'),
                         if_not_exists => true);
SELECT create_hypertable('experiment.traffic', by_range('captured_at', INTERVAL '1 day'),
                         if_not_exists => true);
CREATE INDEX IF NOT EXISTS detections_by_session ON experiment.detections (session_id, captured_at);
CREATE INDEX IF NOT EXISTS traffic_by_received ON experiment.traffic (received_at);

-- The newest grid reading and the newest light reading per recording per second, both bucketed
-- on received_at (Server clock), so no Pi clock is compared with the Server's.
CREATE OR REPLACE VIEW experiment.timeline AS
WITH grid AS (
  SELECT DISTINCT ON (session_id, bucket)
    session_id, time_bucket('1 second', received_at) AS bucket,
    obstacle_count, person_detected, route_status, route_points
  FROM experiment.detections
  ORDER BY session_id, bucket, frame_seq DESC
), lights AS (
  -- a light row belongs to the recording whose [started_at, ended_at) holds its received_at
  SELECT DISTINCT ON (s.id, bucket)
    s.id AS session_id, time_bucket('1 second', t.received_at) AS bucket,
    t.node_id, t.signal, t.remaining_seconds, t.confidence
  FROM experiment.traffic AS t
  JOIN experiment.sessions AS s
    ON t.received_at >= s.started_at
   AND (s.ended_at IS NULL OR t.received_at < s.ended_at)
  ORDER BY s.id, bucket, t.received_at DESC, t.node_id, t.captured_at DESC, t.frame_seq DESC
)
SELECT session_id, bucket, node_id, signal, remaining_seconds, confidence,
       obstacle_count, person_detected, route_status, route_points
FROM grid FULL OUTER JOIN lights USING (session_id, bucket)
ORDER BY session_id, bucket;

-- One role, recorder, for recorder/main.ts and nats/consumer/. Its password, if any, is set by
-- whoever starts the database (recorder/compose.yml), never here.
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'recorder') THEN
    CREATE ROLE recorder LOGIN;
  END IF;
END
$$;
GRANT USAGE ON SCHEMA experiment TO recorder;
GRANT SELECT, INSERT ON experiment.sessions, experiment.event_ids,
                        experiment.detections, experiment.traffic TO recorder;
-- experiment.bind and the Restart set stream_id and ended_at, and LOCK TABLE ... IN SHARE ROW
-- EXCLUSIVE MODE needs UPDATE on the whole table, not only on columns.
GRANT UPDATE ON experiment.sessions TO recorder;
GRANT SELECT ON experiment.timeline TO recorder;

COMMIT;
