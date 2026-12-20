# nats/consumer: topst-consumer, its test helper test-pub, and the C tests of decode.c.
# The database tests are bun's (tests/recorder/); this Makefile needs no services.
PREFIX ?= /opt/homebrew
LIBPQ ?= $(PREFIX)/opt/libpq
CC ?= cc
CFLAGS ?= -O2
CFLAGS += -std=c11 -D_DEFAULT_SOURCE -D_DARWIN_C_SOURCE -Wall -Wextra -Werror \
	-I. -I../gen -I../include -I$(PREFIX)/include -I$(LIBPQ)/include
LDFLAGS += -L$(PREFIX)/lib -L$(LIBPQ)/lib

GEN := ../gen/crosswalk.pb-c.c
HDRS := decode.h ../gen/crosswalk.pb-c.h ../include/topst_nats.h

.PHONY: all test clean

all: topst-consumer test-pub

topst-consumer: topst-consumer.c decode.c $(GEN) $(HDRS)
	$(CC) $(CFLAGS) -o $@ topst-consumer.c decode.c $(GEN) $(LDFLAGS) -lnats -lprotobuf-c -lpq

test-pub: test-pub.c ../include/topst_nats.h
	$(CC) $(CFLAGS) -o $@ test-pub.c $(LDFLAGS) -lnats

test_decode: test_decode.c decode.c $(GEN) $(HDRS)
	$(CC) $(CFLAGS) -fsanitize=address,undefined -o $@ test_decode.c decode.c $(GEN) $(LDFLAGS) -lprotobuf-c

test: all test_decode
	./test_decode

clean:
	rm -rf topst-consumer test-pub test_decode *.dSYM
