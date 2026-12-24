# 운영 안내 (runbook)

SPEC 13장 "관측과 운영"이 요구하는 첫 대응이다. R1은 가상 계정으로 시연하는 단계이고, 아래 명령은 이 폴더에서 `docker compose`로 띄운 로컬 환경을 기준으로 한다. **R1에는 백업, 알림, 당번이 없다.** 담당자 지정과 복구 훈련은 R2 조건이다(SPEC 14장).

"장애 시험 결과"는 2026-12-24 P8에서 실제로 서비스를 멈추고 확인한 동작이다([measurements.md](measurements.md#장애-시험)).

## 공통: 먼저 볼 것

```powershell
docker compose ps                                   # 어느 서비스가 healthy가 아닌가
curl.exe -s http://127.0.0.1:8088/api/v1/health/ready  # {"checks":{"database":..,"redis":..}}
docker compose logs api --since 10m
docker compose logs worker --since 10m
```

- 모든 요청에 `request_id`가 붙는다. 화면 오류 안내에 보이는 번호로 서버와 작업자 로그를 찾는다:
  `docker compose logs api worker | Select-String <request_id>`
- 로그(JSON)에는 이름, 이메일, 측정값, 토큰을 남기지 않는다(SPEC 11.2). 문제를 설명하려고 로그에 이런 값을 더하지 않는다.
- 아래 SQL은 DB 소유자 계정으로 연다(앱 계정 `lbc_app`은 행 수준 보안 때문에 기관을 정하지 않으면 아무것도 못 본다):
  `docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'`
- `/health/live`는 프로세스가 살아 있는지만, `/health/ready`는 DB와 Redis까지 본다. ready가 503이면 `checks`에 원인이 있다.

## DB(PostgreSQL) 장애

증상: ready가 503(`database: unavailable`), 거의 모든 주소가 500, 작업자 로그에 연결 오류.

1. `docker compose ps postgres`, `docker compose logs postgres --since 30m`으로 원인(디스크, 메모리, 설정)을 본다.
2. `docker compose up -d --wait postgres` 후 `docker compose up -d --wait`로 나머지를 맞춘다. api와 작업자는 요청마다 연결을 다시 잡으므로 따로 재시작하지 않아도 된다.
3. 마이그레이션 상태를 확인한다: `docker compose run --rm migrate` (이미 최신이면 바로 끝난다).
4. 데이터는 이름 있는 볼륨(`pgdata`)에 있다. **`docker compose down -v`는 볼륨을 지우므로 장애 대응에서 쓰지 않는다.**
5. R1에는 자동 백업이 없다. 손을 대기 전에 지금 상태를 남긴다:
   `docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > backup.dump`
   이 파일에는 개인정보(이름, 이메일)와 운동 기록이 들어 있다. 저장소에 넣지 않고, 다 쓰면 지운다.

## Redis 장애

장애 시험 결과(Redis 중지):

| 기능 | 동작 |
|---|---|
| `/health/ready` | 503, `redis: unavailable` |
| 이미 로그인한 사용자의 운동 저장, 결과, 추이 | 그대로 됨(세션은 DB에 있다) |
| 운동 리포트 | 대기열에 넣지 못해 요청 안에서 바로 템플릿(`fallback_reason=queue_unavailable`) |
| 새 로그인 | **막힘.** 약 10초 뒤 500. 로그인 시도 제한을 Redis에서 세므로, 제한 없이 로그인을 받지 않는다 |
| 작업자 | Redis가 돌아올 때까지 다시 시작을 반복 |
| Redis 시작 후 | api, 작업자, 로그인 모두 재시작 없이 돌아옴 |

1. `docker compose start redis` 또는 `docker compose up -d --wait redis`
2. ready가 200인지, 작업자가 healthy인지 확인한다.
3. 장애 중 만들어진 리포트는 템플릿으로 남는다(다시 만들지 않는다). 회원에게는 정해진 문장으로 보였을 뿐 빠진 기록은 없다.
4. Redis에는 로그인 실패 횟수와 작업 대기열만 있다. 데이터가 사라져도 복구할 것이 없다.

## LLM 장애

LLM은 기본값이 꺼짐(`LBC_LLM_MODE=off`)이다. 켰을 때만 해당한다.

장애 시험 결과(가짜 LLM 서버를 멈춤): 작업자가 2번 시도한 뒤 템플릿으로 끝냈다(`fallback_reason=connection`, 0.03초). 응답이 없으면 30초 제한 뒤 템플릿(`timeout`, 다시 시도하지 않음), 작업자까지 멈추면 90초가 지난 리포트를 조회할 때 템플릿(`stale`)으로 끝난다(ADR 0007). **회원은 늘 리포트를 받는다.**

1. 템플릿 대체 비율을 본다(DB 소유자 계정으로):
   ```sql
   SELECT fallback_reason, count(*) FROM reports
   WHERE created_at > now() - interval '1 hour' GROUP BY 1;
   ```
2. 원인이 상대 서비스(제공사 장애, 키 만료, 요금 한도)면 바로 끈다. `.env`의 `LBC_LLM_MODE=off`로 바꾸고
   `docker compose up -d --wait api worker`. 이후 리포트는 모두 템플릿이다.
3. 키가 새어 나갔을 수 있으면 제공사 콘솔에서 키를 폐기하고 새 키를 `.env`에만 넣는다. 키는 저장소, 로그, 화면에 남기지 않는다.
4. 출력 검사(숫자, 금지 표현, 운동량 권유, 근거)에서 계속 걸리면(`fallback_reason`이 `unknown_number`, `forbidden_terms`, `volume_increase` 등) 모델이나 프롬프트가 바뀐 것이다. 끄고 `python scripts/eval_reports.py`로 평가 사례를 다시 돌린 뒤 켠다.

## 잘못된 모델 배포

자세 분류 모델은 **섀도 모드**라 회원 화면, 횟수, 안내에는 쓰이지 않는다(SPEC 8.1). 점수는 `model_scores`에 `model_version`과 함께 저장되고, 코치 회원 상세의 접힌 "시험 중인 기능"에만 요약이 나온다.

1. 어느 판이 들어갔는지 본다: `models/pose-classifier/v1/metadata.json`, 그리고
   `SELECT model_version, count(*), avg(score) FROM model_scores WHERE created_at > now() - interval '1 day' GROUP BY 1;`
2. 이전 판으로 되돌린다: `git checkout <이전 커밋> -- models/pose-classifier/v1` 후 `docker compose up --build -d --wait api`.
   모델 파일을 빼기만 해도 반복 저장은 그대로 되고 점수만 쌓이지 않는다.
3. 잘못된 판의 점수는 `model_version`으로 가려낼 수 있다. 지우기 전에 위 명령으로 DB를 남긴다.
4. 승격(회원에게 보이기) 전이면 피해는 코치 화면의 섀도 요약뿐이다. 승격 조건은 SPEC 8.4.

측정 엔진(`apps/web/src/engine`)이나 운동 정의(`exercises/*.yaml`)를 잘못 배포했을 때도 같은 방식으로 되돌린다. 세션에는 `engine_version`, 세트에는 `exercise_version`이 저장되어 있어 영향받은 기록을 가려낼 수 있고, 추이 그래프는 판이 바뀐 곳에서 끊어 비교하지 않는다.

## 개인정보 유출 의심

R1은 가상 계정만 쓴다. 실제 사람의 정보가 들어갔다면 그것부터 사고로 본다.

1. **기록을 지우지 않는다.** 로그와 DB 상태를 먼저 남긴다(`docker compose logs --no-color > incident.log`, 위의 `pg_dump`). 이 파일들도 개인정보로 다룬다.
2. 범위를 본다. 관리자 화면 `/admin/audit` 또는
   `SELECT at, actor_id, action, target_type, target_id FROM audit_events WHERE at > now() - interval '7 days' ORDER BY at;`
   코치가 회원 기록을 볼 때마다 `member.view`, 막힌 시도는 `member.view_denied`가 남는다. 내려받기는 `data.export`. 평소와 다른 계정, 시간, 양을 찾는다.
3. 의심 계정을 막는다. 관리자 화면에서 비활성화하면 그 계정의 로그인이 모두 끝난다. 모든 로그인을 끝내야 하면
   `UPDATE auth_sessions SET revoked_at = now() WHERE revoked_at IS NULL;` (모두 다시 로그인한다. 행은 남겨 조사에 쓴다).
4. 비밀 값이 새었으면 바꾼다: `LBC_SECRET_KEY`(로그인 시도 키와 IP 해시에 쓰임), DB 비밀번호, LLM 키. `.env`를 고친 뒤 `docker compose up -d --wait`.
5. 외부 LLM을 켜 두었다면 끈다(위 LLM 장애 2번). LLM에는 이름, 이메일, 메모, ID를 보내지 않지만(ADR 0007), 확인될 때까지 끈다.
6. 영상과 관절 좌표는 서버에 오지 않는다(SPEC 9.1, E2E 네트워크 시험). 유출 범위를 적을 때 이 점과 DB에 있는 항목([privacy-flow.md](privacy-flow.md))을 기준으로 한다.
7. 통지와 신고(개인정보 보호법의 정보주체 통지, 기관 신고 기한)는 R2 전에 법률 검토로 담당자와 절차를 정한다(SPEC 14장). R1에서는 과제 담당자에게 바로 알린다.

## 그 밖에

- **api만 다시 만들었을 때:** nginx가 Docker 내장 DNS로 10초마다 api 주소를 다시 찾는다. P8 전에는 web을 재시작할 때까지 502가 났다.
- **부하:** 동시 50명 시험 결과와 다시 돌리는 방법은 [measurements.md](measurements.md#부하-시험).
- **비밀 정보 검사, 의존성 취약점:** [threat-model.md](threat-model.md#공급망과-비밀-정보).
