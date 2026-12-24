// 계정과 담당 배정(SPEC A1, A2). 초대, 역할 변경, 비활성화는 확인 창을 거친다.
// 마지막 관리자를 없애는 변경은 서버가 막고(409 last_admin), 화면은 그 이유를 보여 준다.
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage, type AssignmentOut, type InviteOut, type Role, type UserOut } from "../../api/client";
import { qk, useAssignments, useUsers } from "../../api/queries";
import { Button, Dialog, ErrorState, Loading } from "../../ui/ui";
import { dateText } from "../coach/coach";
import { STAFF_LOADING } from "../staff/text";
import { ROLE_TEXT, ROLE_TO, STATUS_TEXT } from "./admin";

const ROLES: Role[] = ["member", "coach", "admin"];

function InviteForm() {
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState<Role>("member");
  const [done, setDone] = useState<(InviteOut & { email: string }) | null>(null);

  const invite = useMutation({
    mutationFn: () => api<InviteOut>("/admin/users", { method: "POST", body: { email: email.trim(), name: name.trim(), role } }),
    onSuccess: async (out) => {
      setDone({ ...out, email: email.trim() });
      setEmail("");
      setName("");
      await qc.invalidateQueries({ queryKey: qk.audit });
    },
  });

  const link = done ? `${window.location.origin}/invite/${done.token}` : "";
  return (
    <section aria-labelledby="invite-title">
      <h2 id="invite-title">초대</h2>
      <form
        className="form inline-form"
        onSubmit={(e) => {
          e.preventDefault();
          setDone(null);
          invite.mutate();
        }}
      >
        <label className="field">
          이메일
          <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="off" />
        </label>
        <label className="field">
          이름
          <input type="text" required maxLength={50} value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" />
        </label>
        <div className="field">
          <label htmlFor="invite-role">역할</label>
          <select id="invite-role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {ROLE_TEXT[r]}
              </option>
            ))}
          </select>
        </div>
        <Button type="submit" variant="primary" busy={invite.isPending} busyLabel="초대 중" disabled={!email.trim() || !name.trim()}>
          초대 주소 만들기
        </Button>
      </form>
      {invite.isError && (
        <p className="field-error" role="alert">
          {errorMessage(invite.error, "staff")}
        </p>
      )}
      {done && (
        <div className="banner" role="status">
          <p>
            {done.email}({ROLE_TEXT[done.role]}) 초대 주소를 만들었습니다. 이 주소는 지금 한 번만 보입니다. 복사해서 초대한 사람에게 직접 전달해 주세요. {dateText(done.expires_at)}까지
            쓸 수 있습니다.
          </p>
          <p>
            <label className="field">
              초대 주소
              <input type="text" readOnly value={link} onFocus={(e) => e.target.select()} />
            </label>
          </p>
        </div>
      )}
    </section>
  );
}

type Pending = { user: UserOut; patch: { role?: Role; status?: "active" | "disabled" }; title: string; body: string; confirm: string };

