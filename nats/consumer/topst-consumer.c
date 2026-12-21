/* topst-consumer: the Server recorder consumer (design doc › Server › Recorder › Consumer).
 *
 * Reads stream CROSSWALK through the durable pull consumer "recorder" and core hb.>, as NATS user
 * recorder. Each stored message is saved in one statement (bind and row in one transaction), then
 * acked. A save a retry cannot fix (classify_sqlstate in decode.c), a save still failing on its
 * SAVE_MAX_DELIVERIES-th delivery, and a message that does not decode are terminated, logged and
 * counted. Any other failed save is redelivered; a lost database exits. Each saved SignalState
 * and each Heartbeat becomes one ConsumerLine on stdout, with the received_at stamp of its row.
 *
 * Environment: TOPST_NATS_URL, TOPST_PG_URL. Exit statuses: nats/include/topst_nats.h. */
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include <libpq-fe.h>
#include <nats/nats.h>

#include "decode.h"
#include "topst_nats.h"

#define FETCH_BATCH 16
#define FETCH_WAIT_MS 250
#define RETRY_DELAY_MS 1000
#define ACK_WAIT_NS (10LL * 1000 * 1000 * 1000)

static volatile sig_atomic_t stopping;
static natsConnection *nc;
static long long rejected;

static void on_stop(int sig) {
  (void)sig;
  stopping = 1;
}

