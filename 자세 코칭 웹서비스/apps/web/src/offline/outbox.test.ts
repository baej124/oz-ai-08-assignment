import { describe, expect, it } from "vitest";
import type { RepIn } from "../api/client";
import { isPermanent, Outbox, type KeyValueStore, type SetBody, type Transport } from "./outbox";

class MemStore implements KeyValueStore {
  data = new Map<string, string>();
  getItem(k: string) {
    return this.data.get(k) ?? null;
  }
  setItem(k: string, v: string) {
    this.data.set(k, v);
  }
  removeItem(k: string) {
    this.data.delete(k);
  }
}

const offline = () => Object.assign(new Error("network"), { status: 0 });
const http = (status: number) => Object.assign(new Error(`http ${status}`), { status });

/** 서버 흉내. online이 false면 연결 문제로 실패한다. 같은 키의 반복은 한 번만 저장한다. */
class FakeServer implements Transport {
  online = true;
  sets: { id: string; sessionId: string; body: SetBody }[] = [];
  saved = new Map<string, number[]>();
  keys = new Set<string>();
  finished: { sessionId: string; stop: string | null }[] = [];
  failNext: Error | null = null;

  private gate() {
    if (this.failNext) {
      const e = this.failNext;
      this.failNext = null;
      throw e;
    }
    if (!this.online) throw offline();
  }
  async createSet(sessionId: string, body: SetBody) {
    this.gate();
    const id = `set-${this.sets.length + 1}`;
    this.sets.push({ id, sessionId, body });
    return { id, exercise_id: body.exercise_id, exercise_version: body.exercise_version, target: body.target };
  }
  async saveReps(setId: string, key: string, reps: RepIn[]) {
    this.gate();
    if (this.keys.has(key)) return;
    this.keys.add(key);
    const list = this.saved.get(setId) ?? [];
    for (const r of reps) if (!list.includes(r.seq)) list.push(r.seq);
    this.saved.set(setId, list);
  }
  async finish(sessionId: string, stop: string | null) {
    this.gate();
    this.finished.push({ sessionId, stop });
  }
}

const body: SetBody = { exercise_id: "squat", exercise_version: 1, target: 80, calibration: null };
const rep = (seq: number): RepIn => ({ seq, result: "full", started_at_ms: seq * 3000, duration_ms: 2500, peak: 82, quality: 0.9, cues: [] });

function setup() {
  const store = new MemStore();
  const server = new FakeServer();
  const box = new Outbox("lbc.outbox.test", store, server);
  return { store, server, box };
}

