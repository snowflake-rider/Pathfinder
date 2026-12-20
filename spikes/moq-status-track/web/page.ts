// Spike page: show the status record of the frame on screen. The status track is an @moq/json Window.
import "@moq/watch/element";
import * as Json from "@moq/json";
import type MoqWatch from "@moq/watch/element";

type Status = { key: number; ts_us: number; route: string };

const FRAME_US = Math.floor(1_000_000 / 30);
const el = document.querySelector("moq-watch") as MoqWatch;
const out = document.getElementById("status") as HTMLPreElement;

// Records in the window by their own ts_us (not the event's frame time; see below), and by window index
// so a pop can remove them.
const entries = new Map<number, Status>();
const byIndex = new Map<number, number>();
const loadedAt = performance.now();
const stats = {
	painted: 0,
	matched: 0,
	missing: 0,
	keyMismatch: 0,
	pushes: 0,
	pops: 0,
	skipped: 0,
	// Pushes whose event time equals the record's own ts_us, and those that do not (restated by a group header).
	atEqualsRecord: 0,
	atRestated: 0,
	// The first push: what a joiner gets on join.
	firstPush: undefined as undefined | { index: number; key: number; at_us?: number; ms_after_load: number },
	firstPaint: undefined as undefined | { us: number; matched: boolean; ms_after_load: number },
	held: () => entries.size,
	oldestKey: () => entries.values().next().value?.key,
	last: undefined as unknown,
	// Skips and misses with context, for the report.
	log: [] as unknown[],
};
(window as unknown as { spike: unknown }).spike = { stats, entries };

// 1) Subscribe to the data-only Window track on the same broadcast, off broadcast.out.active.
el.signals.run((effect) => {
	const active = effect.get(el.broadcast.out.active);
	if (!active) return;
	const consumer = new Json.Window.Consumer<Status>({ track: active.track("status.json").subscribe() });
	effect.cleanup(() => consumer.close());
	effect.spawn(async () => {
		for (;;) {
			const timed = await consumer.next();
			if (!timed) break;
			const event = timed.value;
			if ("push" in event) {
				const record = event.push.value;
				// A record first learned of from a restating header carries the header frame's time,
				// so key on the record's own ts_us. The event time is only counted for the report.
				const at = timed.at?.asMicros();
				if (at === record.ts_us) stats.atEqualsRecord++;
				else stats.atRestated++;
				stats.firstPush ??= {
					index: event.push.index,
					key: record.key,
					at_us: at,
					ms_after_load: Math.round(performance.now() - loadedAt),
				};
				entries.set(record.ts_us, record);
				byIndex.set(event.push.index, record.ts_us);
				stats.pushes++;
			} else if ("pop" in event) {
				for (let i = event.pop.start; i < event.pop.end; i++) {
					const us = byIndex.get(i);
					if (us !== undefined) entries.delete(us);
					byIndex.delete(i);
					stats.pops++;
				}
			} else if ("skip" in event) {
				stats.skipped += event.skip.end - event.skip.start;
				stats.log.push({
					skip: [event.skip.start, event.skip.end],
					at_us: timed.at?.asMicros(),
					shownUs,
					ms: Math.round(performance.now() - loadedAt),
				});
			}
		}
	});
});

// 2) Follow the timestamp of the frame the renderer just painted.
let shownUs: number | undefined;
el.renderer.out.timestamp.subscribe((ts) => {
	if (!ts) return;
	const us = ts.asMicros();
	shownUs = us;
	stats.painted++;
	const entry = entries.get(us);
	stats.firstPaint ??= { us, matched: !!entry, ms_after_load: Math.round(performance.now() - loadedAt) };
	if (!entry) {
		stats.missing++;
		const keys = [...entries.values()];
		if (stats.log.length < 200)
			stats.log.push({
				missing: us / FRAME_US,
				heldKeys: keys.length ? [keys[0].key, keys[keys.length - 1].key] : [],
				ms: Math.round(performance.now() - loadedAt),
			});
	}
	else {
		stats.matched++;
		if (entry.key * FRAME_US !== us) stats.keyMismatch++;
	}
	stats.last = { us, entry };
	out.textContent =
		`on screen: ts=${us}us  (frame key ${us / FRAME_US})\n` +
		`status entry: ${entry ? JSON.stringify(entry) : "none for this timestamp"}\n` +
		`painted=${stats.painted} matched=${stats.matched} missing=${stats.missing} keyMismatch=${stats.keyMismatch}\n` +
		`window: held=${entries.size} oldestKey=${stats.oldestKey()} pushes=${stats.pushes} pops=${stats.pops} skipped=${stats.skipped} ` +
		`atEqualsRecord=${stats.atEqualsRecord} atRestated=${stats.atRestated}`;
});
