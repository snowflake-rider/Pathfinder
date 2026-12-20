/* test_decode.c: message-to-row and ConsumerLine rules of decode.c, on bytes packed with protobuf-c. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "decode.h"

static int failures;

#define CHECK(cond)                                                                                \
  do {                                                                                             \
    if (!(cond)) {                                                                                 \
      fprintf(stderr, "%s:%d: CHECK(%s)\n", __FILE__, __LINE__, #cond);                            \
      failures++;                                                                                  \
    }                                                                                              \
  } while (0)

static int eq(const char *a, const char *b) { return (a == NULL && b == NULL) || (a && b && strcmp(a, b) == 0); }

#define EVENT "3b241101-e2bb-4255-8caf-4136c566a962"
#define SESSION "0123456789abcdef0123456789abcdef"

static Decoded roundtrip_grid(const Crosswalk__GridState *g) {
  static uint8_t buf[4096];
  size_t n = crosswalk__grid_state__pack(g, buf);
  return decode("crosswalk.bev.bev-01.state", buf, n);
}

static Decoded roundtrip_signal(const Crosswalk__SignalState *s) {
  static uint8_t buf[512];
  size_t n = crosswalk__signal_state__pack(s, buf);
  return decode("crosswalk.hh.hh-01.state", buf, n);
}

static void test_grid_ready(void) {
  Crosswalk__GridPoint p0 = CROSSWALK__GRID_POINT__INIT, p1 = CROSSWALK__GRID_POINT__INIT,
                       p2 = CROSSWALK__GRID_POINT__INIT;
  p1.x = 4.5f, p1.y = 5;
  p2.x = 8, p2.y = 10;
  Crosswalk__GridPoint *pts[] = {&p0, &p1, &p2};
  Crosswalk__GridState g = CROSSWALK__GRID_STATE__INIT;
  g.event_id = EVENT;
  g.session_id = SESSION;
  g.frame_seq = 0;
  g.captured_at_ms = 1766200000123;
  g.person = CROSSWALK__PERSON_STATE__PERSON_NONE;
  g.obstacle_count_known_case = CROSSWALK__GRID_STATE__OBSTACLE_COUNT_KNOWN_OBSTACLE_COUNT;
  g.obstacle_count = 0;
  g.route = CROSSWALK__ROUTE_STATUS__ROUTE_READY;
  g.n_route_points = 3;
  g.route_points = pts;

  Decoded d = roundtrip_grid(&g);
  CHECK(d.kind == DECODED_GRID);
  Row r;
  CHECK(grid_row(d.grid, EVENT, 1766200000999, 1766200000456789LL, &r) == NULL);
  CHECK(r.n == 10);
  CHECK(eq(r.v[0], EVENT));
  CHECK(eq(r.v[1], SESSION));
  CHECK(eq(r.v[2], "0"));
  CHECK(eq(r.v[3], "1766200000123"));
  CHECK(eq(r.v[4], "1766200000999"));
  CHECK(eq(r.v[5], "0")); /* a known zero stays 0 */
  CHECK(eq(r.v[6], "false"));
  CHECK(eq(r.v[7], "READY"));
  CHECK(eq(r.v[8], "[[0,0],[4.5,5],[8,10]]"));
  CHECK(eq(r.v[9], "1766200000456789")); /* JetStream store time, bind's seen_at */
  row_free(&r);
  decoded_free(&d);
}

static void test_grid_unknowns(void) {
  Crosswalk__GridState g = CROSSWALK__GRID_STATE__INIT; /* PERSON_UNKNOWN, no count, ROUTE_UNKNOWN */
  g.session_id = SESSION;
  g.frame_seq = 18446744073709551615ULL;
  Decoded d = roundtrip_grid(&g);
  CHECK(d.kind == DECODED_GRID);
  Row r;
  CHECK(grid_row(d.grid, EVENT, 1, 1, &r) == NULL);
  CHECK(r.v[5] == NULL);
  CHECK(r.v[6] == NULL);
  CHECK(eq(r.v[7], "UNKNOWN"));
  CHECK(eq(r.v[8], "[]"));
  CHECK(eq(r.v[2], "18446744073709551615")); /* past bigint: the database rejects it (22003) */
  row_free(&r);
  decoded_free(&d);

  g.person = CROSSWALK__PERSON_STATE__PERSON_SEEN;
  g.route = CROSSWALK__ROUTE_STATUS__ROUTE_HIDDEN;
  d = roundtrip_grid(&g);
  CHECK(grid_row(d.grid, EVENT, 1, 1, &r) == NULL);
  CHECK(eq(r.v[6], "true"));
  CHECK(eq(r.v[7], "HIDDEN"));
  row_free(&r);
  decoded_free(&d);
}

