/* publish_error.h: what the publisher does when JetStream does not ack a message. */
#ifndef TOPST_PUB_PUBLISH_ERROR_H
#define TOPST_PUB_PUBLISH_ERROR_H

#include <stdbool.h>

#include <nats/nats.h>

/* true: exit TOPST_PUB_EXIT_NATS. false: publish the same message again, keeping the queue.
 * Only a JetStream refusal is fatal (the subject belongs to another stream, the message is too
 * large): a retry gets the same answer. No responders, which NATS answers while JetStream or the
 * stream is not up yet after a server restart (nats.c adds err_code 10076), and "temporarily
 * unavailable" are retried like a timeout. */
static inline bool publish_failure_is_fatal(natsStatus s, jsErrCode jerr) {
    if (s == NATS_NO_RESPONDERS || jerr == JSClusterNotAvailErr) return false;
    return jerr != 0;
}

#endif
