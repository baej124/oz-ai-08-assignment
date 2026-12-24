// 운동 화면 위에 올리는 것: 세트 사이 휴식(DESIGN 7.3: 남은 휴식 시간과 다음 운동만), 중지 이유 고르기.
import { useEffect, useRef, useState } from "react";
import type { StopReason } from "../../../api/client";
import { Dialog } from "../../../ui/ui";
import { STOP_TEXT } from "../summary";

const EXTEND_S = 30;

/**
 * 세트 사이 휴식. seconds가 0이면 자동으로 넘어가지 않고 회원이 누를 때까지 기다린다.
 * 시간을 늘리거나(+30초) 바로 시작할 수 있다(DESIGN 11장: 제한 시간은 늘리거나 끌 수 있다).
 */
export function RestView({ seconds, nextLabel, onDone }: { seconds: number; nextLabel: string; onDone: () => void }) {
  const [left, setLeft] = useState(seconds);
  const doneRef = useRef(onDone);
  const auto = seconds > 0;

  useEffect(() => {
    doneRef.current = onDone;
  }, [onDone]);

  useEffect(() => {
    if (!auto) return;
    const t = window.setInterval(() => setLeft((s) => s - 1), 1000);
    return () => window.clearInterval(t);
  }, [auto]);

  useEffect(() => {
    if (auto && left <= 0) doneRef.current();
  }, [auto, left]);

  return (
    <section className="stage-rest" aria-labelledby="rest-title">
      <h2 id="rest-title">쉬는 시간</h2>
      {auto && (
        <p className="stage-rest-time" aria-live="off">
          {Math.max(0, left)}초
        </p>
      )}
      <p className="stage-rest-next">다음: {nextLabel}</p>
      <div className="stage-rest-actions">
        {auto && (
          <button type="button" className="stage-small-btn" onClick={() => setLeft((s) => s + EXTEND_S)}>
            30초 더 쉬기
          </button>
        )}
        <button type="button" className="stage-small-btn stage-primary" onClick={onDone}>
          {auto ? "바로 시작" : "준비되면 시작"}
        </button>
      </div>
    </section>
  );
}

/** 중지 이유(DESIGN 7.3). 고르기 전까지 운동은 멈춰 있다. */
export function StopDialog({ open, onReason, onContinue }: { open: boolean; onReason: (r: StopReason) => void; onContinue: () => void }) {
  return (
    <Dialog open={open} title="운동을 멈췄어요. 이유를 골라 주세요" onClose={onContinue} className="stage-dialog">
      <div className="stop-reasons" role="group" aria-label="중지 이유">
        {(Object.keys(STOP_TEXT) as StopReason[]).map((r) => (
          <button key={r} type="button" className={r === "pain" ? "stop-reason stop-pain" : "stop-reason"} onClick={() => onReason(r)}>
            {STOP_TEXT[r]}
          </button>
        ))}
      </div>
      <button type="button" className="stage-small-btn" onClick={onContinue}>
        이어서 하기
      </button>
    </Dialog>
  );
}
