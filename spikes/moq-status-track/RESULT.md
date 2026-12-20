# Spike result: `<moq-watch>` frame timestamp + status Window

> **Dropped from the design on 2026-12-20.** After Lock was removed, the design dropped the status track. Pi160 now publishes only the video track, and the tab polls `GET /view` for status. This spike stays as a record. Its finding that `<moq-watch>` reports the painted frame's timestamp (`renderer.out.timestamp`, API 1 below) still backs the stale rule. The tab marks a LIVE view stale when no new frame has painted for `view_stale_ms`.

**Answer: yes, with one workaround.** The stock `<moq-watch>` element (no fork, no patch) reports the media timestamp of the frame it just painted. The same page can subscribe to a JSON-only `@moq/json` **Window** track on the same broadcast and find the status record of the frame on screen. A viewer that joins late gets the retained window within about half a second, and its first painted frame already has a match.

Two conditions make this work:

1. **Each record must carry its own frame timestamp (or FrameKey) in its JSON.** A record that a late joiner learns of from a group header arrives stamped with the header's time, not the time it was pushed. Matching on the event time breaks after every join.
2. **Do not set a refresh ratio on the status track.** In this spike, with `TrackRefresh(ratio=0)` or `ratio=8`, a roll that a join triggered stalled *every* reader for about 17 s. Without a refresh ratio there were no stalls.

Checked on 2026-12-19, locally, with synthetic frames only. No camera was opened.

## Versions

| Piece | Version |
| --- | --- |
| moq sources read | `moq-dev/moq` main @ `5fcbf6b37cdc753f9941a83efad82a7b647f7974` (2026-12-19), `version.json` minor `0.22` |
| `moq-relay` | 0.22.0, built from that commit (`cargo build --release -p moq-relay`) |
| Browser (npm) | `@moq/watch` 0.22.0, `@moq/json` 0.22.0, `@moq/net` 0.22.1, `@moq/signals` 0.22.0, `@moq/clock` 0.22.0 |
| Publisher and headless reader (PyPI) | `moq-rs` 0.22.0 (import `moq`), `moq-ffi` 0.22.4, Python 3.15 |
| Wire | `moq-lite-07` |

Paths with line numbers below point into the `moq-dev/moq` sources at that commit. The published npm 0.22.0 typings carry the same members, for example `node_modules/@moq/watch/video/renderer.d.ts:25-26`.

## API 1: timestamp of the frame on screen

- `MoqWatch.renderer: Video.Renderer` (`js/watch/src/element.ts:191`).
- `renderer.out.timestamp: Getter<Duration | undefined>`, documented as "The media timestamp of the most recently painted frame" (`js/watch/src/video/renderer.ts:36-37`).
- It is derived from the painted `VideoFrame.timestamp` (`renderer.ts:106`). The `@moq/video` renderer sets it right after `surface.draw(frame)`, in `timing: "media"` mode (`js/video/src/renderer.ts:214-224`).
- The decoder passes the published timestamp through to WebCodecs unchanged: `timestamp: frame.timestamp.asMicros()` (`js/watch/src/video/decoder.ts:1257`).
- Read it with `.subscribe(fn)`, `.peek()` or `effect.get(...)` (the `Getter` interface, `js/signals/src/index.ts:29-44`). Call `Duration.asMicros()` to get an integer you can compare.

## API 2: a Window status track on the same broadcast

