# OWNER: P3
# The AI-G C worker. On this Mac: `make` builds the stub-detector worker, `make test` runs the C tests.
# On the AI-G: `make board JPEG_PREFIX=/usr` builds the NPU worker; detector_npu.c builds nowhere else.

CC ?= cc
JPEG_PREFIX ?= /opt/homebrew/opt/jpeg-turbo
CFLAGS ?= -O2 -g
CFLAGS += -std=gnu11 -Wall -Wextra -Werror -I. -I../../protocol -I$(JPEG_PREFIX)/include
LDLIBS = -L$(JPEG_PREFIX)/lib -ljpeg -lz

BUILD = build
FIXTURES = ../../tests/fixtures/wire
HEADERS = detector.h ../../protocol/topst_protocol.h

.PHONY: all test board clean

all: $(BUILD)/aig_worker_stub

$(BUILD):
	mkdir -p $@

$(BUILD)/aig_worker_stub: aig_worker.c detector_stub.c $(HEADERS) | $(BUILD)
	$(CC) $(CFLAGS) -o $@ aig_worker.c detector_stub.c $(LDLIBS)

$(BUILD)/test_filter: tests/test_filter.c aig_worker.c detector_stub.c $(HEADERS) | $(BUILD)
	$(CC) $(CFLAGS) -o $@ tests/test_filter.c detector_stub.c $(LDLIBS)

$(BUILD)/test_golden: tests/test_golden.c $(HEADERS) | $(BUILD)
	$(CC) $(CFLAGS) -o $@ tests/test_golden.c $(LDLIBS)

test: $(BUILD)/aig_worker_stub $(BUILD)/test_filter $(BUILD)/test_golden
	$(BUILD)/test_filter $(FIXTURES)/aig_boxes_mixed.json
	$(BUILD)/test_golden $(BUILD)/aig_worker_stub $(FIXTURES)/aig_request.bin \
		$(FIXTURES)/aig_reply_golden.jsonl $(FIXTURES)/aig_boxes_mixed.json

board: $(BUILD)/aig_worker

$(BUILD)/aig_worker: aig_worker.c detector_npu.c $(HEADERS) | $(BUILD)
	$(CC) $(CFLAGS) -o $@ aig_worker.c detector_npu.c $(LDLIBS) -ldl

clean:
	rm -rf $(BUILD)
