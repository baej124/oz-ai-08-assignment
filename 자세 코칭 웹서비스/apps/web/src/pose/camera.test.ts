import { describe, expect, it } from "vitest";
import { cameraErrorMessage, stopStream } from "./camera";
import { frameTimeMs } from "./poseClient";

const err = (name: string) => Object.assign(new Error("x"), { name });

describe("cameraErrorMessage (DESIGN 9장)", () => {
  it("권한 거부는 허용 방법을 알려준다", () => {
    expect(cameraErrorMessage(err("NotAllowedError"))).toBe(
      "카메라를 쓸 수 없어요. 주소창 왼쪽의 카메라 아이콘에서 허용해 주세요.",
    );
  });
  it.each(["NotFoundError", "NotReadableError", "Other"])("%s도 할 일을 함께 적는다", (name) => {
    expect(cameraErrorMessage(err(name))).toMatch(/요\. .+주세요\.$/);
  });
  it("오류 객체가 아니어도 처리", () => {
    expect(cameraErrorMessage("??")).toContain("다시 시도해 주세요");
  });
});

describe("stopStream", () => {
  it("모든 트랙을 끈다", () => {
    const stopped: string[] = [];
    const stream = { getTracks: () => ["a", "b"].map((id) => ({ stop: () => stopped.push(id) })) };
    stopStream(stream as unknown as MediaStream);
    stopStream(null);
    expect(stopped).toEqual(["a", "b"]);
  });
});

describe("frameTimeMs: 프레임 번호가 아니라 영상 프레임의 시각", () => {
  it("카메라는 captureTime, 없으면 mediaTime", () => {
    expect(frameTimeMs({ mediaTime: 1.5, captureTime: 9000 }, "camera")).toBe(9000);
    expect(frameTimeMs({ mediaTime: 1.5 }, "camera")).toBe(1500);
  });
  it("녹화 파일은 파일 안의 시각", () => {
    expect(frameTimeMs({ mediaTime: 2.25, captureTime: 9000 }, "file")).toBe(2250);
  });
});
