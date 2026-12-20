/* queue.h: the publisher's bounded ring queue of GridStates waiting for a JetStream ack. */
#ifndef TOPST_PUB_QUEUE_H
#define TOPST_PUB_QUEUE_H

#include <stddef.h>
#include <stdint.h>

/* One GridState: its encoded bytes, published unchanged, and its event_id, the Nats-Msg-Id. */
typedef struct {
    char *msg_id;
    uint8_t *data;
    size_t len;
} pub_item;

typedef struct {
    pub_item *items;
    size_t cap;
    size_t head;
    size_t count;
    uint64_t dropped;
} pub_queue;

int pubq_init(pub_queue *q, size_t cap); /* 0 on success */
void pubq_free(pub_queue *q);
void pub_item_free(pub_item *it);

/* Takes ownership of item. When the queue is full it frees the oldest item first and returns 1. */
int pubq_push(pub_queue *q, pub_item item);

/* Moves the oldest item to *out and returns 1, or returns 0 when the queue is empty. */
int pubq_pop(pub_queue *q, pub_item *out);

#endif
