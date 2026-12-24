// 규칙 식 해석기(SPEC 4장). eval이나 Function을 쓰지 않는다.
// 허용: 숫자, 허용된 변수, + - * /, 단항 -, 비교 6종, and / or / not, 괄호.
// 불러올 때 문법·변수·형(숫자/참거짓)을 검사하므로 잘못된 식은 운동을 시작하기 전에 드러난다.
//
//   expr    := or
//   or      := and ("or" and)*
//   and     := not ("and" not)*
//   not     := "not" not | cmp
//   cmp     := sum (CMP sum)?          연쇄 비교(a < b < c)는 허용하지 않는다
//   sum     := term (("+" | "-") term)*
//   term    := unary (("*" | "/") unary)*
//   unary   := "-" unary | primary
//   primary := NUMBER | VARIABLE | "(" expr ")"
import { FRAME_VARIABLES } from "./metrics";

export const MAX_EXPRESSION_LENGTH = 200;
export const MAX_DEPTH = 32;

/** 반복이 끝났을 때만 아는 값 */
export const REP_VARIABLES = ["peak", "rep_duration_s"] as const;
/** 어느 때나 쓸 수 있는 값 */
export const COMMON_VARIABLES = ["target"] as const;
/** 준비 자세에서 잰 기준값 */
export const BASELINE_VARIABLES = FRAME_VARIABLES.map((v) => `baseline.${v}` as const);

const REP_SET = new Set<string>(REP_VARIABLES);
const FRAME_SET = new Set<string>(FRAME_VARIABLES);
const ALLOWED = new Set<string>([...REP_VARIABLES, ...COMMON_VARIABLES, ...FRAME_VARIABLES, ...BASELINE_VARIABLES]);

export class RuleSyntaxError extends Error {
  constructor(
    message: string,
    readonly position: number,
  ) {
    super(`${message} (위치 ${position})`);
    this.name = "RuleSyntaxError";
  }
}

type CmpOp = "<" | "<=" | ">" | ">=" | "==" | "!=";
type ArithOp = "+" | "-" | "*" | "/";

type Token =
  | { k: "num"; v: number; pos: number }
  | { k: "var"; name: string; pos: number }
  | { k: "op"; op: CmpOp | ArithOp; pos: number }
  | { k: "kw"; kw: "and" | "or" | "not"; pos: number }
  | { k: "("; pos: number }
  | { k: ")"; pos: number }
  | { k: "end"; pos: number };

type Num =
  | { t: "num"; k: "lit"; v: number }
  | { t: "num"; k: "var"; name: string }
  | { t: "num"; k: "neg"; e: Num }
  | { t: "num"; k: "arith"; op: ArithOp; l: Num; r: Num };
type Bool =
  | { t: "bool"; k: "cmp"; op: CmpOp; l: Num; r: Num }
  | { t: "bool"; k: "and" | "or"; l: Bool; r: Bool }
  | { t: "bool"; k: "not"; e: Bool };
type Node = Num | Bool;