static int64_t now_ms(void) {
  struct timespec ts;
  clock_gettime(CLOCK_REALTIME, &ts);
  return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static void put_line(char *line) {
  int bad = fputs(line, stdout) == EOF || fflush(stdout) == EOF;
  free(line);
  if (bad) {
    fprintf(stderr, "topst-consumer: stdout closed: %s\n", strerror(errno));
    exit(TOPST_CON_EXIT_STDOUT);
  }
}

static void count_reject(const char *subject, const char *reason) {
  rejected++;
  fprintf(stderr, "topst-consumer: reject %lld: %s (%s)\n", rejected, reason, subject ? subject : "?");
}

typedef enum { SAVED, DUPLICATE, REJECTED, RETRY, DB_LOST } Outcome;

/* delivered: this message's JetStream delivery count, 1 the first time. */
static Outcome save(PGconn *pg, const char *sql, const Row *row, const char *subject, uint64_t delivered) {
  PGresult *res = PQexecParams(pg, sql, row->n, NULL, (const char *const *)row->v, NULL, NULL, 0);
  Outcome out;
  if (PQresultStatus(res) == PGRES_COMMAND_OK) {
    out = strcmp(PQcmdTuples(res), "1") == 0 ? SAVED : DUPLICATE;
  } else if (PQstatus(pg) != CONNECTION_OK) {
    fprintf(stderr, "topst-consumer: database lost: %s", PQerrorMessage(pg));
    out = DB_LOST;
  } else {
    const char *state = PQresultErrorField(res, PG_DIAG_SQLSTATE);
    const char *text = PQresultErrorMessage(res);
    if (classify_sqlstate(state, delivered) == SAVE_REJECT) {
      char reason[512];
      snprintf(reason, sizeof reason, "SQLSTATE %s, delivery %llu: %.400s", state ? state : "?",
               (unsigned long long)delivered, text);
      reason[strcspn(reason, "\n")] = '\0';
      count_reject(subject, reason);
      out = REJECTED;
    } else {
      fprintf(stderr, "topst-consumer: save failed, redelivering: SQLSTATE %s, delivery %llu: %s", state ? state : "?",
              (unsigned long long)delivered, text);
      out = RETRY;
    }
  }
  PQclear(res);
  return out;
}

/* One CROSSWALK message: save, then ack, terminate or redeliver it. */
static void handle(PGconn *pg, natsMsg *msg) {
  int64_t received = now_ms();
  const char *subject = natsMsg_GetSubject(msg);
  Decoded d = decode(subject, (const uint8_t *)natsMsg_GetData(msg), (size_t)natsMsg_GetDataLength(msg));
  Outcome out = REJECTED;
  Row row = {0};
  jsMsgMetaData *meta = NULL;
  if (natsMsg_GetMetaData(&meta, msg) != NATS_OK) meta = NULL;
  uint64_t delivered = meta ? meta->NumDelivered : 1;

  if (d.kind == DECODED_GRID) {
    const char *event_id = NULL;
    natsMsgHeader_Get(msg, TOPST_NATS_MSG_ID_HEADER, &event_id);
    const char *why =
        meta ? grid_row(d.grid, event_id, received, meta->Timestamp / 1000, &row) : "no JetStream metadata";
    if (why) count_reject(subject, why);
    else out = save(pg, GRID_SQL, &row, subject, delivered);
  } else if (d.kind == DECODED_SIGNAL) {
    signal_row(d.signal, received, &row);
    out = save(pg, SIGNAL_SQL, &row, subject, delivered);
    if (out == SAVED) put_line(signal_line(d.signal, received));
  } else {
    count_reject(subject, d.kind == DECODED_REJECT ? d.reason : "not a stored message");
  }

  switch (out) {
  case SAVED:
  case DUPLICATE: natsMsg_Ack(msg, NULL); break;
  case REJECTED: natsMsg_Term(msg, NULL); break;
  case RETRY: natsMsg_NakWithDelay(msg, RETRY_DELAY_MS, NULL); break;
  case DB_LOST: natsMsg_Nak(msg, NULL); break;
  }
  if (meta) jsMsgMetaData_Destroy(meta);
  row_free(&row);
  decoded_free(&d);
  if (out == DB_LOST) {
    natsConnection_FlushTimeout(nc, 1000); /* the nak */
    exit(TOPST_CON_EXIT_DB);
  }
}

static void handle_heartbeat(natsMsg *msg) {
  int64_t received = now_ms();
  const char *subject = natsMsg_GetSubject(msg);
  Decoded d = decode(subject, (const uint8_t *)natsMsg_GetData(msg), (size_t)natsMsg_GetDataLength(msg));
  if (d.kind == DECODED_HEARTBEAT) put_line(heartbeat_line(d.heartbeat, received));
  else count_reject(subject, d.kind == DECODED_REJECT ? d.reason : "not a Heartbeat");
  decoded_free(&d);
}

static void nats_fail(const char *what, natsStatus s, jsErrCode jerr) {
  fprintf(stderr, "topst-consumer: %s: %s (JetStream error %d)\n", what, natsStatus_GetText(s), (int)jerr);
  exit(TOPST_CON_EXIT_NATS);
}

int main(int argc, char **argv) {
  (void)argv;
  const char *nats_url = getenv(TOPST_NATS_ENV_URL);
  const char *pg_url = getenv(TOPST_NATS_ENV_PG_URL);
  if (argc != 1 || !nats_url || !*nats_url || !pg_url || !*pg_url) {
    fprintf(stderr, "usage: %s (no arguments; set %s and %s)\n", TOPST_CON_BIN, TOPST_NATS_ENV_URL,
            TOPST_NATS_ENV_PG_URL);
    return TOPST_CON_EXIT_USAGE;
  }

  signal(SIGPIPE, SIG_IGN);
  struct sigaction sa = {0};
  sa.sa_handler = on_stop;
  sigaction(SIGTERM, &sa, NULL);
  sigaction(SIGINT, &sa, NULL);

  PGconn *pg = PQconnectdb(pg_url);
  if (PQstatus(pg) != CONNECTION_OK) {
    fprintf(stderr, "topst-consumer: cannot reach the database: %s", PQerrorMessage(pg));
    return TOPST_CON_EXIT_DB;
  }

  natsOptions *opts = NULL;
  jsCtx *js = NULL;
  jsStreamInfo *si = NULL;
  natsSubscription *sub = NULL, *hb = NULL;
  jsErrCode jerr = 0;
  natsStatus s = natsOptions_Create(&opts);
  if (s == NATS_OK) s = natsOptions_SetURL(opts, nats_url);
  if (s == NATS_OK) s = natsOptions_SetMaxReconnect(opts, -1);
  if (s == NATS_OK) s = natsOptions_SetReconnectWait(opts, 500);
  if (s == NATS_OK) s = natsConnection_Connect(&nc, opts);
  if (s != NATS_OK) nats_fail("cannot connect", s, 0);
  if ((s = natsConnection_JetStream(&js, nc, NULL)) != NATS_OK) nats_fail("no JetStream", s, 0);
  if ((s = js_GetStreamInfo(&si, js, TOPST_NATS_STREAM, NULL, &jerr)) != NATS_OK)
    nats_fail("stream " TOPST_NATS_STREAM " is missing", s, jerr);
  jsStreamInfo_Destroy(si);

  /* Binds the durable, or creates it on first start: every message, explicit acks. */
  jsSubOptions so;
  jsSubOptions_Init(&so);
  so.Stream = TOPST_NATS_STREAM;
  so.Config.Durable = TOPST_NATS_RECORDER_DURABLE;
  so.Config.DeliverPolicy = js_DeliverAll;
  so.Config.AckPolicy = js_AckExplicit;
  so.Config.AckWait = ACK_WAIT_NS;
  if ((s = js_PullSubscribe(&sub, js, TOPST_NATS_STREAM_SUBJECTS, TOPST_NATS_RECORDER_DURABLE, NULL, &so,
                            &jerr)) != NATS_OK)
    nats_fail("cannot bind durable " TOPST_NATS_RECORDER_DURABLE, s, jerr);
  if ((s = natsConnection_SubscribeSync(&hb, nc, TOPST_NATS_HEARTBEAT_SUBJECTS)) != NATS_OK)
    nats_fail("cannot subscribe " TOPST_NATS_HEARTBEAT_SUBJECTS, s, 0);
  fprintf(stderr, "topst-consumer: reading %s and %s\n", TOPST_NATS_STREAM, TOPST_NATS_HEARTBEAT_SUBJECTS);

  while (!stopping) {
    natsMsgList list = {0};
    s = natsSubscription_Fetch(&list, sub, FETCH_BATCH, FETCH_WAIT_MS, &jerr);
    if (s == NATS_OK) {
      for (int i = 0; i < list.Count; i++) {
        if (stopping) natsMsg_Nak(list.Msgs[i], NULL); /* hand back what was fetched */
        else handle(pg, list.Msgs[i]);
      }
    } else if (s != NATS_TIMEOUT) {
      fprintf(stderr, "topst-consumer: fetch: %s (JetStream error %d)\n", natsStatus_GetText(s), (int)jerr);
      nats_Sleep(FETCH_WAIT_MS);
    }
    natsMsgList_Destroy(&list);

    natsMsg *m = NULL;
    while (natsSubscription_NextMsg(&m, hb, 0) == NATS_OK) {
      handle_heartbeat(m);
      natsMsg_Destroy(m);
    }
  }

  natsConnection_FlushTimeout(nc, 2000); /* the last acks */
  natsSubscription_Destroy(hb);
  natsSubscription_Destroy(sub); /* keeps the durable */
  jsCtx_Destroy(js);
  natsConnection_Destroy(nc);
  natsOptions_Destroy(opts);
  PQfinish(pg);
  fprintf(stderr, "topst-consumer: stopped, %lld rejected\n", rejected);
  return TOPST_CON_EXIT_OK;
}
