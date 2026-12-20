#include "queue.h"

#include <stdlib.h>

int pubq_init(pub_queue *q, size_t cap) {
    q->items = calloc(cap, sizeof *q->items);
    q->cap = cap;
    q->head = 0;
    q->count = 0;
    q->dropped = 0;
    return q->items == NULL || cap == 0 ? -1 : 0;
}

void pub_item_free(pub_item *it) {
    free(it->msg_id);
    free(it->data);
    it->msg_id = NULL;
    it->data = NULL;
    it->len = 0;
}

void pubq_free(pub_queue *q) {
    pub_item it;
    while (pubq_pop(q, &it)) pub_item_free(&it);
    free(q->items);
    q->items = NULL;
}

int pubq_push(pub_queue *q, pub_item item) {
    int dropped = 0;
    if (q->count == q->cap) {
        pub_item_free(&q->items[q->head]);
        q->head = (q->head + 1) % q->cap;
        q->count--;
        q->dropped++;
        dropped = 1;
    }
    q->items[(q->head + q->count) % q->cap] = item;
    q->count++;
    return dropped;
}

int pubq_pop(pub_queue *q, pub_item *out) {
    if (q->count == 0) return 0;
    *out = q->items[q->head];
    q->items[q->head] = (pub_item){0};
    q->head = (q->head + 1) % q->cap;
    q->count--;
    return 1;
}
