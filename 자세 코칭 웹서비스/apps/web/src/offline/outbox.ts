// 저장 대기열(SPEC 13 네트워크 끊김, PLAN P4): 운동 중 연결이 끊겨도 세트는 계속하고,
// 저장할 일을 이 기기(localStorage)에 순서대로 보관했다가 다시 연결되면 보낸다.
//
// - 반복 저장에는 Idempotency-Key를 붙이므로 같은 요청을 다시 보내도 한 번만 저장된다.
// - 세트를 만들기 전에 끊기면 임시 id(localSetId)로 반복을 쌓고, 세트를 만든 뒤 서버 id로 바꿔 보낸다.
// - 보관하는 것은 반복별 측정값뿐이다. 영상과 관절 좌표는 넣지 않는다(SPEC 9.1).
import type { RepIn, SetOut, StopReason } from "../api/client";

export interface SetBody {
  exercise_id: string;
  exercise_version: number;
  target: number | null;
  calibration: Record<string, number | number[] | string | null> | null;
}

export type OutboxOp =
  | { id: string; kind: "set"; sessionId: string; localSetId: string; body: SetBody }
  | { id: string; kind: "reps"; sessionId: string; localSetId: string; key: string; reps: RepIn[] }
  | { id: string; kind: "finish"; sessionId: string; stop: StopReason | null };

export type NewOp = OutboxOp extends infer T ? (T extends OutboxOp ? Omit<T, "id"> : never) : never;

interface State {
  ops: OutboxOp[];
  /** 임시 세트 id → 서버 세트 id. 세션이 끝나면(finish를 보내면) 지운다 */
  setIds: Record<string, { sessionId: string; id: string }>;
}

export interface Transport {
  createSet(sessionId: string, body: SetBody): Promise<SetOut>;
  saveReps(setId: string, key: string, reps: RepIn[]): Promise<unknown>;
  finish(sessionId: string, stop: StopReason | null): Promise<unknown>;
}

export interface KeyValueStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

/** 다시 보내도 소용없는 오류(형식·범위 오류, 이미 끝난 세션)인지. 연결 문제·로그인 만료는 다시 보낸다. */
export function isPermanent(e: unknown): boolean {
  const status = (e as { status?: unknown } | null)?.status;
  if (typeof status !== "number" || status === 0) return false;
  if (status === 401 || status === 403 || status === 408 || status === 429) return false;
  return status >= 400 && status < 500;
}

export type OutboxStatus = { pending: number; sending: boolean; lastError: unknown };

let counter = 0;
export function newId(prefix: string): string {
  counter += 1;
  const rnd = typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${counter}`;
  return `${prefix}-${rnd}`;
}

export class Outbox {
  private state: State;
  private sending: Promise<void> | null = null;
  private lastError: unknown = null;
  private readonly listeners = new Set<(s: OutboxStatus) => void>();
  /** 다시 보내도 소용없어 버린 요청(화면에 알린다) */
  readonly dropped: { op: OutboxOp; error: unknown }[] = [];

  constructor(
    private readonly storageKey: string,
    private readonly store: KeyValueStore,
    private readonly transport: Transport,
  ) {
    this.state = this.load();
  }

  private load(): State {
    try {
      const raw = this.store.getItem(this.storageKey);
      if (raw) {
        const s = JSON.parse(raw) as State;
        if (Array.isArray(s.ops) && typeof s.setIds === "object") return s;
      }
    } catch {
      // 읽을 수 없는 값은 버린다.
    }
    return { ops: [], setIds: {} };
  }

  private save(): void {
    if (this.state.ops.length === 0 && Object.keys(this.state.setIds).length === 0) {
      this.store.removeItem(this.storageKey);
    } else {
      this.store.setItem(this.storageKey, JSON.stringify(this.state));
    }
    this.emit();
  }

  get status(): OutboxStatus {
    return { pending: this.state.ops.length, sending: this.sending !== null, lastError: this.lastError };
  }

  /** 이 세션에 아직 보내지 못한 요청이 있는가 */
  hasPending(sessionId?: string): boolean {
    return this.state.ops.some((o) => sessionId === undefined || o.sessionId === sessionId);
  }

  subscribe(fn: (s: OutboxStatus) => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  private emit(): void {
    const s = this.status;
    for (const fn of this.listeners) fn(s);
  }

  enqueue(op: NewOp): void {
    this.state.ops.push({ ...op, id: newId("op") } as OutboxOp);
    this.save();
  }

  /** 앞에서부터 순서대로 보낸다. 연결 문제가 나면 멈추고 남은 것은 다음에 보낸다. */
  flush(): Promise<void> {
    this.sending ??= this.run().finally(() => {
      this.sending = null;
      this.emit();
    });
    this.emit();
    return this.sending;
  }

  private async run(): Promise<void> {
    while (this.state.ops.length > 0) {
      const op = this.state.ops[0] as OutboxOp;
      try {
        await this.send(op);
        this.lastError = null;
      } catch (e) {
        this.lastError = e;
        if (!isPermanent(e)) {
          this.emit();
          return;
        }
        this.dropped.push({ op, error: e });
        // 세트를 만들지 못했으면 그 세트의 반복도 보낼 수 없다.
        if (op.kind === "set") this.state.ops = this.state.ops.filter((o) => !(o.kind === "reps" && o.localSetId === op.localSetId));
        // 세션이 이미 끝났거나 없으면(409·404) 그 세션의 남은 요청도 보낼 수 없다.
        else if (op.kind === "finish") this.forgetSession(op.sessionId);
      }
      this.state.ops.shift();
      this.save();
    }
  }

  private forgetSession(sessionId: string): void {
    this.state.setIds = Object.fromEntries(Object.entries(this.state.setIds).filter(([, v]) => v.sessionId !== sessionId));
  }

  private async send(op: OutboxOp): Promise<void> {
    switch (op.kind) {
      case "set": {
        const out = await this.transport.createSet(op.sessionId, op.body);
        this.state.setIds[op.localSetId] = { sessionId: op.sessionId, id: out.id };
        return;
      }
      case "reps": {
        const setId = this.state.setIds[op.localSetId]?.id;
        if (!setId) throw Object.assign(new Error("set_missing"), { status: 422 });
        await this.transport.saveReps(setId, op.key, op.reps);
        return;
      }
      case "finish":
        await this.transport.finish(op.sessionId, op.stop);
        this.forgetSession(op.sessionId);
        return;
    }
  }
}
