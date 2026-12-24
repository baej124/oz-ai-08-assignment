// 브라우저 음성(speechSynthesis)과 효과음(Web Audio) 연결.
import { VoiceCoach, type SoundLike, type SynthLike, type UtteranceLike, type VoiceSettings } from "./voiceCoach";

/** 낮은 사인파. 경고음처럼 들리지 않게 짧고 부드럽게 한다(DESIGN 8장). */
export class WebAudioSounds implements SoundLike {
  private ctx: AudioContext | null = null;

  /** 브라우저는 사용자가 누른 뒤에만 소리를 낼 수 있다. "소리 확인" 버튼에서 부른다. */
  unlock(): void {
    this.ctx ??= new AudioContext();
    void this.ctx.resume();
  }

  private tone(freq: number, startS: number, durS: number, gain = 0.18): void {
    if (!this.ctx) return;
    const t0 = this.ctx.currentTime + startS;
    const osc = this.ctx.createOscillator();
    const g = this.ctx.createGain();
    osc.type = "sine";
    osc.frequency.value = freq;
    g.gain.setValueAtTime(0, t0);
    g.gain.linearRampToValueAtTime(gain, t0 + 0.02);
    g.gain.exponentialRampToValueAtTime(0.001, t0 + durS);
    osc.connect(g).connect(this.ctx.destination);
    osc.start(t0);
    osc.stop(t0 + durS + 0.05);
  }

  reach(): void {
    this.tone(392, 0, 0.18);
  }

  setComplete(): void {
    this.tone(392, 0, 0.18);
    this.tone(523, 0.22, 0.25);
  }

  chime(): void {
    this.tone(659, 0, 0.15, 0.12);
  }
}

export function createBrowserVoiceCoach(settings?: VoiceSettings): { coach: VoiceCoach; sounds: WebAudioSounds } {
  const sounds = new WebAudioSounds();
  const synth = typeof window !== "undefined" && "speechSynthesis" in window ? window.speechSynthesis : null;
  const coach = new VoiceCoach(
    {
      synth: synth as unknown as SynthLike | null,
      makeUtterance: (text) => new SpeechSynthesisUtterance(text) as unknown as UtteranceLike,
      sounds,
      now: () => performance.now(),
    },
    settings,
  );
  synth?.addEventListener("voiceschanged", () => coach.refreshVoices());
  return { coach, sounds };
}