function Users({ users, onPending }: { users: UserOut[]; onPending: (p: Pending) => void }) {
  return (
    <table className="data-table">
      <caption>계정</caption>
      <thead>
        <tr>
          <th scope="col">이름</th>
          <th scope="col">이메일</th>
          <th scope="col">역할</th>
          <th scope="col">상태</th>
          <th scope="col">관리</th>
        </tr>
      </thead>
      <tbody>
        {users.map((u) => (
          <tr key={u.id}>
            <td data-label="이름">{u.name}</td>
            <td data-label="이메일">{u.email}</td>
            <td data-label="역할">
              <select
                aria-label={`${u.name} 역할`}
                value={u.role}
                disabled={u.status === "deletion_requested"}
                onChange={(e) => {
                  const role = e.target.value as Role;
                  onPending({
                    user: u,
                    patch: { role },
                    title: `${u.name}의 역할을 바꿀까요?`,
                    body: `${ROLE_TEXT[u.role]}에서 ${ROLE_TO[role]} 바꿉니다. 바뀐 역할에 맞는 화면과 권한이 적용됩니다.`,
                    confirm: "역할 바꾸기",
                  });
                }}
              >
                {ROLES.map((r) => (
                  <option key={r} value={r}>
                    {ROLE_TEXT[r]}
                  </option>
                ))}
              </select>
            </td>
            <td data-label="상태">{STATUS_TEXT[u.status]}</td>
            <td data-label="관리">
              {u.status === "active" && (
                <Button
                  aria-label={`${u.name} 비활성화`}
                  onClick={() =>
                    onPending({
                      user: u,
                      patch: { status: "disabled" },
                      title: `${u.name} 계정을 비활성화할까요?`,
                      body: "비활성화하면 바로 로그아웃되고 다시 로그인할 수 없습니다. 기록은 지워지지 않으며, 나중에 다시 사용으로 바꿀 수 있습니다.",
                      confirm: "비활성화",
                    })
                  }
                >
                  비활성화
                </Button>
              )}
              {u.status === "disabled" && (
                <Button
                  aria-label={`${u.name} 다시 사용`}
                  onClick={() =>
                    onPending({ user: u, patch: { status: "active" }, title: `${u.name} 계정을 다시 사용할까요?`, body: "다시 로그인할 수 있게 됩니다.", confirm: "다시 사용" })
                  }
                >
                  다시 사용
                </Button>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Assignments({ users }: { users: UserOut[] }) {
  const qc = useQueryClient();
  const list = useAssignments();
  const [coachId, setCoachId] = useState("");
  const [memberId, setMemberId] = useState("");
  const [ending, setEnding] = useState<AssignmentOut | null>(null);
  const name = (id: string) => users.find((u) => u.id === id)?.name ?? "알 수 없음";
  const refresh = async () => {
    await qc.invalidateQueries({ queryKey: qk.assignments });
    await qc.invalidateQueries({ queryKey: qk.audit });
  };

  const create = useMutation({
    mutationFn: () => api<AssignmentOut>("/admin/assignments", { method: "POST", body: { coach_id: coachId, member_id: memberId } }),
    onSuccess: async () => {
      setMemberId("");
      await refresh();
    },
  });
  const end = useMutation({
    mutationFn: (a: AssignmentOut) => api<AssignmentOut>(`/admin/assignments/${a.id}`, { method: "PATCH", body: { ended: true } }),
    onSuccess: async () => {
      setEnding(null);
      await refresh();
    },
  });

  if (list.isPending) return <Loading label={STAFF_LOADING} />;
  if (list.isError) return <ErrorState tone="staff" error={list.error} onRetry={() => void list.refetch()} />;

  const active = list.data;
  const assigned = new Set(active.map((a) => a.member_id));
  const coaches = users.filter((u) => u.role === "coach" && u.status === "active");
  const members = users.filter((u) => u.role === "member" && u.status === "active" && !assigned.has(u.id));

  return (
    <section aria-labelledby="assign-title">
      <h2 id="assign-title">담당 배정</h2>
      <form
        className="form inline-form"
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate();
        }}
      >
        <div className="field">
          <label htmlFor="assign-coach">코치</label>
          <select id="assign-coach" value={coachId} onChange={(e) => setCoachId(e.target.value)}>
            <option value="">코치를 고르세요</option>
            {coaches.map((u) => (
              <option key={u.id} value={u.id}>
                {u.name}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="assign-member">회원(담당 코치가 없는 회원)</label>
          <select id="assign-member" value={memberId} onChange={(e) => setMemberId(e.target.value)}>
            <option value="">회원을 고르세요</option>
            {members.map((u) => (
              <option key={u.id} value={u.id}>
                {u.name}
              </option>
            ))}
          </select>
        </div>
        <Button type="submit" variant="primary" busy={create.isPending} busyLabel="배정 중" disabled={!coachId || !memberId}>
          배정
        </Button>
      </form>
      {create.isError && (
        <p className="field-error" role="alert">
          {errorMessage(create.error, "staff")}
        </p>
      )}
      {active.length === 0 ? (
        <p>진행 중인 배정이 없습니다.</p>
      ) : (
        <table className="data-table">
          <caption>진행 중인 배정</caption>
          <thead>
            <tr>
              <th scope="col">코치</th>
              <th scope="col">회원</th>
              <th scope="col">시작</th>
              <th scope="col">관리</th>
            </tr>
          </thead>
          <tbody>
            {active.map((a) => (
              <tr key={a.id}>
                <td data-label="코치">{name(a.coach_id)}</td>
                <td data-label="회원">{name(a.member_id)}</td>
                <td data-label="시작">{dateText(a.started_at)}</td>
                <td data-label="관리">
                  <Button aria-label={`${name(a.member_id)} 배정 끝내기`} onClick={() => setEnding(a)}>
                    배정 끝내기
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <Dialog open={ending !== null} title={ending ? `${name(ending.member_id)}의 담당 배정을 끝낼까요?` : ""} onClose={() => setEnding(null)}>
        <p>{ending ? `${name(ending.coach_id)} 코치가 더 이상 이 회원의 기록을 볼 수 없습니다. 기록은 지워지지 않습니다.` : ""}</p>
        {end.isError && (
          <p className="field-error" role="alert">
            {errorMessage(end.error, "staff")}
          </p>
        )}
        <div className="actions">
          <Button variant="danger" busy={end.isPending} onClick={() => ending && end.mutate(ending)}>
            배정 끝내기
          </Button>
          <Button onClick={() => setEnding(null)}>취소</Button>
        </div>
      </Dialog>
    </section>
  );
}

export function UsersPage() {
  const qc = useQueryClient();
  const users = useUsers();
  const [pending, setPending] = useState<Pending | null>(null);

  const change = useMutation({
    mutationFn: (p: Pending) => api<UserOut>(`/admin/users/${p.user.id}`, { method: "PATCH", body: p.patch }),
    onSuccess: async () => {
      setPending(null);
      await qc.invalidateQueries({ queryKey: qk.users });
      await qc.invalidateQueries({ queryKey: qk.assignments });
      await qc.invalidateQueries({ queryKey: qk.audit });
    },
  });
  const close = () => {
    setPending(null);
    change.reset();
  };

  if (users.isPending) return <Loading label={STAFF_LOADING} />;
  if (users.isError) return <ErrorState tone="staff" error={users.error} onRetry={() => void users.refetch()} />;
  const all = users.data.pages.flatMap((p) => p.items);

  return (
    <>
      <h1>계정과 배정</h1>
      <InviteForm />
      <section aria-labelledby="users-title">
        <h2 id="users-title">계정 {all.length}개</h2>
        <Users users={all} onPending={setPending} />
        {users.hasNextPage && (
          <Button busy={users.isFetchingNextPage} onClick={() => void users.fetchNextPage()}>
            더 보기
          </Button>
        )}
      </section>
      <Assignments users={all} />
      <Dialog open={pending !== null} title={pending?.title ?? ""} onClose={close}>
        <p>{pending?.body}</p>
        {change.isError && (
          <p className="field-error" role="alert">
            {errorMessage(change.error, "staff")}
          </p>
        )}
        <div className="actions">
          <Button variant={pending?.patch.status === "disabled" ? "danger" : "primary"} busy={change.isPending} onClick={() => pending && change.mutate(pending)}>
            {pending?.confirm}
          </Button>
          <Button onClick={close}>취소</Button>
        </div>
      </Dialog>
    </>
  );
}
