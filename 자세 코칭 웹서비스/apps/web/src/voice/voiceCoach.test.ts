import { beforeEach, describe, expect, it } from "vitest";
import { pickKoreanVoice, VoiceCoach, type SoundLike, type SynthLike, type UtteranceLike, type VoiceLike } from "./voiceCoach";

class FakeSynth implements SynthLike {
  spoken: UtteranceLike[] = [];
  cancelled = 0;
  constructor(public voices: VoiceLike[]) {}
  speak(u: UtteranceLike) {
    this.spoken.push(u);
  }
  cancel() {
    this.cancelled++;
  }
  getVoices() {
    return this.voices;
  }
  /** 지금 말하는 문장을 시작·끝낸다 */
  start(i = this.spoken.length - 1) {
    this.spoken[i]!.onstart?.();
  }
  end(i = this.spoken.length - 1) {
    this.spoken[i]!.onend?.();
  }
}

const KO: VoiceLike = { lang: "ko-KR", name: "Korean", localService: true };
const EN: VoiceLike = { lang: "en-US", name: "English" };

let now = 0;
let sounds: string[] = [];
const soundLike: SoundLike = {
  reach: () => sounds.push("reach"),
  setComplete: () => sounds.push("setComplete"),
  chime: () => sounds.push("chime"),
};
const makeUtterance = (text: string): UtteranceLike => ({ text, lang: "", rate: 1, voice: null, onstart: null, onend: null, onerror: null });
const coach = (synth: SynthLike | null) => new VoiceCoach({ synth, makeUtterance, sounds: soundLike, now: () => now });

beforeEach(() => {
  now = 0;
  sounds = [];
});

describe("pickKoreanVoice", () => {
  it("한국어 음성을 고르고, 기기 안 음성을 먼저", () => {
    const remote = { lang: "ko_KR", name: "remote", localService: false };
    expect(pickKoreanVoice([EN, remote, KO])).toBe(KO);
    expect(pickKoreanVoice([EN, remote])).toBe(remote);
    expect(pickKoreanVoice([EN])).toBeNull();
  });
});

describe("VoiceCoach", () => {
  it("한국어로 한 문장씩 말한다", () => {
    const s = new FakeSynth([KO]);
    const c = coach(s);
    expect(c.mode).toBe("speech");
    expect(c.voiceName).toBe("Korean");
    c.say("cue", "가슴을 조금 더 들어 주세요");
    expect(s.spoken.map((u) => [u.text, u.lang, u.voice?.name])).toEqual([["가슴을 조금 더 들어 주세요", "ko-KR", "Korean"]]);
  });

  it("말하는 중에 들어온 안내와 횟수: 안내를 먼저, 횟수는 가장 최근 것만", () => {
    const s = new FakeSynth([KO]);
    const c = coach(s);
    c.say("count", "1");
    c.say("count", "2");
    c.say("cue", "조금 더 천천히 해 볼게요");
    c.say("count", "3");
    s.end();
    s.end();
    s.end();
    expect(s.spoken.map((u) => u.text)).toEqual(["1", "조금 더 천천히 해 볼게요", "3"]);
  });

  it("기다리는 동안 새 안내가 오면 새 안내로 바꾼다. 안내는 안내 문장(info)을 밀어낸다", () => {
    const s = new FakeSynth([KO]);
    const c = coach(s);
    c.say("info", "편한 만큼만 움직여 주세요");
    c.say("info", "1/3");
    c.say("cue", "A");
    c.say("info", "B"); // 기다리는 안내를 밀어내지 않음
    s.end();
    expect(s.spoken.map((u) => u.text)).toEqual(["편한 만큼만 움직여 주세요", "A"]);
  });

  it("오래 기다린 말은 버린다", () => {
    const s = new FakeSynth([KO]);
    const c = coach(s);
    c.say("cue", "A");
    c.say("count", "5");
    now = 2000;
    s.end();
    expect(s.spoken.map((u) => u.text)).toEqual(["A"]);
  });

  it("말을 시작하기까지 걸린 시간을 잰다", () => {
    const s = new FakeSynth([KO]);
    const c = coach(s);
    c.say("cue", "A");
    now = 120;
    s.start();
    expect(c.startLatency.percentile(95)).toBe(120);
  });

  it("오류가 나도 다음 문장으로 넘어간다", () => {
    const s = new FakeSynth([KO]);
    const c = coach(s);
    c.say("cue", "A");
    c.say("count", "1");
    s.spoken[0]!.onerror?.();
    expect(s.spoken.map((u) => u.text)).toEqual(["A", "1"]);
    s.spoken[0]!.onend?.(); // 이미 끝난 문장의 늦은 신호는 무시
    expect(s.spoken).toHaveLength(2);
  });

  it("한국어 음성이 없으면 효과음으로 대신하고 횟수는 말하지 않는다", () => {
    const s = new FakeSynth([EN]);
    const c = coach(s);
    expect(c.mode).toBe("fallback");
    c.say("cue", "A");
    c.say("count", "1");
    expect(s.spoken).toEqual([]);
    expect(sounds).toEqual(["chime"]);
  });

  it("음성 기능이 아예 없는 브라우저도 효과음으로", () => {
    const c = coach(null);
    c.say("info", "A");
    expect(sounds).toEqual(["chime"]);
  });

  it("음성 목록이 늦게 채워지면 다시 고른다", () => {
    const s = new FakeSynth([]);
    const c = coach(s);
    expect(c.mode).toBe("fallback");
    s.voices = [KO];
    c.refreshVoices();
    expect(c.mode).toBe("speech");
  });

  it("음성·효과음·속도를 각각 조절", () => {
    const s = new FakeSynth([KO]);
    const c = coach(s);
    c.updateSettings({ rate: 1.3 });
    c.say("cue", "A");
    expect(s.spoken[0]!.rate).toBe(1.3);
    c.updateSettings({ voice: false });
    expect(s.cancelled).toBe(1);
    c.say("cue", "B");
    expect(s.spoken).toHaveLength(1);
    expect(sounds).toEqual(["chime"]);
    c.updateSettings({ effects: false });
    c.say("cue", "C");
    c.reach();
    c.setComplete();
    expect(sounds).toEqual(["chime"]);
    c.updateSettings({ effects: true });
    c.reach();
    c.setComplete();
    expect(sounds).toEqual(["chime", "reach", "setComplete"]);
  });

  it("멈추면 남은 말을 모두 지운다", () => {
    const s = new FakeSynth([KO]);
    const c = coach(s);
    c.say("cue", "A");
    c.say("count", "1");
    c.stop();
    s.end(0);
    expect(s.spoken).toHaveLength(1);
    c.say("cue", "B");
    expect(s.spoken.map((u) => u.text)).toEqual(["A", "B"]);
  });
});