const NUMBER = /(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?/y;
const IDENT = /[a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)?/y;
const OPS: readonly (CmpOp | ArithOp)[] = ["<=", ">=", "==", "!=", "<", ">", "+", "-", "*", "/"];

function tokenize(src: string): Token[] {
  const out: Token[] = [];
  let i = 0;
  while (i < src.length) {
    const c = src.charAt(i);
    if (c === " " || c === "\t") {
      i++;
      continue;
    }
    if (c === "(" || c === ")") {
      out.push(c === "(" ? { k: "(", pos: i } : { k: ")", pos: i });
      i++;
      continue;
    }
    NUMBER.lastIndex = i;
    const num = NUMBER.exec(src);
    if (num) {
      out.push({ k: "num", v: Number(num[0]), pos: i });
      i += num[0].length;
      continue;
    }
    IDENT.lastIndex = i;
    const id = IDENT.exec(src);
    if (id) {
      const word = id[0];
      if (word === "and" || word === "or" || word === "not") out.push({ k: "kw", kw: word, pos: i });
      else out.push({ k: "var", name: word, pos: i });
      i += word.length;
      continue;
    }
    const op = OPS.find((o) => src.startsWith(o, i));
    if (op) {
      out.push({ k: "op", op, pos: i });
      i += op.length;
      continue;
    }
    throw new RuleSyntaxError(`허용되지 않은 문자 '${c}'`, i);
  }
  out.push({ k: "end", pos: src.length });
  return out;
}

class Parser {
  private i = 0;
  private depth = 0;
  readonly variables = new Set<string>();

  constructor(private readonly tokens: Token[]) {}

  private peek(): Token {
    return this.tokens[this.i] ?? { k: "end", pos: 0 };
  }

  private next(): Token {
    const t = this.peek();
    this.i++;
    return t;
  }

  private isKw(kw: "and" | "or" | "not"): boolean {
    const t = this.peek();
    return t.k === "kw" && t.kw === kw;
  }

  private isOp(...ops: (CmpOp | ArithOp)[]): CmpOp | ArithOp | null {
    const t = this.peek();
    return t.k === "op" && ops.includes(t.op) ? t.op : null;
  }

  private enter(pos: number): void {
    if (++this.depth > MAX_DEPTH) throw new RuleSyntaxError("식이 너무 깊습니다", pos);
  }

  parseAll(): Node {
    const e = this.or();
    const t = this.peek();
    if (t.k !== "end") throw new RuleSyntaxError("식이 끝나야 할 곳에 다른 내용이 있습니다", t.pos);
    return e;
  }

  private or(): Node {
    let l = this.and();
    while (this.isKw("or")) {
      const pos = this.next().pos;
      l = { t: "bool", k: "or", l: asBool(l, pos), r: asBool(this.and(), pos) };
    }
    return l;
  }

  private and(): Node {
    let l = this.not();
    while (this.isKw("and")) {
      const pos = this.next().pos;
      l = { t: "bool", k: "and", l: asBool(l, pos), r: asBool(this.not(), pos) };
    }
    return l;
  }

  private not(): Node {
    if (this.isKw("not")) {
      const pos = this.next().pos;
      this.enter(pos);
      const e = asBool(this.not(), pos);
      this.depth--;
      return { t: "bool", k: "not", e };
    }
    return this.cmp();
  }

  private cmp(): Node {
    const l = this.sum();
    const op = this.isOp("<", "<=", ">", ">=", "==", "!=");
    if (!op) return l;
    const pos = this.next().pos;
    const r = this.sum();
    if (this.isOp("<", "<=", ">", ">=", "==", "!=")) throw new RuleSyntaxError("비교를 이어 쓸 수 없습니다", this.peek().pos);
    return { t: "bool", k: "cmp", op: op as CmpOp, l: asNum(l, pos), r: asNum(r, pos) };
  }

  private sum(): Node {
    let l = this.term();
    for (let op = this.isOp("+", "-"); op; op = this.isOp("+", "-")) {
      const pos = this.next().pos;
      l = { t: "num", k: "arith", op: op as ArithOp, l: asNum(l, pos), r: asNum(this.term(), pos) };
    }
    return l;
  }

  private term(): Node {
    let l = this.unary();
    for (let op = this.isOp("*", "/"); op; op = this.isOp("*", "/")) {
      const pos = this.next().pos;
      l = { t: "num", k: "arith", op: op as ArithOp, l: asNum(l, pos), r: asNum(this.unary(), pos) };
    }
    return l;
  }

  private unary(): Node {
    if (this.isOp("-")) {
      const pos = this.next().pos;
      this.enter(pos);
      const e = asNum(this.unary(), pos);
      this.depth--;
      return { t: "num", k: "neg", e };
    }
    return this.primary();
  }

  private primary(): Node {
    const t = this.next();
    switch (t.k) {
      case "num":
        return { t: "num", k: "lit", v: t.v };
      case "var":
        if (!ALLOWED.has(t.name)) throw new RuleSyntaxError(`허용되지 않은 변수 '${t.name}'`, t.pos);
        this.variables.add(t.name);
        return { t: "num", k: "var", name: t.name };
      case "(": {
        this.enter(t.pos);
        const e = this.or();
        const close = this.next();
        if (close.k !== ")") throw new RuleSyntaxError("괄호가 닫히지 않았습니다", close.pos);
        this.depth--;
        return e;
      }
      default:
        throw new RuleSyntaxError("숫자, 변수 또는 괄호가 와야 합니다", t.pos);
    }
  }
}

function asNum(n: Node, pos: number): Num {
  if (n.t !== "num") throw new RuleSyntaxError("숫자가 와야 할 곳에 참·거짓 식이 있습니다", pos);
  return n;
}

function asBool(n: Node, pos: number): Bool {
  if (n.t !== "bool") throw new RuleSyntaxError("참·거짓 식이 와야 할 곳에 숫자가 있습니다", pos);
  return n;
}

export type Env = Readonly<Record<string, number | undefined>>;

function evalNum(n: Num, env: Env): number | null {
  switch (n.k) {
    case "lit":
      return n.v;
    case "var": {
      const v = env[n.name];
      return v === undefined || !Number.isFinite(v) ? null : v;
    }
    case "neg": {
      const v = evalNum(n.e, env);
      return v === null ? null : -v;
    }
    case "arith": {
      const l = evalNum(n.l, env);
      const r = evalNum(n.r, env);
      if (l === null || r === null) return null;
      const v = n.op === "+" ? l + r : n.op === "-" ? l - r : n.op === "*" ? l * r : l / r;
      return Number.isFinite(v) ? v : null;
    }
  }
}

function evalBool(n: Bool, env: Env): boolean | null {
  switch (n.k) {
    case "cmp": {
      const l = evalNum(n.l, env);
      const r = evalNum(n.r, env);
      if (l === null || r === null) return null;
      switch (n.op) {
        case "<":
          return l < r;
        case "<=":
          return l <= r;
        case ">":
          return l > r;
        case ">=":
          return l >= r;
        case "==":
          return l === r;
        case "!=":
          return l !== r;
      }
      break;
    }
    case "not": {
      const v = evalBool(n.e, env);
      return v === null ? null : !v;
    }
    case "and":
    case "or": {
      // 모르는 값이 하나라도 있으면 판단하지 않는다. 측정하지 못한 것을 추측하지 않기 위해서다.
      const l = evalBool(n.l, env);
      const r = evalBool(n.r, env);
      if (l === null || r === null) return null;
      return n.k === "and" ? l && r : l || r;
    }
  }
}

export interface CompiledExpr {
  readonly source: string;
  readonly variables: ReadonlySet<string>;
  /** rep: 반복이 끝날 때 판정. frame: 움직이는 동안 프레임마다 판정 */
  readonly scope: "rep" | "frame";
  /** 참·거짓. 필요한 값이 없으면 null(안내하지 않음) */
  evaluate(env: Env): boolean | null;
}

export function compileExpression(source: string): CompiledExpr {
  if (source.length > MAX_EXPRESSION_LENGTH) {
    throw new RuleSyntaxError(`식은 ${MAX_EXPRESSION_LENGTH}자 이하여야 합니다`, MAX_EXPRESSION_LENGTH);
  }
  const parser = new Parser(tokenize(source));
  const ast = asBool(parser.parseAll(), 0);
  const vars = parser.variables;
  const usesRep = [...vars].some((v) => REP_SET.has(v));
  const usesFrame = [...vars].some((v) => FRAME_SET.has(v));
  if (usesRep && usesFrame) {
    throw new RuleSyntaxError("반복 값(peak, rep_duration_s)과 프레임 값을 한 식에 섞을 수 없습니다", 0);
  }
  return {
    source,
    variables: vars,
    scope: usesFrame ? "frame" : "rep",
    evaluate: (env) => evalBool(ast, env),
  };
}
