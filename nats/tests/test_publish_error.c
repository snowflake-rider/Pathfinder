/* What the publisher does when JetStream does not ack: retry what a server restart or an outage
 * causes, exit on what only a configuration change can fix. */
#include <stdio.h>

#include "publish_error.h"

static int failures;
#define CHECK(cond)                                                           \
    do {                                                                      \
        if (!(cond)) {                                                        \
            fprintf(stderr, "%s:%d: CHECK(%s)\n", __FILE__, __LINE__, #cond); \
            failures++;                                                       \
        }                                                                     \
    } while (0)

int main(void) {
    /* Retried: no ack yet, the link is down, or JetStream is still starting after a restart. */
    CHECK(!publish_failure_is_fatal(NATS_TIMEOUT, 0));
    CHECK(!publish_failure_is_fatal(NATS_CONNECTION_CLOSED, 0));
    CHECK(!publish_failure_is_fatal(NATS_NO_RESPONDERS, JSNotEnabledErr)); /* what nats.c returns */
    CHECK(!publish_failure_is_fatal(NATS_NO_RESPONDERS, 0));
    CHECK(!publish_failure_is_fatal(NATS_ERR, JSClusterNotAvailErr));
    /* Fatal: JetStream answered and refused the stream or the message. */
    CHECK(publish_failure_is_fatal(NATS_ERR, JSStreamNotMatchErr));
    CHECK(publish_failure_is_fatal(NATS_ERR, JSStreamNotFoundErr));
    CHECK(publish_failure_is_fatal(NATS_ERR, JSStreamMessageExceedsMaximumErr));
    if (failures) fprintf(stderr, "test_publish_error: %d failed\n", failures);
    else printf("test_publish_error: ok\n");
    return failures != 0;
}
