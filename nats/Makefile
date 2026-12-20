# nats/: the two NATS clients in C (nats.c + protobuf-c). `make -C nats all` builds both;
# `make -C nats test` needs `make services-up` first and fails, never skips, without it.
# Homebrew paths by default; on Pi160 run `make PREFIX=/usr`.

PREFIX ?= /opt/homebrew
LIBPQ ?= $(PREFIX)/opt/libpq
CC ?= cc
CFLAGS ?= -O2
CFLAGS += -std=c11 -D_DEFAULT_SOURCE -D_DARWIN_C_SOURCE -Wall -Wextra -Werror -Iinclude -Igen -I$(PREFIX)/include
LDLIBS = -L$(PREFIX)/lib -lnats -lprotobuf-c -lpthread
export PREFIX LIBPQ

PUB = publisher/topst-publisher
PUB_SRC = publisher/topst-publisher.c publisher/queue.c gen/crosswalk.pb-c.c
PUB_HDR = publisher/queue.h publisher/publish_error.h include/topst_nats.h gen/crosswalk.pb-c.h
TESTS = tests/test_queue tests/test_publish_error tests/test_publisher

HAVE_CONSUMER := $(wildcard consumer/Makefile)

.PHONY: all test clean

all: $(PUB)
ifneq ($(HAVE_CONSUMER),)
	$(MAKE) -C consumer
endif

$(PUB): $(PUB_SRC) $(PUB_HDR)
	$(CC) $(CFLAGS) -Ipublisher -o $@ $(PUB_SRC) $(LDLIBS)

tests/test_queue: tests/test_queue.c publisher/queue.c publisher/queue.h include/topst_nats.h
	$(CC) $(CFLAGS) -Ipublisher -o $@ tests/test_queue.c publisher/queue.c

tests/test_publish_error: tests/test_publish_error.c publisher/publish_error.h
	$(CC) $(CFLAGS) -Ipublisher -o $@ tests/test_publish_error.c

tests/test_publisher: tests/test_publisher.c gen/crosswalk.pb-c.c gen/crosswalk.pb-c.h include/topst_nats.h
	$(CC) $(CFLAGS) -o $@ tests/test_publisher.c gen/crosswalk.pb-c.c $(LDLIBS)

test: all $(TESTS)
	./tests/test_queue
	./tests/test_publish_error
	./tests/test_publisher $(PUB)
ifneq ($(HAVE_CONSUMER),)
	$(MAKE) -C consumer test
endif

clean:
	rm -f $(PUB) $(TESTS)
	rm -rf $(addsuffix .dSYM,$(PUB) $(TESTS))
ifneq ($(HAVE_CONSUMER),)
	$(MAKE) -C consumer clean
endif
