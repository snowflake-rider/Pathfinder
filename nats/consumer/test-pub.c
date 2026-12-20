/* test-pub: the recorder tests' NATS helper (tests/recorder/). Not shipped.
 *
 *   test-pub reset [DUP_WINDOW_MS]   delete and recreate stream CROSSWALK (no durables left)
 *   test-pub delete                  delete stream CROSSWALK
 *   test-pub js SUBJECT [MSG_ID]     publish stdin to JetStream; prints {"seq":N,"duplicate":B}
 *   test-pub core SUBJECT            publish stdin on core NATS
 *   test-pub info                    the durable's counters as JSON, or null when it is missing
 *
 * Reads TOPST_NATS_URL. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <nats/nats.h>

#include "topst_nats.h"

static void fail(const char *what, natsStatus s, jsErrCode jerr) {
  fprintf(stderr, "test-pub: %s: %s (JetStream error %d)\n", what, natsStatus_GetText(s), (int)jerr);
  exit(1);
}

static char *read_stdin(int *len) {
  size_t cap = 1 << 16, n = 0, got;
  char *buf = malloc(cap);
  while (buf && (got = fread(buf + n, 1, cap - n, stdin)) > 0) {
    n += got;
    if (n == cap) buf = realloc(buf, cap *= 2);
  }
  if (!buf) exit(1);
  *len = (int)n;
  return buf;
}

int main(int argc, char **argv) {
  const char *url = getenv(TOPST_NATS_ENV_URL);
  if (argc < 2 || !url) {
    fprintf(stderr, "usage: test-pub reset|delete|js|core|info ... (set %s)\n", TOPST_NATS_ENV_URL);
    return 64;
  }
  natsConnection *nc = NULL;
  jsCtx *js = NULL;
  jsErrCode jerr = 0;
  natsStatus s = natsConnection_ConnectTo(&nc, url);
  if (s != NATS_OK) fail("connect", s, 0);
  if ((s = natsConnection_JetStream(&js, nc, NULL)) != NATS_OK) fail("jetstream", s, 0);
  const char *cmd = argv[1];

  if (strcmp(cmd, "delete") == 0) {
    js_DeleteStream(js, TOPST_NATS_STREAM, NULL, &jerr); /* absent is fine */
  } else if (strcmp(cmd, "reset") == 0) {
    js_DeleteStream(js, TOPST_NATS_STREAM, NULL, &jerr);
    jsStreamConfig cfg;
    jsStreamConfig_Init(&cfg);
    const char *subjects[] = {TOPST_NATS_STREAM_SUBJECTS};
    cfg.Name = TOPST_NATS_STREAM;
    cfg.Subjects = subjects;
    cfg.SubjectsLen = 1;
    cfg.Storage = js_FileStorage;
    if (argc > 2) cfg.Duplicates = atoll(argv[2]) * 1000000LL;
    jsStreamInfo *si = NULL;
    if ((s = js_AddStream(&si, js, &cfg, NULL, &jerr)) != NATS_OK) fail("add stream", s, jerr);
    jsStreamInfo_Destroy(si);
  } else if (strcmp(cmd, "js") == 0 && argc >= 3) {
    int len = 0;
    char *data = read_stdin(&len);
    natsMsg *msg = NULL;
    if ((s = natsMsg_Create(&msg, argv[2], NULL, data, len)) != NATS_OK) fail("message", s, 0);
    if (argc > 3) natsMsgHeader_Set(msg, TOPST_NATS_MSG_ID_HEADER, argv[3]);
    jsPubAck *ack = NULL;
    if ((s = js_PublishMsg(&ack, js, msg, NULL, &jerr)) != NATS_OK) fail("publish", s, jerr);
    printf("{\"seq\":%llu,\"duplicate\":%s}\n", (unsigned long long)ack->Sequence, ack->Duplicate ? "true" : "false");
    jsPubAck_Destroy(ack);
    natsMsg_Destroy(msg);
    free(data);
  } else if (strcmp(cmd, "core") == 0 && argc >= 3) {
    int len = 0;
    char *data = read_stdin(&len);
    if ((s = natsConnection_Publish(nc, argv[2], data, len)) != NATS_OK) fail("publish", s, 0);
    if ((s = natsConnection_Flush(nc)) != NATS_OK) fail("flush", s, 0);
    free(data);
  } else if (strcmp(cmd, "info") == 0) {
    jsConsumerInfo *ci = NULL;
    s = js_GetConsumerInfo(&ci, js, TOPST_NATS_STREAM, TOPST_NATS_RECORDER_DURABLE, NULL, &jerr);
    if (s == NATS_NOT_FOUND) {
      puts("null");
    } else if (s != NATS_OK) {
      fail("consumer info", s, jerr);
    } else {
      printf("{\"pending\":%llu,\"ack_pending\":%lld,\"redelivered\":%lld,\"delivered\":%llu}\n",
             (unsigned long long)ci->NumPending, (long long)ci->NumAckPending, (long long)ci->NumRedelivered,
             (unsigned long long)ci->Delivered.Consumer);
      jsConsumerInfo_Destroy(ci);
    }
  } else {
    fprintf(stderr, "test-pub: unknown command %s\n", cmd);
    return 64;
  }
  jsCtx_Destroy(js);
  natsConnection_Destroy(nc);
  return 0;
}
