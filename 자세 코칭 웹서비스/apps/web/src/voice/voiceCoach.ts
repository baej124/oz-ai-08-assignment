// 음성 대기열(DESIGN 8장, SPEC 7.5).
// - 한 번에 한 문장. 안내와 횟수가 겹치면 안내를 먼저 말한다.
// - 횟수는 가장 최근 것만 남긴다(밀린 숫자를 몰아서 읽지 않는다). 오래 기다린 말은 버린다.
// - 한국어 음성이 없는 기기에서는 효과음으로 대신하고, 글자는 화면이 보여준다.
// 브라우저 음성 기능을 쓰므로 소리는 기기 밖으로 나가지 않는다.
import { RecentValues } from "../pose/stats";

export type SpeechKind = "cue" | "info" | "count";

export interface VoiceLike {
  readonly lang: string;
  readonly name: string;
  readonly localService?: boolean;
}

export interface UtteranceLike {
  text: string;
  lang: string;
  rate: number;
  voice: VoiceLike | null;
  onstart: (() => void) | null;
  onend: (() => void) | null;
  onerror: (() => void) | null;
}

export interface SynthLike {
  speak(u: UtteranceLike): void;
  cancel(): void;
  getVoices(): VoiceLike[];
}

export interface SoundLike {
  /** 목표 도달: 낮은 1음 */
  reach(): void;
  /** 세트 완료: 2음 */
  setComplete(): void;
  /** 음성 대신 쓰는 부드러운 알림음(경고음 아님) */
  chime(): void;
}

export interface VoiceSettings {
  voice: boolean;
  effects: boolean;
  /** 말하기 속도 0.5~2 */
  rate: number;
}

export const DEFAULT_VOICE_SETTINGS: VoiceSettings = { voice: true, effects: true, rate: 1 };

/** 이보다 오래 기다린 말은 상황이 지났으므로 버린다 */
export const STALE_MS = { cue: 4000, info: 6000, count: 1500 } as const;

/** 한국어 음성. 기기 안에서 만드는 음성을 먼저 고른다. */
export function pickKoreanVoice(voices: readonly VoiceLike[]): VoiceLike | null {
  const ko = voices.filter((v) => v.lang.toLowerCase().replace("_", "-").startsWith("ko"));
  return ko.find((v) => v.localService) ?? ko[0] ?? null;
}

interface Item {
  kind: SpeechKind;
  text: string;
  at: number;
}

export interface VoiceCoachDeps {
  synth: SynthLike | null;
  makeUtterance: (text: string) => UtteranceLike;
  sounds: SoundLike;
  now: () => number;
}

export class VoiceCoach {
  private settings: VoiceSettings;
  private voice: VoiceLike | null = null;
  private speaking: Item | null = null;
  private pendingSpeech: Item | null = null;
  private pendingCount: Item | null = null;
  /** 말하기를 요청한 때부터 실제로 말을 시작할 때까지(ms). SPEC 13: p95 500 ms 이하 */
  readonly startLatency = new RecentValues(200);

  constructor(
    private readonly deps: VoiceCoachDeps,
    settings: VoiceSettings = DEFAULT_VOICE_SETTINGS,
  ) {
    this.settings = { ...settings };
    this.refreshVoices();
  }

  /** 음성 목록은 늦게 채워질 수 있다(voiceschanged 때 다시 부른다). */
  refreshVoices(): void {
    this.voice = this.deps.synth ? pickKoreanVoice(this.deps.synth.getVoices()) : null;
  }

  get mode(): "speech" | "fallback" {
    return this.voice ? "speech" : "fallback";
  }

  get voiceName(): string | null {
    return this.voice?.name ?? null;
  }

  updateSettings(s: Partial<VoiceSettings>): void {
    this.settings = { ...this.settings, ...s };
    if (!this.settings.voice) this.stop();
  }

  say(kind: SpeechKind, text: string): void {
    const item: Item = { kind, text, at: this.deps.now() };
    if (!this.settings.voice || this.mode === "fallback") {
      // 음성 대신 효과음. 횟수는 화면의 큰 숫자로 충분하다.
      if (kind !== "count" && this.settings.effects) this.deps.sounds.chime();
      return;
    }
    if (kind === "count") this.pendingCount = item;
    else if (!this.pendingSpeech || kind === "cue" || this.pendingSpeech.kind === "info") this.pendingSpeech = item;
    this.pump();
  }

  reach(): void {
    if (this.settings.effects) this.deps.sounds.reach();
  }

  setComplete(): void {
    if (this.settings.effects) this.deps.sounds.setComplete();
  }

  /** 운동을 멈추면 남은 말을 모두 지운다. */
  stop(): void {
    this.pendingSpeech = null;
    this.pendingCount = null;
    this.speaking = null;
    this.deps.synth?.cancel();
  }

  private take(): Item | null {
    const now = this.deps.now();
    const fresh = (i: Item | null) => (i && now - i.at <= STALE_MS[i.kind] ? i : null);
    this.pendingSpeech = fresh(this.pendingSpeech);
    this.pendingCount = fresh(this.pendingCount);
    // 안내를 먼저, 그다음 횟수
    const next = this.pendingSpeech ?? this.pendingCount;
    if (next === this.pendingSpeech) this.pendingSpeech = null;
    else this.pendingCount = null;
    return next;
  }

  private pump(): void {
    if (this.speaking || !this.deps.synth) return;
    const item = this.take();
    if (!item) return;
    this.speaking = item;
    const u = this.deps.makeUtterance(item.text);
    u.lang = "ko-KR";
    u.voice = this.voice;
    u.rate = this.settings.rate;
    u.onstart = () => this.startLatency.push(this.deps.now() - item.at);
    const done = () => {
      if (this.speaking !== item) return;
      this.speaking = null;
      this.pump();
    };
    u.onend = done;
    u.onerror = done;
    this.deps.synth.speak(u);
  }
}
