import { describe, expect, it } from "vitest";
import { sameOriginOnly, type FetchLike } from "./sameOrigin";

const ORIGIN = "http://127.0.0.1:5173";

function setup() {
  const calls: string[] = [];
  const blocked: string[] = [];
  const inner: FetchLike = (input) => {
    calls.push(typeof input === "string" ? input : input instanceof URL ? input.href : input.url);
    return Promise.resolve(new Response("ok"));
  };
  return { calls, blocked, f: sameOriginOnly(inner, ORIGIN, (u) => blocked.push(u)) };
}

describe("sameOriginOnly", () => {
  it("같은 출처의 모델·wasm 요청은 그대로 보낸다", async () => {
    const { calls, f } = setup();
    await f("/mediapipe/models/pose_landmarker_full.task");
    await f(new URL("/mediapipe/wasm/vision_wasm_module_internal.wasm", ORIGIN));
    await f("blob:http://127.0.0.1:5173/abc");
    expect(calls).toHaveLength(3);
  });

  it("외부 주소로 가는 사용 통계 요청은 보내지 않고 오류로 돌려준다", async () => {
    const { calls, blocked, f } = setup();
    await expect(f("https://odml.pa.googleapis.com/v1/log", { method: "POST", body: "x" })).rejects.toThrow(TypeError);
    await expect(f(new Request("https://example.com/a?b=1"))).rejects.toThrow("example.com/a");
    expect(calls).toHaveLength(0);
    expect(blocked).toEqual(["https://odml.pa.googleapis.com/v1/log", "https://example.com/a"]);
  });

  it("포트가 다르면 다른 출처다", async () => {
    const { calls, f } = setup();
    await expect(f("http://127.0.0.1:8000/api")).rejects.toThrow();
    expect(calls).toHaveLength(0);
  });
});
