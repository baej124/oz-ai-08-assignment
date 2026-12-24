// 화면 경로(DESIGN 6장). 로그인 확인 → 역할 확인 → (회원) 필수 동의 확인 순서로 막는다.
import { lazy, Suspense } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import {
  BrowserRouter,
  Navigate,
  Outlet,
  Route,
  Routes,
  useLocation,
} from "react-router";
import type { Me } from "./api/client";
import { useDocumentVersions, useMe } from "./api/queries";
import { queryClient } from "./app/runtime";
import { AuditPage } from "./features/admin/AuditPage";
import { SettingsPage } from "./features/admin/SettingsPage";
import { UsersPage } from "./features/admin/UsersPage";
import { InvitePage, LoginPage } from "./features/auth/AuthPages";
import { homeFor } from "./features/auth/home";
import { MemberDetailPage } from "./features/coach/MemberDetailPage";
import { MembersPage } from "./features/coach/MembersPage";
import { ProgramPage } from "./features/coach/ProgramPage";
import { CheckPage } from "./features/member/CheckPage";
import { missingRequired } from "./features/member/consents";
import { MemberLayout } from "./features/member/MemberLayout";
import { PrivacyPage } from "./features/member/PrivacyPage";
import { ResultPage } from "./features/member/ResultPage";
import { TodayPage } from "./features/member/TodayPage";
import { WelcomePage } from "./features/member/WelcomePage";
import { StaffLayout } from "./features/staff/StaffLayout";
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

/** 코치·관리자 화면: 그 역할만. 다른 역할이면 자기 첫 화면으로 */
function Staff({ role, page }: { role: "coach" | "admin"; page: React.ReactNode }) {
  return (
    <RequireAuth>
      {(me) =>
        me.role !== role ? (
          <Navigate to={homeFor(me, null)} replace />
        ) : (
          <StaffLayout me={me}>{page}</StaffLayout>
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
          <Route
            path="/coach"
            element={<Staff role="coach" page={<MembersPage />} />}
          />
          <Route
            path="/coach/members/:id"
            element={<Staff role="coach" page={<MemberDetailPage />} />}
          />
          <Route
            path="/coach/members/:id/program"
            element={<Staff role="coach" page={<ProgramPage />} />}
          />
          <Route path="/coach/*" element={<Navigate to="/coach" replace />} />
          <Route
            path="/admin/users"
            element={<Staff role="admin" page={<UsersPage />} />}
          />
          <Route
            path="/admin/audit"
            element={<Staff role="admin" page={<AuditPage />} />}
          />
          <Route
            path="/admin/settings"
            element={<Staff role="admin" page={<SettingsPage />} />}
          />
          <Route
            path="/admin/*"
            element={<Navigate to="/admin/users" replace />}
          />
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
