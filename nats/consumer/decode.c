/* decode.c: subject routing, protobuf decode, field-to-column mapping and ConsumerLine JSON. */
#define _GNU_SOURCE
#include "decode.h"

#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

const char GRID_SQL[] =
    "WITH claimed AS ("
    " INSERT INTO experiment.event_ids (event_id) VALUES ($1::uuid)"
    " ON CONFLICT (event_id) DO NOTHING RETURNING event_id)"
    " INSERT INTO experiment.detections"
    " (event_id, session_id, session, frame_seq, captured_at, received_at,"
    "  obstacle_count, person_detected, route_status, route_points)"
    " SELECT event_id,"
    " experiment.bind($2::text, 'epoch'::timestamptz + $10::bigint * interval '1 microsecond'),"
    " $2::text, $3::bigint,"
    " 'epoch'::timestamptz + $4::bigint * interval '1 millisecond',"
    " 'epoch'::timestamptz + $5::bigint * interval '1 millisecond',"
    " $6::integer, $7::boolean, $8::text, $9::jsonb"
    " FROM claimed";

const char SIGNAL_SQL[] =
    "INSERT INTO experiment.traffic"
    " (node_id, frame_seq, captured_at, received_at, signal, remaining_seconds, confidence)"
    " VALUES ($1::text, $2::bigint,"
    " 'epoch'::timestamptz + $3::bigint * interval '1 millisecond',"
    " 'epoch'::timestamptz + $4::bigint * interval '1 millisecond',"
    " $5::text, $6::smallint, $7::real)"
    " ON CONFLICT DO NOTHING";

static char *fmt(const char *f, ...) __attribute__((format(printf, 1, 2)));
static char *fmt(const char *f, ...) {
  va_list ap;
  char *s = NULL;
  va_start(ap, f);
  if (vasprintf(&s, f, ap) < 0) abort();
  va_end(ap);
  return s;
}

static char *dup(const char *s) {
  char *d = strdup(s);
  if (!d) abort();
  return d;
}

/* subject is prefix + one token with no dot + suffix */
static int one_token(const char *subject, const char *prefix, const char *suffix) {
  size_t lp = strlen(prefix), ls = strlen(suffix), n = strlen(subject);
  if (n <= lp + ls || strncmp(subject, prefix, lp) != 0 || strcmp(subject + n - ls, suffix) != 0)
    return 0;
  for (size_t i = lp; i < n - ls; i++)
    if (subject[i] == '.') return 0;
  return 1;
}

static Decoded reject(const char *reason) {
  Decoded d = {.kind = DECODED_REJECT, .reason = reason};
  return d;
}

Decoded decode(const char *subject, const uint8_t *data, size_t len) {
  Decoded d = {0};
  if (!subject) return reject("no subject");
  if (one_token(subject, "crosswalk.bev.", ".state")) {
    d.grid = crosswalk__grid_state__unpack(NULL, len, data);
    if (!d.grid) return reject("GridState does not decode");
    d.kind = DECODED_GRID;
  } else if (one_token(subject, "crosswalk.hh.", ".state")) {
    d.signal = crosswalk__signal_state__unpack(NULL, len, data);
    if (!d.signal) return reject("SignalState does not decode");
    d.kind = DECODED_SIGNAL;
  } else if (strncmp(subject, "hb.", 3) == 0 && subject[3] != '\0') {
    d.heartbeat = crosswalk__heartbeat__unpack(NULL, len, data);
    if (!d.heartbeat) return reject("Heartbeat does not decode");
    d.kind = DECODED_HEARTBEAT;
  } else {
    return reject("unknown subject");
  }
  return d;
}

void decoded_free(Decoded *d) {
  if (d->grid) crosswalk__grid_state__free_unpacked(d->grid, NULL);
  if (d->signal) crosswalk__signal_state__free_unpacked(d->signal, NULL);
  if (d->heartbeat) crosswalk__heartbeat__free_unpacked(d->heartbeat, NULL);
  memset(d, 0, sizeof *d);
}

void row_free(Row *r) {
  for (int i = 0; i < r->n; i++) free(r->v[i]);
  memset(r, 0, sizeof *r);
}

int is_uuid(const char *s) {
  if (!s || strlen(s) != 36) return 0;
  for (int i = 0; i < 36; i++) {
    char c = s[i];
    if (i == 8 || i == 13 || i == 18 || i == 23) {
      if (c != '-') return 0;
    } else if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F'))) {
      return 0;
    }
  }
  return 1;
}

static const char *route_text(Crosswalk__RouteStatus r) {
  switch (r) {
  case CROSSWALK__ROUTE_STATUS__ROUTE_READY: return "READY";
  case CROSSWALK__ROUTE_STATUS__ROUTE_HIDDEN: return "HIDDEN";
  case CROSSWALK__ROUTE_STATUS__ROUTE_NO_PATH: return "NO_PATH";
  default: return "UNKNOWN";
  }
}

static const char *signal_text(Crosswalk__Signal s) {
  switch (s) {
  case CROSSWALK__SIGNAL__SIGNAL_RED: return "RED";
  case CROSSWALK__SIGNAL__SIGNAL_GREEN: return "GREEN";
  default: return "UNKNOWN";
  }
}

static int signal_known(Crosswalk__Signal s) {
  return s == CROSSWALK__SIGNAL__SIGNAL_RED || s == CROSSWALK__SIGNAL__SIGNAL_GREEN;
}

