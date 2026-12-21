/* topst_nats.h: process contracts of the two NATS clients (design doc › Server › NATS path).
 *
 * nats/publisher/ is a child of the Pi160 worker. io/nats writes each GridState to its stdin as
 * one frame: a 4-byte big-endian length, then that many encoded GridState bytes, with
 * 0 < length <= TOPST_NATS_MAX_FRAME. The publisher reads event_id from each GridState with
 * protobuf-c and publishes the bytes unchanged to JetStream on TOPST_NATS_GRID_SUBJECT_FMT
 * with header Nats-Msg-Id = event_id. It holds a queue of TOPST_NATS_QUEUE_SIZE messages; when
 * the queue is full a new message drops the oldest. At stdin EOF it publishes what is queued,
 * waits for each ack, then exits TOPST_PUB_EXIT_OK.
 *
 * nats/consumer/ is a child of recorder/main.ts on the Server. It reads stream CROSSWALK through
 * the durable JetStream consumer TOPST_NATS_RECORDER_DURABLE and core hb.> as NATS user
 * TOPST_NATS_RECORDER_USER, writes rows, and prints one ConsumerLine (recorder/contracts.ts)
 * per SignalState and Heartbeat on stdout.
 *
 * tests/test_contracts_wire.py parses every #define below; keep one value per line.
 */
#ifndef TOPST_NATS_H
#define TOPST_NATS_H

/* stdin framing, io/nats -> nats/publisher */
#define TOPST_NATS_LEN_BYTES 4          /* big-endian uint32 length prefix */
#define TOPST_NATS_MAX_FRAME 65536      /* largest GridState accepted; 0 < length <= this */
#define TOPST_NATS_QUEUE_SIZE 3600      /* one hour at one message a second; full drops the oldest */

/* stream and subjects */
#define TOPST_NATS_STREAM "CROSSWALK"
#define TOPST_NATS_STREAM_SUBJECTS "crosswalk.*.*.state"
#define TOPST_NATS_GRID_SUBJECT_FMT "crosswalk.bev.%s.state"     /* %s = Pi160 node_id */
#define TOPST_NATS_SIGNAL_SUBJECT_FMT "crosswalk.hh.%s.state"    /* signal-node's SignalState */
#define TOPST_NATS_SIGNAL_SUBJECTS "crosswalk.hh.*.state"
#define TOPST_NATS_HEARTBEAT_SUBJECTS "hb.>"                     /* core NATS, not stored */
#define TOPST_NATS_MSG_ID_HEADER "Nats-Msg-Id"
#define TOPST_NATS_BEV_NODE_ID "bev-01"                          /* Pi160's node_id */
#define TOPST_NATS_PORT 4222

/* logins */
#define TOPST_NATS_RECORDER_USER "recorder"
#define TOPST_NATS_RECORDER_DURABLE "recorder"

/* environment each child reads; the parent sets them */
#define TOPST_NATS_ENV_URL "TOPST_NATS_URL"         /* nats://user:pass@host:4222, both clients */
#define TOPST_NATS_ENV_NODE_ID "TOPST_NATS_NODE_ID" /* publisher; default TOPST_NATS_BEV_NODE_ID */
#define TOPST_NATS_ENV_PG_URL "TOPST_PG_URL"        /* consumer; libpq conninfo or URI */

/* binaries, relative to the repository root */
#define TOPST_PUB_BIN "nats/publisher/topst-publisher"
#define TOPST_CON_BIN "nats/consumer/topst-consumer"

/* publisher exit statuses (values from sysexits.h) */
#define TOPST_PUB_EXIT_OK 0         /* stdin EOF, every queued message acked */
#define TOPST_PUB_EXIT_USAGE 64     /* bad arguments or environment */
#define TOPST_PUB_EXIT_FRAME 65     /* bad stdin frame: length 0 or > MAX_FRAME, truncated, undecodable, empty event_id */
#define TOPST_PUB_EXIT_NATS 69      /* cannot connect, or JetStream refuses the stream */

/* consumer exit statuses (values from sysexits.h) */
#define TOPST_CON_EXIT_OK 0         /* SIGTERM or SIGINT */
#define TOPST_CON_EXIT_USAGE 64     /* bad arguments or environment */
#define TOPST_CON_EXIT_NATS 69      /* cannot connect, or the stream is missing (the durable is created if missing) */
#define TOPST_CON_EXIT_STDOUT 74    /* stdout closed: Bun is gone */
#define TOPST_CON_EXIT_DB 75        /* cannot reach TimescaleDB; Bun respawns the consumer */

#endif /* TOPST_NATS_H */
