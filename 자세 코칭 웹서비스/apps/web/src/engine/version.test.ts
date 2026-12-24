import { describe, expect, it } from "vitest";
import { ENGINE_VERSION } from "./version";

describe("ENGINE_VERSION", () => {
  it("유의적 버전 형식이다", () => {
    expect(ENGINE_VERSION).toMatch(/^\d+\.\d+\.\d+$/);
  });
});