/* [[x, y], ...] in the order sent; NULL when a point is not finite */
static char *points_json(const Crosswalk__GridState *g) {
  size_t cap = 3 + g->n_route_points * 64, at = 0;
  char *s = malloc(cap);
  if (!s) abort();
  s[at++] = '[';
  for (size_t i = 0; i < g->n_route_points; i++) {
    const Crosswalk__GridPoint *p = g->route_points[i];
    if (!isfinite(p->x) || !isfinite(p->y)) {
      free(s);
      return NULL;
    }
    at += (size_t)snprintf(s + at, cap - at, "%s[%.9g,%.9g]", i ? "," : "", (double)p->x, (double)p->y);
  }
  s[at++] = ']';
  s[at] = '\0';
  return s;
}

const char *grid_row(const Crosswalk__GridState *g, const char *event_id, int64_t received_ms, int64_t stored_us,
                     Row *out) {
  memset(out, 0, sizeof *out);
  if (!is_uuid(event_id)) return "Nats-Msg-Id is not a uuid";
  char *points = points_json(g);
  if (!points) return "route point is not finite";
  out->n = 10;
  out->v[0] = dup(event_id);
  out->v[1] = dup(g->session_id);
  out->v[2] = fmt("%llu", (unsigned long long)g->frame_seq);
  out->v[3] = fmt("%lld", (long long)g->captured_at_ms);
  out->v[4] = fmt("%lld", (long long)received_ms);
  out->v[5] = g->obstacle_count_known_case == CROSSWALK__GRID_STATE__OBSTACLE_COUNT_KNOWN_OBSTACLE_COUNT
                  ? fmt("%u", g->obstacle_count)
                  : NULL;
  out->v[6] = g->person == CROSSWALK__PERSON_STATE__PERSON_SEEN   ? dup("true")
              : g->person == CROSSWALK__PERSON_STATE__PERSON_NONE ? dup("false")
                                                                  : NULL;
  out->v[7] = dup(route_text(g->route));
  out->v[8] = points;
  out->v[9] = fmt("%lld", (long long)stored_us);
  return NULL;
}

/* NULL when -1 or the signal is not a known colour, whatever signal-node sent */
static int has_remaining(const Crosswalk__SignalState *s) {
  return signal_known(s->signal) && s->remaining_s != -1;
}

static int has_confidence(const Crosswalk__SignalState *s) {
  return signal_known(s->signal) && isfinite(s->signal_conf);
}

void signal_row(const Crosswalk__SignalState *s, int64_t received_ms, Row *out) {
  memset(out, 0, sizeof *out);
  out->n = 7;
  out->v[0] = dup(s->node_id);
  out->v[1] = fmt("%u", s->frame_seq);
  out->v[2] = fmt("%lld", (long long)s->ts_ms);
  out->v[3] = fmt("%lld", (long long)received_ms);
  out->v[4] = dup(signal_text(s->signal));
  out->v[5] = has_remaining(s) ? fmt("%d", s->remaining_s) : NULL;
  out->v[6] = has_confidence(s) ? fmt("%.9g", (double)s->signal_conf) : NULL;
}

/* a JSON string literal, quotes included */
static char *json_string(const char *s) {
  size_t n = strlen(s), at = 0;
  char *o = malloc(n * 6 + 3);
  if (!o) abort();
  o[at++] = '"';
  for (const unsigned char *p = (const unsigned char *)s; *p; p++) {
    if (*p == '"' || *p == '\\') {
      o[at++] = '\\';
      o[at++] = (char)*p;
    } else if (*p < 0x20) {
      at += (size_t)snprintf(o + at, 7, "\\u%04x", *p);
    } else {
      o[at++] = (char)*p;
    }
  }
  o[at++] = '"';
  o[at] = '\0';
  return o;
}

char *signal_line(const Crosswalk__SignalState *s, int64_t received_ms) {
  char *node = json_string(s->node_id);
  char remaining[16] = "null", confidence[32] = "null";
  if (has_remaining(s)) snprintf(remaining, sizeof remaining, "%d", s->remaining_s);
  if (has_confidence(s)) snprintf(confidence, sizeof confidence, "%.9g", (double)s->signal_conf);
  char *line = fmt("{\"kind\":\"signal\",\"node_id\":%s,\"signal\":\"%s\",\"remaining_seconds\":%s,"
                   "\"confidence\":%s,\"frame_seq\":%u,\"captured_at_ms\":%lld,\"received_at_ms\":%lld}\n",
                   node, signal_text(s->signal), remaining, confidence, s->frame_seq, (long long)s->ts_ms,
                   (long long)received_ms);
  free(node);
  return line;
}

char *heartbeat_line(const Crosswalk__Heartbeat *h, int64_t received_ms) {
  char *node = json_string(h->node_id);
  char fps[32] = "null";
  if (isfinite(h->fps)) snprintf(fps, sizeof fps, "%.9g", (double)h->fps);
  char *line = fmt("{\"kind\":\"heartbeat\",\"node_id\":%s,\"online\":%s,\"fps\":%s,\"ts_ms\":%lld,"
                   "\"received_at_ms\":%lld}\n",
                   node, h->online ? "true" : "false", fps, (long long)h->ts_ms, (long long)received_ms);
  free(node);
  return line;
}

SaveFailure classify_sqlstate(const char *sqlstate, uint64_t delivered) {
  /* Classes where the same statement can succeed later: connection (08), transaction state (25),
   * rollback (40: deadlock, serialization), resources (53), object state (55: lock not available),
   * operator intervention (57), system (58), internal (XX). Unknown (NULL) counts as one of them. */
  static const char retry[][3] = {"08", "25", "40", "53", "55", "57", "58", "XX"};
  if (delivered >= SAVE_MAX_DELIVERIES) return SAVE_REJECT;
  if (sqlstate == NULL) return SAVE_RETRY;
  for (size_t i = 0; i < sizeof retry / sizeof retry[0]; i++)
    if (strncmp(sqlstate, retry[i], 2) == 0) return SAVE_RETRY;
  return SAVE_REJECT;
}