- `MoqWatch.broadcast.out.active: Getter<Moq.Broadcast.Consumer | undefined>` (`js/watch/src/broadcast.ts:314`). `Broadcast.Consumer.track(name).subscribe()` (`js/net/src/broadcast.ts:819`, `js/net/src/track.ts:731`). moq documents this as "Custom tracks" in `doc/lib/js/watch.md:183-224` (https://github.com/moq-dev/moq/blob/main/doc/lib/js/watch.md#custom-tracks).
- `@moq/json` `Window.Consumer({ track })` (`js/json/src/window/consumer.ts:22`). `next()` yields `{ value: Event, at }`. The event is `{push: {index, value}}`, `{pop: {start, end}}` or `{skip: {start, end}}` (`js/json/src/window/decoder.ts:24-41`). "Group rolls never surface" (`consumer.ts:11`).
- **The caveat behind condition 1:** "The wire has no per-record time, so a record a reader first learns of from a group header … gets the header frame's time, not its original push time" (`js/json/src/window/consumer.ts:16-18`). The Python consumer says the same (`py/moq-rs/moq/json.py:299` docstring).
- Publisher (Python): `moq.json.WindowProducer(track).push(value, ts)` and `.pop(count, ts)` (`py/moq-rs/moq/json.py:197-243`), on `broadcast.publish_track(name, moq.TrackInfo(timescale=1_000_000, max_age=None))`. The video comes from `moq.video.Producer.write(moq.video.Frame(timestamp=ts, data=rgba))`, encoded to H.264 in the binding (`py/moq-rs/moq/video.py:82-90, 138-225`).
- The window rolls its own group at a frame cap: `MAX_GROUP_FRAMES = 1024` (`js/json/src/window/encoder.ts:7`). At one push and one pop per video frame, that is about every 17 s at 30 fps.

## What the prototype does

- `publisher.py`, at 30 fps: frame `key` gets timestamp `key × 33_333 µs`. Before each frame it pushes `{"key", "ts_us", "route"}` at the same `moq.Timestamp`, and pops so the window holds the last 150 records (5 s).
- `web/page.ts`: keys the records it holds by the record's own `ts_us` and removes them on `pop`. For each painted frame it looks up `renderer.out.timestamp`. It counts matches, misses, skips, and pushes whose event time differs from the record's `ts_us` (`atRestated`).
- `probe_reader.py`: a headless reader of the same Window (Rust core, not throttled like a background browser tab). It reports time to the first record, restated records, skips and stalls.

## Evidence

### Browser, no refresh ratio (final configuration)

The early viewer was loaded when publishing began. The late viewer was loaded about 50 s later in a second tab, and both ran together.

| | Early viewer | Late viewer |
| --- | --- | --- |
| First record after page load | 568 ms (key 0) | **541 ms**: a header restating keys 1461–1610, then live pushes |
| First painted frame | n/a | 1197 ms after load, **matched** |
| Painted frames with a matching record | **1065 / 1065** | **490 / 490** |
| Skipped records | 0 | 0 |
| Restated pushes (`at` ≠ record `ts_us`) | 0, through several frame-cap rolls | 150, all from the joining header |

In both tabs the digits drawn into the picture matched the record shown under the video.

### Headless readers: refresh ratio compared

For each run the publisher was restarted. An early reader subscribed right away, and a late reader joined 20 s later (45 s for the second ratio 8 run).

| Track refresh | Late reader: first record | Late reader | Early reader |
| --- | --- | --- | --- |
| **none** | **0.22 s** | 0 stalls, 0 skips | first record 0.22 s, 0 stalls, 0 skips through the late join |
| `ratio=0` | 4.5 s | 0 stalls, 0 skips afterwards | first record only **24.5 s** after it joined |
| `ratio=0` (earlier run, browser tabs also subscribed) | 0.22 s, then a 17 s stall, skip of 594 records | stalled | **17 s stall** starting at the late join, skip of 362 records |
| `ratio=8`, late join at 45 s | 0.22 s, then no more records | stalled at key 1633 | first record at 36 s, then a **17 s stall** at the late join, skip of 362 records |

The pattern: a group rolled to answer a refresh seems never to be delivered past its header. Every reader then waits for the next frame-cap group (about 17 s) and gets an explicit `skip` for the gap. During the stall the video keeps playing with no status, so the route would stay hidden: safe, but blind for 17 s. I did not isolate the cause (the Python/Rust producer's refresh handling, the relay, or the consumer). `STATUS_REFRESH_RATIO=0 .venv/bin/python -I publisher.py` plus two `probe_reader.py` runs reproduce it.

Without a refresh, a late joiner reads the open group from its header: the restated window plus every op since that group opened. That is at most 1024 frames, about 17 s and about 70 KB here, and it arrived within 0.2–0.5 s on localhost. Over Wi-Fi that burst is the cost of joining; the restatement is the window itself.

### Environment limits

- The browser pane was hidden, so the browser throttled the page: it painted about 12 frames per second in the final run (about 1.5 in the first Stream run), not 30. Matching doesn't depend on this, but paint rate and glass-to-glass latency were **not** measured.
- The browser connected over the relay's WebSocket fallback (`transport=websocket`, `moq-net-js/0.22.1`). WebTransport in the browser was not exercised. The Python clients raced QUIC and WebSocket, and at least one session ended up on WebTransport.

## Notes for the design

1. **Put the key in the record.** ViewState records should carry FrameKey (or `ts_us`) themselves, and the page should key on that field. Use the event time `at` only for ordering, never for matching.
2. **Timestamp unit.** The watcher sees microseconds (`Duration`). Map FrameKey to a timestamp one-to-one in µs, and publish the status track at `timescale = 1_000_000` or another scale that converts exactly. A write at a coarser scale is floored (`py/moq-rs/moq/_records.py:61-70`).
3. **No refresh on the status track** until the stall above is understood or fixed upstream. Bound the window with `pop` (or `checkpoint_records`) so the restated header stays small. The spike keeps 5 s, which covers playback delay with room to spare.
4. **Handle `skip`.** A reader that falls behind gets `skip {start, end}` and never receives those records. Frames in that span have no status, so the route stays hidden, the same as the existing rule for missing input. The page needs no special code beyond "no entry for this timestamp → hide".
5. **Order.** The spike pushes each record before writing its frame, and there were no misses at steady state. `renderer.out.timestamp` changes only on paint, so the page matches the last *painted* frame (`shownUs` in `web/page.ts`).

## Fallback if this stops holding

From Full picture › A1: stamp the key on each frame and keep polling `/view` for ViewState by key. You would need it only if the refresh stall also appeared without a refresh setting, or if the burst a late joiner gets proved too costly over Wi-Fi. Neither happened here.

## Files

- `publisher.py`: synthetic RGBA frames with the key drawn as digits, H.264 through `moq.video.Producer`, and the status Window through `moq.json.WindowProducer`. `STATUS_REFRESH_RATIO=none|0|8` (default `none`).
- `probe_reader.py`: headless Window reader for the late-join and stall tests.
- `web/index.html`, `web/page.ts` (bundled to `web/page.js`): the stock `<moq-watch>`, the Window subscription, frame/record matching and `window.spike.stats` for inspection.
- `relay.toml`: local relay config based on moq `demo/relay/localhost.toml`, with auth off.
- `package.json`: the pinned npm packages. `node_modules/` and `.venv/` are local installs and can be deleted.

## Run it again

```bash
cargo build --release -p moq-relay   # in a moq-dev/moq checkout at the commit above
```
```bash
<moq-checkout>/target/release/moq-relay relay.toml
```
```bash
/opt/homebrew/bin/python3.15 -m venv .venv && .venv/bin/pip install moq-rs==0.22.0 && .venv/bin/python -I publisher.py
```
```bash
bun install && bun build web/page.ts --outdir web --target browser && python3 -m http.server 8088 -d web
```
Open http://localhost:8088/index.html, then again in a second tab later to test a late join. For the headless test:
```bash
.venv/bin/python -I probe_reader.py late 25
```
