// 화면 경로(DESIGN 6장). 로그인 확인 → 역할 확인 → (회원) 필수 동의 확인 순서로 막는다.
import { lazy, Suspense, useState } from "react";
import { QueryClientProvider, useQueryClient } from "@tanstack/react-query";
import {
  BrowserRouter,
  Navigate,
  Outlet,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router";
import { api, type Me } from "./api/client";
import { useDocumentVersions, useMe } from "./api/queries";
import { queryClient } from "./app/runtime";
import { InvitePage, LoginPage } from "./features/auth/AuthPages";
import { homeFor } from "./features/auth/home";
import { CheckPage } from "./features/member/CheckPage";
import { missingRequired } from "./features/member/consents";
import { MemberLayout } from "./features/member/MemberLayout";
import { PrivacyPage } from "./features/member/PrivacyPage";
import { ResultPage } from "./features/member/ResultPage";
import { TodayPage } from "./features/member/TodayPage";
import { WelcomePage } from "./features/member/WelcomePage";
import { ErrorState, Loading } from "./ui/ui";

// 차트(Recharts)와 운동 화면(측정 엔진·카메라)은 쓸 때 불러온다.
const TrendsPage = lazy(() =>
  import("./features/member/TrendsPage").then((m) => ({
    default: m.TrendsPage,
  })),
);
const WorkoutPage = lazy(() =>
  import("./features/member/workout/WorkoutPage").then((m) => ({
    default: m.WorkoutPage,
  })),
);

// 개발용 측정 화면. 배포 빌드에서는 import.meta.env.DEV가 false로 바뀌어 코드째 빠진다.
const DevMeasure = import.meta.env.DEV
  ? lazy(() => import("./features/dev/DevMeasure"))
  : null;

/** 로그인한 사람만. 아니면 가려던 주소를 들고 로그인으로 */
function RequireAuth({ children }: { children: (me: Me) => React.ReactNode }) {
  const me = useMe();
  const location = useLocation();
  if (me.isPending) return <Loading />;
  if (me.isError)
    return <ErrorState error={me.error} onRetry={() => void me.refetch()} />;
  if (!me.data)
    return (
      <Navigate
        to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`}
        replace
      />
    );
  return <>{children(me.data)}</>;
}

/** 회원 화면: 회원만, 필수 동의가 없으면 /welcome으로(내 데이터는 동의 없이도 볼 수 있다) */
function MemberGate({
  me,
  allowWithoutConsent = false,
  children,
}: {
  me: Me;
  allowWithoutConsent?: boolean;
  children: React.ReactNode;
}) {
  const versions = useDocumentVersions();
  if (me.role !== "member") return <Navigate to={homeFor(me, null)} replace />;
  if (versions.isPending) return <Loading />;
  if (versions.isError)
    return (
      <ErrorState
        error={versions.error}
        onRetry={() => void versions.refetch()}
      />
    );
  if (!allowWithoutConsent && missingRequired(me, versions.data).length > 0)
    return <Navigate to="/welcome" replace />;
  return <>{children}</>;
}

function Member({
  page,
  allowWithoutConsent = false,
  layout = true,
}: {
  page: (me: Me) => React.ReactNode;
  allowWithoutConsent?: boolean;
  layout?: boolean;
}) {
  return (
    <RequireAuth>
      {(me) => (
        <MemberGate me={me} allowWithoutConsent={allowWithoutConsent}>
          {layout ? (
            <MemberLayout userId={me.id}>{page(me)}</MemberLayout>
          ) : (
            page(me)
          )}
        </MemberGate>
      )}
    </RequireAuth>
  );
}

/** 코치·관리자 화면은 P6에서 만든다. 지금은 역할 확인과 로그아웃만 둔다. */
function StaffPlaceholder({ role }: { role: "coach" | "admin" }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  return (
    <RequireAuth>
      {(me) =>
        me.role !== role ? (
          <Navigate to={homeFor(me, null)} replace />
        ) : (
          <div className="shell staff">
            <main id="main" className="page">
              <h1>{role === "coach" ? "회원 목록" : "계정 관리"}</h1>
              <p>이 화면은 다음 단계에서 제공합니다.</p>
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    await api("/auth/logout", { method: "POST" });
                  } catch {
                    // 이미 끝난 로그인이어도 로그인 화면으로 보낸다.
                  }
                  qc.clear();
                  navigate("/login", { replace: true });
                }}
              >
                {busy ? "로그아웃 중" : "로그아웃"}
              </button>
            </main>
          </div>
        )
      }
    </RequireAuth>
  );
}

function WorkoutRoute() {
  // /workout/camera와 /workout/run은 같은 운동 흐름(같은 컴포넌트 인스턴스)이다. 주소만 단계를 나타낸다.
  return (
    <Member
      layout={false}
      page={(me) => (
        <Suspense fallback={<Loading />}>
          <WorkoutPage me={me} />
        </Suspense>
      )}
    />
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/invite/:token" element={<InvitePage />} />
          <Route
            path="/welcome"
            element={
              <Member
                allowWithoutConsent
                page={(me) => <WelcomePage me={me} />}
              />
            }
          />
          <Route path="/" element={<Member page={() => <TodayPage />} />} />
          <Route
            path="/workout/check"
            element={<Member page={() => <CheckPage />} />}
          />
          <Route path="/workout" element={<WorkoutRoute />}>
            <Route path="camera" element={<Outlet />} />
            <Route path="run" element={<Outlet />} />
          </Route>
          <Route
            path="/sessions/:id"
            element={<Member page={(me) => <ResultPage me={me} />} />}
          />
          <Route
            path="/trends"
            element={
              <Member
                page={() => (
                  <Suspense fallback={<Loading />}>
                    <TrendsPage />
                  </Suspense>
                )}
              />
            }
          />
          <Route
            path="/privacy"
            element={
              <Member
                allowWithoutConsent
                page={(me) => <PrivacyPage me={me} />}
              />
            }
          />
          <Route path="/coach/*" element={<StaffPlaceholder role="coach" />} />
          <Route path="/admin/*" element={<StaffPlaceholder role="admin" />} />
          {DevMeasure && (
            <Route
              path="/dev/measure"
              element={
                <Suspense fallback={null}>
                  <DevMeasure />
                </Suspense>
              }
            />
          )}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
