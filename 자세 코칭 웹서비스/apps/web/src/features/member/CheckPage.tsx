// 운동 전 확인(DESIGN 6장 /workout/check, SPEC 5.1 U2): 통증·어지러움을 묻고, 소리를 확인하고, 설정을 고른다.
// 통증이나 어지러움이 있다고 하면 운동을 시작하지 않고 상담을 권한다.
import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router";
import { getVoice } from "../../app/runtime";
import { EXERCISES } from "../../exercises";
import { Button } from "../../ui/ui";
import { loadPlan, savePlan, type WorkoutPlan } from "./plan";

type Answer = "yes" | "no" | null;

const QUESTIONS = [
  { id: "pain", text: "지금 아픈 곳이 있나요?" },
  { id: "dizzy", text: "어지럽거나 숨이 많이 차나요?" },
] as const;

const RATES = [
  { value: 0.8, label: "느리게" },
  { value: 1, label: "보통" },
  { value: 1.2, label: "빠르게" },
];

export const COUNSEL_TEXT = "오늘은 운동하지 말고 쉬어요. 통증이나 어지러움이 이어지면 의사와 상담해 주세요.";

export function CheckPage() {
  const [plan, setPlan] = useState<WorkoutPlan | null>(loadPlan);
  const [answers, setAnswers] = useState<Record<string, Answer>>({ pain: null, dizzy: null });
  const [soundNote, setSoundNote] = useState<string | null>(null);
  const navigate = useNavigate();

  if (!plan) return <Navigate to="/" replace />;
  const blocked = Object.values(answers).some((a) => a === "yes");
  const answered = Object.values(answers).every((a) => a !== null);
  const update = (patch: Partial<WorkoutPlan>) => {
    const next = { ...plan, ...patch };
    setPlan(next);
    savePlan(next);
  };

  const soundCheck = () => {
    const { coach, sounds } = getVoice();
    sounds.unlock();
    coach.updateSettings(plan.voice);
    coach.say("info", "소리가 잘 들리나요");
    coach.reach();
    setSoundNote(
      coach.mode === "speech"
        ? "“소리가 잘 들리나요”라고 말했어요. 들리지 않으면 기기 소리를 키워 주세요."
        : "이 기기에는 한국어 음성이 없어요. 안내는 효과음과 큰 글자로 보여 드려요.",
    );
  };

  const start = () => {
    const { coach, sounds } = getVoice();
    sounds.unlock(); // 이 누름으로 소리를 낼 수 있게 된다.
    coach.updateSettings(plan.voice);
    navigate("/workout/camera");
  };

  return (
    <>
      <h1>운동 전 확인</h1>
      <section aria-labelledby="q">
        <h2 id="q">오늘 몸 상태</h2>
        {QUESTIONS.map((q) => (
          <fieldset key={q.id} className="question">
            <legend>{q.text}</legend>
            {(["no", "yes"] as const).map((a) => (
              <label key={a} className="choice">
                <input type="radio" name={q.id} checked={answers[q.id] === a} onChange={() => setAnswers({ ...answers, [q.id]: a })} />
                {a === "yes" ? "예" : "아니요"}
              </label>
            ))}
          </fieldset>
        ))}
        {blocked && (
          <div className="banner banner-stop" role="alert">
            <p>{COUNSEL_TEXT}</p>
            <Link to="/">오늘 화면으로 돌아가기</Link>
          </div>
        )}
      </section>

      {!blocked && (
        <>
          <section aria-labelledby="safety">
            <h2 id="safety">안전 안내</h2>
            <ul>
              {plan.items.map((i) => {
                const d = EXERCISES.get(i.exerciseId);
                return d ? (
                  <li key={d.id}>
                    <strong>{d.name}</strong>: {d.safetyNote}
                    {d.aid ? ` (준비물: ${d.aid})` : ""}
                  </li>
                ) : null;
              })}
            </ul>
          </section>

          <section aria-labelledby="sound">
            <h2 id="sound">소리와 화면</h2>
            <div className="settings">
              <label className="check">
                <input type="checkbox" checked={plan.voice.voice} onChange={(e) => update({ voice: { ...plan.voice, voice: e.target.checked } })} />
                음성 안내
              </label>
              <label className="check">
                <input type="checkbox" checked={plan.voice.effects} onChange={(e) => update({ voice: { ...plan.voice, effects: e.target.checked } })} />
                효과음
              </label>
              <fieldset className="inline">
                <legend>말 빠르기</legend>
                {RATES.map((r) => (
                  <label key={r.value} className="choice">
                    <input type="radio" name="rate" checked={plan.voice.rate === r.value} onChange={() => update({ voice: { ...plan.voice, rate: r.value } })} />
                    {r.label}
                  </label>
                ))}
              </fieldset>
              <label className="check">
                <input type="checkbox" checked={plan.skeleton} onChange={(e) => update({ skeleton: e.target.checked })} />
                뼈대 선 보기
              </label>
              <label className="check">
                <input type="checkbox" checked={plan.restS > 0} onChange={(e) => update({ restS: e.target.checked ? 60 : 0 })} />
                세트 사이 쉬는 시간이 끝나면 자동으로 이어 하기(1분)
              </label>
            </div>
            <Button onClick={soundCheck}>소리 확인</Button>
            {soundNote && (
              <p className="field-help" role="status">
                {soundNote}
              </p>
            )}
          </section>

          <p className="muted">카메라를 켜면 영상은 이 기기 화면에만 보이고, 저장하거나 보내지 않아요.</p>
          <Button variant="primary" onClick={start} disabled={!answered}>
            카메라 켜고 시작
          </Button>
          {!answered && <p className="field-help">두 질문에 답하면 시작할 수 있어요.</p>}
        </>
      )}
    </>
  );
}
