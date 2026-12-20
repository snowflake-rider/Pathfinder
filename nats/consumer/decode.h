/* decode.h: the consumer's pure half (design doc › Mac mini › Recorder › Consumer,
 * Mac mini › Protobuf plan › Field to column mapping). No I/O, no clock: topst-consumer.c
 * passes in the bytes, the Nats-Msg-Id header and the received_at stamp. */
#ifndef TOPST_CONSUMER_DECODE_H
#define TOPST_CONSUMER_DECODE_H

#include <stddef.h>
#include <stdint.h>

#include "crosswalk.pb-c.h"

typedef enum { DECODED_GRID, DECODED_SIGNAL, DECODED_HEARTBEAT, DECODED_REJECT } DecodedKind;

typedef struct {
  DecodedKind kind;
  Crosswalk__GridState *grid;     /* DECODED_GRID */
  Crosswalk__SignalState *signal; /* DECODED_SIGNAL */
  Crosswalk__Heartbeat *heartbeat; /* DECODED_HEARTBEAT */
  const char *reason;             /* DECODED_REJECT, a static string */
} Decoded;

/* Picks the message type from the subject: crosswalk.bev.<node>.state is a GridState,
 * crosswalk.hh.<node>.state a SignalState, hb.<node> a Heartbeat. */
Decoded decode(const char *subject, const uint8_t *data, size_t len);
void decoded_free(Decoded *d);

/* Query parameters as libpq takes them: text values, NULL for SQL NULL. */
#define ROW_MAX_PARAMS 10
typedef struct {
  int n;
  char *v[ROW_MAX_PARAMS];
} Row;
void row_free(Row *r);

/* $1 event_id, $2 session, $3 frame_seq, $4 captured_at_ms, $5 received_at_ms,
 * $6 obstacle_count, $7 person_detected, $8 route_status, $9 route_points,
 * $10 stored_at_us: the JetStream store time (Mac clock), experiment.bind's seen_at. */
extern const char GRID_SQL[];
/* $1 node_id, $2 frame_seq, $3 captured_at_ms, $4 received_at_ms, $5 signal,
 * $6 remaining_seconds, $7 confidence. */
extern const char SIGNAL_SQL[];

/* Returns NULL on success, else a reject reason. event_id is the Nats-Msg-Id header, never derived.
 * stored_us is the message's JetStream store time in microseconds since the epoch. */
const char *grid_row(const Crosswalk__GridState *g, const char *event_id, int64_t received_ms, int64_t stored_us,
                     Row *out);
void signal_row(const Crosswalk__SignalState *s, int64_t received_ms, Row *out);

/* One ConsumerLine (recorder/contracts.ts) with a trailing newline; the caller frees it. */
char *signal_line(const Crosswalk__SignalState *s, int64_t received_ms);
char *heartbeat_line(const Crosswalk__Heartbeat *h, int64_t received_ms);

/* 1 for a canonical lowercase or uppercase 8-4-4-4-12 uuid. */
int is_uuid(const char *s);

/* What a failed save does. An error a retry cannot fix (data 22, constraint 23, undefined function,
 * table or column and privilege 42, a missing schema 3F, a function's own error P0, and every other
 * class not listed in decode.c) is terminated at once. The rest is redelivered, but a message on its
 * SAVE_MAX_DELIVERIES-th delivery is terminated too, so no message is retried forever. delivered is
 * the JetStream delivery count, 1 the first time. */
#define SAVE_MAX_DELIVERIES 60 /* about a minute of redeliveries at the consumer's 1 s delay */
typedef enum { SAVE_RETRY, SAVE_REJECT } SaveFailure;
SaveFailure classify_sqlstate(const char *sqlstate, uint64_t delivered);

#endif
