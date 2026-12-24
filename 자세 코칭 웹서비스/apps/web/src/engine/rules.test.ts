import { describe, expect, it } from "vitest";
import { compileExpression, RuleSyntaxError } from "./rules";

const env = (o: Record<string, number>) => o;

describe("규칙 식 해석기 (eval 없음)", () => {
  it("SPEC 4장의 예시 식", () => {
    const depth = compileExpression("peak < target - 10");
    expect(depth.evaluate(env({ peak: 60, target: 80 }))).toBe(true);
    expect(depth.evaluate(env({ peak: 75, target: 80 }))).toBe(false);
    expect([...depth.variables].sort()).toEqual(["peak", "target"]);
    expect(depth.scope).toBe("rep");

    const lean = compileExpression("trunk_forward_deg > baseline.trunk_forward_deg + 15");
    expect(lean.evaluate(env({ trunk_forward_deg: 31, "baseline.trunk_forward_deg": 15 }))).toBe(true);
    expect(lean.evaluate(env({ trunk_forward_deg: 29, "baseline.trunk_forward_deg": 15 }))).toBe(false);
    expect(lean.scope).toBe("frame");

    expect(compileExpression("rep_duration_s < 1.5").evaluate(env({ rep_duration_s: 1.2 }))).toBe(true);
  });

  it("연산자 우선순위, 괄호, 단항 빼기, 논리 연산", () => {
    const e = (src: string, vars: Record<string, number> = {}) => compileExpression(src).evaluate(vars);
    expect(e("target - 2 * 5 == 70", { target: 80 })).toBe(true);
    expect(e("(target - 2) * 5 == 390", { target: 80 })).toBe(true);
    expect(e("-target + 100 >= 20", { target: 80 })).toBe(true);
    expect(e("target / 4 != 21", { target: 80 })).toBe(true);
    expect(e("target <= 80 and target >= 80", { target: 80 })).toBe(true);
    expect(e("target < 10 or target > 70", { target: 80 })).toBe(true);
    expect(e("not target < 10", { target: 80 })).toBe(true);
    expect(e("not (target < 10 or target < 20)", { target: 80 })).toBe(true);
    expect(e("target > .5e1", { target: 80 })).toBe(true);
  });

  it("값이 없거나 0으로 나누면 판단하지 않는다(null)", () => {
    const c = compileExpression("trunk_forward_deg > baseline.trunk_forward_deg + 15");
    expect(c.evaluate({ trunk_forward_deg: 30 })).toBeNull();
    expect(compileExpression("target / 0 > 1").evaluate({ target: 1 })).toBeNull();
    expect(compileExpression("target > 1 and peak > 1").evaluate({ target: 5 })).toBeNull();
    // 한쪽만으로 결과가 정해져도 모르는 값이 있으면 판단하지 않는다
    expect(compileExpression("target > 1 or peak > 1").evaluate({ target: 5 })).toBeNull();
    expect(compileExpression("not peak > 1").evaluate({})).toBeNull();
  });

  it.each([
    ["함수 호출", "eval(1) > 0"],
    ["자바스크립트 속성", "peak.constructor > 0"],
    ["알 수 없는 변수", "window > 0"],
    ["알 수 없는 기준 변수", "baseline.peak > 0"],
    ["대입", "peak = 1"],
    ["문자열", "peak > '1'"],
    ["대괄호", "peak[0] > 1"],
    ["세미콜론", "peak > 1; peak < 2"],
    ["연쇄 비교", "1 < peak < 2"],
    ["참·거짓이 아닌 결과", "peak + 1"],
    ["숫자에 논리 연산", "peak and target"],
    ["참·거짓에 산술", "(peak > 1) + 1 > 0"],
    ["참·거짓끼리 비교", "(peak > 1) == (target > 1)"],
    ["not 뒤에 숫자", "not peak"],
    ["빈 식", "   "],
    ["닫히지 않은 괄호", "(peak > 1"],
    ["남는 토큰", "peak > 1 target"],
    ["잘못된 숫자", "peak > 1.2.3"],
    ["너무 긴 식", "peak > " + "1 + ".repeat(80) + "1"],
    ["너무 깊은 괄호", "(".repeat(40) + "peak > 1" + ")".repeat(40)],
    ["프레임 변수와 반복 변수 혼용", "peak > trunk_forward_deg"],
  ])("허용되지 않은 식은 불러올 때 오류: %s", (_name, src) => {
    expect(() => compileExpression(src)).toThrow(RuleSyntaxError);
  });

  it("오류 메시지에 위치를 적는다", () => {
    try {
      compileExpression("peak > $");
      expect.unreachable();
    } catch (e) {
      expect(e).toBeInstanceOf(RuleSyntaxError);
      expect((e as RuleSyntaxError).position).toBe(7);
    }
  });
});