static void test_grid_rejects(void) {
  Crosswalk__GridPoint p = CROSSWALK__GRID_POINT__INIT;
  p.x = NAN;
  Crosswalk__GridPoint *pts[] = {&p};
  Crosswalk__GridState g = CROSSWALK__GRID_STATE__INIT;
  g.session_id = SESSION;
  Decoded d = roundtrip_grid(&g);
  Row r;
  CHECK(grid_row(d.grid, NULL, 1, 1, &r) != NULL); /* no Nats-Msg-Id */
  CHECK(grid_row(d.grid, "not-a-uuid", 1, 1, &r) != NULL);
  decoded_free(&d);
  g.n_route_points = 1;
  g.route_points = pts;
  d = roundtrip_grid(&g);
  CHECK(grid_row(d.grid, EVENT, 1, 1, &r) != NULL); /* a NaN point never reaches the row */
  decoded_free(&d);
}

static void test_signal_rules(void) {
  Crosswalk__SignalState s = CROSSWALK__SIGNAL_STATE__INIT;
  s.node_id = "hh-01";
  s.ts_ms = 1766200000500;
  s.signal = CROSSWALK__SIGNAL__SIGNAL_RED;
  s.remaining_s = -1;
  s.signal_conf = 0.75f;
  s.frame_seq = 0;
  Decoded d = roundtrip_signal(&s);
  CHECK(d.kind == DECODED_SIGNAL);
  Row r;
  signal_row(d.signal, 1766200000600, &r);
  CHECK(r.n == 7);
  CHECK(eq(r.v[0], "hh-01"));
  CHECK(eq(r.v[1], "0"));
  CHECK(eq(r.v[2], "1766200000500"));
  CHECK(eq(r.v[3], "1766200000600"));
  CHECK(eq(r.v[4], "RED"));
  CHECK(r.v[5] == NULL); /* -1 */
  CHECK(eq(r.v[6], "0.75"));
  row_free(&r);
  char *line = signal_line(d.signal, 1766200000600);
  CHECK(eq(line, "{\"kind\":\"signal\",\"node_id\":\"hh-01\",\"signal\":\"RED\",\"remaining_seconds\":null,"
                 "\"confidence\":0.75,\"frame_seq\":0,\"captured_at_ms\":1766200000500,"
                 "\"received_at_ms\":1766200000600}\n"));
  free(line);
  decoded_free(&d);

  s.signal = CROSSWALK__SIGNAL__SIGNAL_GREEN;
  s.remaining_s = 25; /* over 10 s: stored */
  d = roundtrip_signal(&s);
  signal_row(d.signal, 1, &r);
  CHECK(eq(r.v[4], "GREEN"));
  CHECK(eq(r.v[5], "25"));
  row_free(&r);
  decoded_free(&d);

  s.signal = CROSSWALK__SIGNAL__SIGNAL_UNKNOWN; /* whatever else it carries */
  s.remaining_s = 7;
  s.signal_conf = 0.9f;
  d = roundtrip_signal(&s);
  signal_row(d.signal, 1, &r);
  CHECK(eq(r.v[4], "UNKNOWN"));
  CHECK(r.v[5] == NULL);
  CHECK(r.v[6] == NULL);
  row_free(&r);
  line = signal_line(d.signal, 1);
  CHECK(strstr(line, "\"remaining_seconds\":null,\"confidence\":null") != NULL);
  free(line);
  decoded_free(&d);

  s.signal = CROSSWALK__SIGNAL__SIGNAL_RED;
  s.signal_conf = NAN;
  s.remaining_s = 40000; /* past smallint: the database rejects it (22003) */
  d = roundtrip_signal(&s);
  signal_row(d.signal, 1, &r);
  CHECK(r.v[6] == NULL);
  CHECK(eq(r.v[5], "40000"));
  row_free(&r);
  decoded_free(&d);
}

static void test_heartbeat_line(void) {
  Crosswalk__Heartbeat h = CROSSWALK__HEARTBEAT__INIT;
  h.node_id = "hh-\"01\"\n";
  h.ts_ms = 42;
  h.online = 1;
  h.fps = INFINITY;
  uint8_t buf[128];
  size_t n = crosswalk__heartbeat__pack(&h, buf);
  Decoded d = decode("hb.hh-01", buf, n);
  CHECK(d.kind == DECODED_HEARTBEAT);
  char *line = heartbeat_line(d.heartbeat, 43);
  CHECK(eq(line, "{\"kind\":\"heartbeat\",\"node_id\":\"hh-\\\"01\\\"\\u000a\",\"online\":true,\"fps\":null,"
                 "\"ts_ms\":42,\"received_at_ms\":43}\n"));
  free(line);
  decoded_free(&d);
  h.fps = 9.5f;
  h.online = 0;
  n = crosswalk__heartbeat__pack(&h, buf);
  d = decode("hb.hh-01", buf, n);
  line = heartbeat_line(d.heartbeat, 43);
  CHECK(strstr(line, "\"online\":false,\"fps\":9.5,") != NULL);
  free(line);
  decoded_free(&d);
}