describe("Outbox", () => {
  it("sends set, reps, finish in order and empties storage", async () => {
    const { store, server, box } = setup();
    box.enqueue({ kind: "set", sessionId: "s1", localSetId: "L1", body });
    box.enqueue({ kind: "reps", sessionId: "s1", localSetId: "L1", key: "k1", reps: [rep(1)] });
    box.enqueue({ kind: "reps", sessionId: "s1", localSetId: "L1", key: "k2", reps: [rep(2)] });
    box.enqueue({ kind: "finish", sessionId: "s1", stop: null });
    await box.flush();
    expect(server.saved.get("set-1")).toEqual([1, 2]);
    expect(server.finished).toEqual([{ sessionId: "s1", stop: null }]);
    expect(box.status.pending).toBe(0);
    expect(store.data.size).toBe(0);
  });

  it("keeps everything while offline and saves once when back online", async () => {
    const { store, server, box } = setup();
    box.enqueue({ kind: "set", sessionId: "s1", localSetId: "L1", body });
    await box.flush();
    expect(server.sets).toHaveLength(1);

    server.online = false;
    for (let i = 1; i <= 5; i++) {
      box.enqueue({ kind: "reps", sessionId: "s1", localSetId: "L1", key: `k${i}`, reps: [rep(i)] });
      await box.flush();
    }
    expect(box.status.pending).toBe(5);
    expect(store.data.size).toBe(1); // 이 기기에 보관 중
    expect(server.saved.get("set-1")).toBeUndefined();

    server.online = true;
    await box.flush();
    expect(server.saved.get("set-1")).toEqual([1, 2, 3, 4, 5]);
    expect(box.status.pending).toBe(0);
  });

  it("survives a reload: a new Outbox reads the stored queue and set ids", async () => {
    const { store, server, box } = setup();
    box.enqueue({ kind: "set", sessionId: "s1", localSetId: "L1", body });
    await box.flush();
    server.online = false;
    box.enqueue({ kind: "reps", sessionId: "s1", localSetId: "L1", key: "k1", reps: [rep(1)] });
    await box.flush();

    server.online = true;
    const again = new Outbox("lbc.outbox.test", store, server);
    expect(again.status.pending).toBe(1);
    await again.flush();
    expect(server.saved.get("set-1")).toEqual([1]);
  });

  it("does not save twice when the response was lost and the request is sent again", async () => {
    const { server, box } = setup();
    box.enqueue({ kind: "set", sessionId: "s1", localSetId: "L1", body });
    box.enqueue({ kind: "reps", sessionId: "s1", localSetId: "L1", key: "k1", reps: [rep(1)] });
    await box.flush();
    // 같은 요청이 다시 남아 있는 상황(응답을 못 받음)을 흉내: 같은 키로 다시 넣는다.
    box.enqueue({ kind: "reps", sessionId: "s1", localSetId: "L1", key: "k1", reps: [rep(1)] });
    await box.flush();
    expect(server.saved.get("set-1")).toEqual([1]);
  });

  it("drops a request that can never succeed and continues with the rest", async () => {
    const { server, box } = setup();
    box.enqueue({ kind: "set", sessionId: "s1", localSetId: "L1", body });
    box.enqueue({ kind: "reps", sessionId: "s1", localSetId: "L1", key: "k1", reps: [rep(1)] });
    box.enqueue({ kind: "reps", sessionId: "s1", localSetId: "L1", key: "k2", reps: [rep(2)] });
    await box.flush();
    server.failNext = http(422);
    box.enqueue({ kind: "reps", sessionId: "s1", localSetId: "L1", key: "k3", reps: [rep(3)] });
    box.enqueue({ kind: "finish", sessionId: "s1", stop: "tired" });
    await box.flush();
    expect(box.dropped.map((d) => d.op.kind)).toEqual(["reps"]);
    expect(server.finished).toEqual([{ sessionId: "s1", stop: "tired" }]);
  });

  it("drops the reps of a set that could not be created", async () => {
    const { server, box } = setup();
    server.failNext = http(409);
    box.enqueue({ kind: "set", sessionId: "s1", localSetId: "L1", body });
    box.enqueue({ kind: "reps", sessionId: "s1", localSetId: "L1", key: "k1", reps: [rep(1)] });
    box.enqueue({ kind: "finish", sessionId: "s1", stop: null });
    await box.flush();
    expect(box.dropped.map((d) => d.op.kind)).toEqual(["set"]);
    expect(server.saved.size).toBe(0);
    expect(server.finished).toHaveLength(1);
  });

  it("retries after an expired login instead of dropping", async () => {
    const { server, box } = setup();
    server.failNext = http(401);
    box.enqueue({ kind: "finish", sessionId: "s1", stop: null });
    await box.flush();
    expect(box.status.pending).toBe(1);
    await box.flush();
    expect(box.status.pending).toBe(0);
  });

  it("notifies listeners and reports pending per session", async () => {
    const { server, box } = setup();
    const seen: number[] = [];
    const off = box.subscribe((s) => seen.push(s.pending));
    server.online = false;
    box.enqueue({ kind: "finish", sessionId: "s1", stop: null });
    expect(box.hasPending("s1")).toBe(true);
    expect(box.hasPending("s2")).toBe(false);
    await box.flush();
    off();
    expect(seen).toContain(1);
  });

  it("ignores unreadable stored values", () => {
    const store = new MemStore();
    store.setItem("lbc.outbox.test", "{not json");
    const box = new Outbox("lbc.outbox.test", store, new FakeServer());
    expect(box.status.pending).toBe(0);
  });
});

describe("isPermanent", () => {
  it.each([
    [0, false],
    [401, false],
    [403, false],
    [429, false],
    [500, false],
    [404, true],
    [409, true],
    [422, true],
  ])("status %i → %s", (status, expected) => {
    expect(isPermanent({ status })).toBe(expected);
  });

  it("treats unknown errors as temporary", () => {
    expect(isPermanent(new Error("x"))).toBe(false);
    expect(isPermanent(null)).toBe(false);
  });
});
