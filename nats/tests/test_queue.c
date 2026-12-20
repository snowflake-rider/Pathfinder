/* The publisher's queue: FIFO order, and when full a new message drops the oldest. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "queue.h"
#include "topst_nats.h"

static int failures;
#define CHECK(cond)                                                       \
    do {                                                                  \
        if (!(cond)) {                                                    \
            fprintf(stderr, "%s:%d: CHECK(%s)\n", __FILE__, __LINE__, #cond); \
            failures++;                                                   \
        }                                                                 \
    } while (0)

static pub_item item(unsigned n) {
    char id[32];
    snprintf(id, sizeof id, "id-%u", n);
    uint8_t *data = malloc(1);
    data[0] = (uint8_t)n;
    return (pub_item){.msg_id = strdup(id), .data = data, .len = 1};
}

static void test_fifo(void) {
    pub_queue q;
    CHECK(pubq_init(&q, 4) == 0);
    for (unsigned i = 0; i < 3; i++) CHECK(pubq_push(&q, item(i)) == 0);
    pub_item it;
    for (unsigned i = 0; i < 3; i++) {
        CHECK(pubq_pop(&q, &it) == 1);
        char want[32];
        snprintf(want, sizeof want, "id-%u", i);
        CHECK(strcmp(it.msg_id, want) == 0);
        pub_item_free(&it);
    }
    CHECK(pubq_pop(&q, &it) == 0);
    pubq_free(&q);
}

static void test_full_drops_oldest(void) {
    pub_queue q;
    CHECK(pubq_init(&q, TOPST_NATS_QUEUE_SIZE) == 0);
    unsigned extra = 5;
    for (unsigned i = 0; i < TOPST_NATS_QUEUE_SIZE + extra; i++)
        CHECK(pubq_push(&q, item(i)) == (i >= TOPST_NATS_QUEUE_SIZE));
    CHECK(q.count == TOPST_NATS_QUEUE_SIZE);
    CHECK(q.dropped == extra);
    pub_item it;
    CHECK(pubq_pop(&q, &it) == 1);
    char want[32];
    snprintf(want, sizeof want, "id-%u", extra); /* ids 0..extra-1 were dropped */
    CHECK(strcmp(it.msg_id, want) == 0);
    pub_item_free(&it);
    unsigned left = 0;
    while (pubq_pop(&q, &it)) {
        left++;
        if (left == TOPST_NATS_QUEUE_SIZE - 1) {
            snprintf(want, sizeof want, "id-%u", TOPST_NATS_QUEUE_SIZE + extra - 1);
            CHECK(strcmp(it.msg_id, want) == 0); /* the newest survives, last out */
        }
        pub_item_free(&it);
    }
    CHECK(left == TOPST_NATS_QUEUE_SIZE - 1);
    pubq_free(&q);
}

int main(void) {
    test_fifo();
    test_full_drops_oldest();
    if (failures) {
        fprintf(stderr, "test_queue: %d failures\n", failures);
        return 1;
    }
    printf("test_queue: ok\n");
    return 0;
}