static void test_routing(void) {
  const uint8_t junk[] = {0xff, 0xff, 0xff, 0xff, 0x0f};
  CHECK(decode("crosswalk.bev.bev-01.state", junk, sizeof junk).kind == DECODED_REJECT);
  CHECK(decode("crosswalk.hh.hh-01.state", junk, sizeof junk).kind == DECODED_REJECT);
  CHECK(decode("crosswalk.xx.n.state", NULL, 0).kind == DECODED_REJECT);
  CHECK(decode("crosswalk.bev.a.b.state", NULL, 0).kind == DECODED_REJECT);
  CHECK(decode("crosswalk.bev..state", NULL, 0).kind == DECODED_REJECT);
  CHECK(decode("hb.", NULL, 0).kind == DECODED_REJECT);
  CHECK(decode(NULL, NULL, 0).kind == DECODED_REJECT);
  Decoded d = decode("crosswalk.bev.bev-01.state", (const uint8_t *)"", 0); /* every field absent */
  CHECK(d.kind == DECODED_GRID);
  decoded_free(&d);
}

static void test_uuid(void) {
  CHECK(is_uuid(EVENT));
  CHECK(is_uuid("3B241101-E2BB-4255-8CAF-4136C566A962"));
  CHECK(!is_uuid("3b241101e2bb42558caf4136c566a962"));
  CHECK(!is_uuid("3b241101-e2bb-4255-8caf-4136c566a96g"));
  CHECK(!is_uuid(""));
}

static void test_save_failures(void) {
  /* Terminated at once: retrying gets the same error. */
  CHECK(classify_sqlstate("23505", 1) == SAVE_REJECT); /* unique */
  CHECK(classify_sqlstate("23514", 1) == SAVE_REJECT); /* check */
  CHECK(classify_sqlstate("22003", 1) == SAVE_REJECT); /* numeric out of range */
  CHECK(classify_sqlstate("42883", 1) == SAVE_REJECT); /* experiment.bind missing: bind.sql not applied */
  CHECK(classify_sqlstate("42P01", 1) == SAVE_REJECT); /* table missing */
  CHECK(classify_sqlstate("42703", 1) == SAVE_REJECT); /* column missing */
  CHECK(classify_sqlstate("42501", 1) == SAVE_REJECT); /* privilege */
  CHECK(classify_sqlstate("3F000", 1) == SAVE_REJECT); /* schema missing */
  CHECK(classify_sqlstate("0A000", 1) == SAVE_REJECT); /* feature not supported */
  CHECK(classify_sqlstate("P0001", 1) == SAVE_REJECT); /* raised by a function */
  /* Redelivered: the same statement can succeed later. */
  CHECK(classify_sqlstate("40P01", 1) == SAVE_RETRY); /* deadlock */
  CHECK(classify_sqlstate("40001", 1) == SAVE_RETRY); /* serialization */
  CHECK(classify_sqlstate("53300", 1) == SAVE_RETRY); /* too many connections */
  CHECK(classify_sqlstate("55P03", 1) == SAVE_RETRY); /* lock not available */
  CHECK(classify_sqlstate("57014", 1) == SAVE_RETRY); /* query canceled */
  CHECK(classify_sqlstate("58030", 1) == SAVE_RETRY); /* I/O error */
  CHECK(classify_sqlstate("25006", 1) == SAVE_RETRY); /* read-only transaction */
  CHECK(classify_sqlstate("08006", 1) == SAVE_RETRY); /* connection failure */
  CHECK(classify_sqlstate("XX000", 1) == SAVE_RETRY); /* internal error */
  CHECK(classify_sqlstate(NULL, 1) == SAVE_RETRY);
  /* ...but never forever: the last delivery is terminated. */
  CHECK(classify_sqlstate("40P01", SAVE_MAX_DELIVERIES - 1) == SAVE_RETRY);
  CHECK(classify_sqlstate("40P01", SAVE_MAX_DELIVERIES) == SAVE_REJECT);
  CHECK(classify_sqlstate(NULL, SAVE_MAX_DELIVERIES + 1) == SAVE_REJECT);
}

int main(void) {
  test_grid_ready();
  test_grid_unknowns();
  test_grid_rejects();
  test_signal_rules();
  test_heartbeat_line();
  test_routing();
  test_uuid();
  test_save_failures();
  if (failures) {
    fprintf(stderr, "test_decode: %d failed\n", failures);
    return 1;
  }
  puts("test_decode: ok");
  return 0;
}
