import { describe, expect, it } from "vitest";
import { CueQueue } from "./cueQueue";

const cue = (id: string, priority: number, tMs: number) => ({ id, text: id, priority, tMs });

describe("CueQueue (SPEC 7.5)", () => {
  it("안내는 한 번에 하나, 4초 이상 간격", () => {
    const q = new CueQueue();
    q.offer(cue("a", 1, 0));
    expect(q.poll(0)?.id).toBe("a");
    q.offer(cue("b", 1, 1000));
    expect(q.poll(1000)).toBeNull();
    expect(q.poll(3999)).toBeNull();
    expect(q.poll(4000)?.id).toBe("b");
    expect(q.poll(9000)).toBeNull(); // 대기 중인 안내 없음
  });

  it("우선순위 숫자가 작은 안내가 먼저 (안전 > 자세 > 속도 > 격려)", () => {
    const q = new CueQueue();
    q.offer(cue("speed", 3, 0));
    q.offer(cue("posture", 1, 0));
    q.offer(cue("depth", 2, 0));
    expect(q.poll(0)?.id).toBe("posture");
  });

  it("우선순위가 같으면 새 안내로 바꾼다", () => {
    const q = new CueQueue();
    q.offer(cue("old", 2, 0));
    q.offer(cue("new", 2, 10));
    expect(q.poll(10)?.id).toBe("new");
  });

  it("오래 기다린 안내는 버린다", () => {
    const q = new CueQueue({ minIntervalMs: 4000, pendingTtlMs: 2000 });
    q.offer(cue("a", 1, 0));
    q.poll(0);
    q.offer(cue("b", 1, 500));
    expect(q.poll(4000)).toBeNull();
  });

  it("같은 안내를 연속으로 두 번 넘게 하지 않고, 결과 화면용으로 센다", () => {
    const q = new CueQueue();
    let t = 0;
    for (let i = 0; i < 4; i++, t += 5000) {
      q.offer(cue("lean", 1, t));
      q.poll(t);
    }
    expect(q.delivered.map((d) => d.id)).toEqual(["lean", "lean"]);
    expect(q.suppressed.get("lean")).toBe(2);
    // 다른 안내가 끼면 다시 할 수 있다
    q.offer(cue("fast", 3, t));
    q.poll(t);
    t += 5000;
    q.offer(cue("lean", 1, t));
    expect(q.poll(t)?.id).toBe("lean");
  });

  it("막힌 안내 대신 다음 우선순위 안내를 고르지는 않는다(대기 중인 것은 하나)", () => {
    const q = new CueQueue();
    q.offer(cue("a", 1, 0));
    q.poll(0);
    q.offer(cue("a", 1, 5000));
    q.poll(5000);
    q.offer(cue("a", 1, 10000));
    expect(q.poll(10000)).toBeNull();
    expect(q.pending).toBeNull();
  });
});
