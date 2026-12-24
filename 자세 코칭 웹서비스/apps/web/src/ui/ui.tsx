// 일반 화면의 공통 구성 요소(DESIGN 12장): 불러오는 중·비어 있음·오류, 창, 처리 중 버튼, 의료기기 아님 안내.
import { useEffect, useRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { errorMessage } from "../api/client";

export const MEDICAL_NOTICE =
  "이 서비스는 의료기기가 아니며 질병을 판단할 수 없습니다. 통증이나 질환이 있으면 의사와 상담하세요.";

export function MedicalNotice() {
  return <p className="notice">{MEDICAL_NOTICE}</p>;
}

export function Loading({ label = "불러오는 중이에요" }: { label?: string }) {
  return (
    <p className="state state-loading" role="status" aria-live="polite">
      {label}
    </p>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="state state-empty">{children}</div>;
}

export function ErrorState({ error, onRetry, tone = "member" }: { error: unknown; onRetry?: () => void; tone?: "member" | "staff" }) {
  return (
    <div className="state state-error" role="alert">
      <p>{errorMessage(error, tone)}</p>
      {onRetry && (
        <button type="button" className="btn" onClick={onRetry}>
          다시 시도
        </button>
      )}
    </div>
  );
}

interface BusyButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  busy?: boolean;
  busyLabel?: string;
  variant?: "primary" | "secondary" | "danger";
}

/** 처리 중에는 글자만 바꾸고 크기는 유지한다(DESIGN 12장). */
export function Button({ busy = false, busyLabel = "처리 중", variant = "secondary", children, className, disabled, ...rest }: BusyButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      className={`btn btn-${variant}${className ? ` ${className}` : ""}`}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
    >
      <span className="btn-label" aria-hidden={busy || undefined}>
        {children}
      </span>
      {busy && <span className="btn-busy">{busyLabel}</span>}
    </button>
  );
}

/**
 * 창: 열릴 때 안쪽으로 포커스를 옮기고, Esc로 닫고, 닫히면 원래 위치로 포커스를 돌려준다(DESIGN 12장).
 * 브라우저의 dialog(showModal)를 써서 바깥은 누를 수 없게 한다.
 */
export function Dialog({
  open,
  title,
  onClose,
  children,
  closable = true,
  className,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  closable?: boolean;
  className?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const opener = useRef<Element | null>(null);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      opener.current = document.activeElement;
      d.showModal();
    } else if (!open && d.open) {
      d.close();
    }
  }, [open]);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    const onCancel = (e: Event) => {
      e.preventDefault();
      if (closable) onClose();
    };
    const onCloseEv = () => {
      const el = opener.current;
      if (el instanceof HTMLElement) el.focus();
    };
    d.addEventListener("cancel", onCancel);
    d.addEventListener("close", onCloseEv);
    return () => {
      d.removeEventListener("cancel", onCancel);
      d.removeEventListener("close", onCloseEv);
    };
  }, [closable, onClose]);

  return (
    <dialog ref={ref} className={className ? `dialog ${className}` : "dialog"} aria-labelledby="dialog-title">
      {open && (
        <>
          <h2 id="dialog-title">{title}</h2>
          {children}
        </>
      )}
    </dialog>
  );
}
