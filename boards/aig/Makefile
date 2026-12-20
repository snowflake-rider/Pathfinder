# OWNER: P3
# The AI-G C worker. `make` builds the stub-detector worker; `make test` runs the C tests, the NPU worker's
# against fake_npu/ included. On the AI-G: `make board` builds the NPU worker against the real libtcndnpu.so.1.
# JPEG_PREFIX defaults to Homebrew's jpeg-turbo where it exists (macOS), else /usr (Debian's libjpeg-dev).

CC ?= cc
JPEG_PREFIX ?= $(if $(wildcard /opt/homebrew/opt/jpeg-turbo),/opt/homebrew/opt/jpeg-turbo,/usr)
CFLAGS ?= -O2 -g
CFLAGS += -std=gnu11 -Wall -Wextra -Werror -I. -I../../protocol -I$(JPEG_PREFIX)/include
LDLIBS = -L$(JPEG_PREFIX)/lib -ljpeg -lz

BUILD = build
FIXTURES = ../../tests/fixtures/wire
HEADERS = detector.h ../../protocol/topst_protocol.h

.PHONY: all test fake-npu-test board clean

all: $(BUILD)/aig_worker_stub

$(BUILD):
	mkdir -p $@

$(BUILD)/aig_worker_stub: aig_worker.c detector_stub.c $(HEADERS) | $(BUILD)
	$(CC) $(CFLAGS) -o $@ aig_worker.c detector_stub.c $(LDLIBS)

$(BUILD)/test_filter: tests/test_filter.c aig_worker.c detector_stub.c $(HEADERS) | $(BUILD)
	$(CC) $(CFLAGS) -o $@ tests/test_filter.c detector_stub.c $(LDLIBS)

$(BUILD)/test_golden: tests/test_golden.c $(HEADERS) | $(BUILD)
	$(CC) $(CFLAGS) -o $@ tests/test_golden.c $(LDLIBS)

test: $(BUILD)/aig_worker_stub $(BUILD)/test_filter $(BUILD)/test_golden fake-npu-test
	$(BUILD)/test_filter $(FIXTURES)/aig_boxes_mixed.json
	$(BUILD)/test_golden $(BUILD)/aig_worker_stub $(FIXTURES)/aig_request.bin \
		$(FIXTURES)/aig_reply_golden.jsonl $(FIXTURES)/aig_boxes_mixed.json

# The board worker, unchanged, with fake_npu/ standing in for libtcndnpu.so.1 on its library path.
FAKE_NPU_DIR = $(BUILD)/fake_npu
SONAME = $(if $(filter Linux,$(shell uname -s)),-Wl$(comma)-soname$(comma)libtcndnpu.so.1)
comma := ,

$(FAKE_NPU_DIR)/libtcndnpu.so.1: fake_npu/fake_npu.c | $(BUILD)
	mkdir -p $(FAKE_NPU_DIR)
	$(CC) $(CFLAGS) -shared -fPIC $(SONAME) -o $@ fake_npu/fake_npu.c

$(BUILD)/test_npu_fake: tests/test_npu_fake.c ../../protocol/topst_protocol.h | $(BUILD)
	$(CC) $(CFLAGS) -o $@ tests/test_npu_fake.c

fake-npu-test: $(BUILD)/aig_worker $(FAKE_NPU_DIR)/libtcndnpu.so.1 $(BUILD)/test_npu_fake
	$(BUILD)/test_npu_fake $(BUILD)/aig_worker $(FAKE_NPU_DIR) $(FIXTURES)/aig_request.bin \
		$(FIXTURES)/aig_reply_golden.jsonl

board: $(BUILD)/aig_worker

$(BUILD)/aig_worker: aig_worker.c detector_npu.c $(HEADERS) | $(BUILD)
	$(CC) $(CFLAGS) -o $@ aig_worker.c detector_npu.c $(LDLIBS) -ldl

clean:
	rm -rf $(BUILD)
