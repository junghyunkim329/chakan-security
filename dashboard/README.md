# Dashboard — SIL IDS·IPS 모니터

ECU(`ECU/`)와 IDPS(`IDPS/`)처럼 **따로 떨어진 모니터링 프로그램**입니다. Gateway에 연결된 IDPS worker(`canidpsd`)가 남기는 기록을 실시간으로 보여 주고, 악성 의심 패킷이 들어오면 화면에 알람을 띄웁니다. 기준 문서는 `project.md` §10·§10.1과 `IDPS/IDS_제작_기준.md` §6.1입니다.

```
CAN(vxcan) → vehicle_gateway → canidpsd ─(JSONL 파일)→ ingest ─(SQLite)→ serve(FastAPI, 읽기 전용) ─(SSE)→ 브라우저
```

- **읽기 전용**: API는 GET만 있고 SQLite를 `mode=ro`로 엽니다. Gateway·worker·CAN으로 가는 경로가 없습니다. 화면의 '확인' 버튼은 그 화면에서만 표시가 바뀌고, 원본 기록은 바뀌지 않습니다.
- **탐지와 통신은 대시보드와 상관없이 계속 돕니다**: worker는 자기 파일에 기록할 뿐 대시보드를 기다리지 않습니다. ingest를 멈췄다 다시 켜면 저장해 둔 byte offset부터 이어서 읽습니다. 그래서 빠지거나 두 번 세는 줄이 없습니다.
- **SSE 재연결**: 이벤트마다 `id`가 붙습니다. 브라우저가 다시 연결하면 `Last-Event-ID` 다음부터 받습니다.

## 화면 구성

| 영역 | 보여 주는 것 | 근거 파일 |
| --- | --- | --- |
| 실시간 CAN 로그 | 1초마다 최신 frame, 검증 결과, 처리 | `observations.jsonl` |
| 탐지·차단 이벤트 + 알람 | IDS 탐지(빨강), IPS 적용 결과(파랑), 토스트·소리·브라우저 알림 | `ids-events.jsonl`, `applications.jsonl` |
| IPS 처리 흐름 | 차단 후보 → 실제 차단 / 우회 / 판정 반영 대기 / 미확인 | 후보를 같은 `session`·`sequence`의 적용 기록과 짝지음. 우회는 Gateway가 관측(`observations.jsonl`, `bypassed: true`)으로 다시 보고한 기록과 짝지음 |
| 규칙별 탐지 | 등록 패턴, Gateway 기본 검증 거부와 그 이유(CRC, 미등록 ID 등) | `rule_id`, `validation_status` |
| CAN ID별 수신 | ID별 frame 수, 거부 수, 마지막 수집 시각 | `observations.jsonl` |
| 상태 표시 | 화면↔서버 연결, 수집기 응답, "데이터 없음"과 "탐지 없음" 구분 | ingest heartbeat |

차단 후보만으로는 차단 성공으로 세지 않습니다. Gateway가 `idps_drop`으로 적용을 확인한 것만 "실제 차단"입니다. 적용 기록이 없는 후보는 worker가 끝났거나(manifest) 같은 실행의 더 뒤 frame이 이미 적용됐을 때만 "미확인"으로 셉니다. 그 전에는 기록이 아직 안 읽혔을 수 있어서 "판정 반영 대기"로 따로 보여 줍니다. 화면 시각은 수집기가 읽은 시각(벽시계)입니다. 기록 안의 `source_timestamp_ns`는 Gateway monotonic 시각이라 서로 다릅니다.

## 설치 (root 필요 없음)

```bash
python3 -m venv ~/.venvs/sil-dashboard
~/.venvs/sil-dashboard/bin/python -m pip install --require-hashes -r dashboard/requirements.txt
```

`requirements.txt`는 버전과 SHA-256을 고정했습니다(Python 3.14, x86_64). 테스트까지 하려면 `requirements-dev.txt`를 설치합니다.

## 실행

저장소 루트에서 터미널 두 개로 실행합니다. 포트에는 기본값이 없습니다. 같은 서버를 쓰는 다른 사람과 겹치지 않는 번호를 직접 고르세요(아래 `<PORT>`).

```bash
cd dashboard
~/.venvs/sil-dashboard/bin/python -m sil_dashboard ingest --db var/dashboard.sqlite3 --results ../IDPS/docs/results
```

```bash
cd dashboard
~/.venvs/sil-dashboard/bin/python -m sil_dashboard serve --db var/dashboard.sqlite3 --port <PORT>
```

`--results` 아래에서 `observations.jsonl`이 있는 폴더(= `canidpsd --output-dir`)를 모두 찾아 따라 읽습니다. IDPS 실제 시험(`ECU/scripts/run/idps-can-test.sh`, root 필요)이 결과를 `IDPS/docs/results/<실행>/<case>/worker/`에 만들면, 그 결과가 바로 화면에 나타납니다.

### 팀원이 보는 방법 (로그인 없이)

서버는 `127.0.0.1`에서만 열립니다. 팀원은 이미 이 서버에 SSH로 로그인하므로, SSH가 인증 역할을 합니다. 서버 설정이나 방화벽은 바꾸지 않습니다.

- VS Code Remote-SSH 사용자: 포트 탭에서 `<PORT>` 전달 → 브라우저로 `http://localhost:<PORT>`
- 터미널 사용자: 자기 노트북에서 `ssh -L <PORT>:127.0.0.1:<PORT> <서버 계정>@<서버 주소>` → `http://localhost:<PORT>`

같은 VM의 다른 로컬 계정도 `127.0.0.1:<PORT>`에 접근할 수 있습니다. 화면은 읽기 전용이지만, 공유 VM이라는 점을 알고 사용하세요.

### root 없이 화면 시연하기 (시뮬레이션)

```bash
~/.venvs/sil-dashboard/bin/python -m sil_dashboard simulate --out var/sim/$(date +%H%M%S) --mode enforce
```

그다음 ingest의 `--results`를 `var/sim`으로 지정합니다. 시뮬레이션은 Gateway·`canidpsd`·CAN을 실행하지 않습니다. 같은 JSONL 형식으로 정상 PDU 4개(`config/signals/can.yaml` 주기)와 공격 4종을 흉내 낸 줄을 씁니다. 공격 4종은 미등록 ID, CRC 오류, 등록 시험 패턴(RPM 7000), worker 지연 우회예요. 폴더에 `SIMULATED.json`이 생기고, 화면에는 노란 **"시뮬레이션 데이터"** 표시가 뜹니다. 탐지 성능 주장에는 실제 `canidpsd` 실행 결과만 사용합니다.

## 테스트

```bash
cd dashboard && ~/.venvs/sil-dashboard/bin/python -m pytest -q tests
```

| 시험 | 확인하는 것 |
| --- | --- |
| 쓰는 중인 마지막 줄 / 재시작 | 끝나지 않은 줄은 기다리고, 재시작 후 중복 없음 |
| 깨진 줄 | 오류로 기록하고 건너뜀, 나머지는 계속 |
| 파일 교체·잘림 | 증거 파일이 바뀌면 다시 읽지 않고 오류로 표시 |
| IPS 분류 | 후보를 실제 차단·우회·미확인으로 나눔 |
| 읽기 전용 | 모든 API가 POST를 거부(405) |
| SSE 재연결 | `Last-Event-ID` 다음부터 빠짐·중복 없이 이어 받음 |
| SSE 시작 위치 | 위치 없이 연결하면 "지금"부터만 받아, 옛 탐지가 새 알람으로 다시 울리지 않음 |
| 결과 폴더 삭제 | 읽을 수 없는 파일은 오류로 한 번 기록하고 다른 실행은 계속 수집 |
| 판정 반영 대기 | 실행 중 후보는 미확인으로 세지 않고, 끝난 뒤에만 미확인으로 셈 |
| 실행별 수집 오류 | 실험을 고르면 그 실행의 수집 오류만 셈 |

2026-11-30 확인 내역은 다음과 같습니다.
- 테스트 9/9 통과(우회 재보고·확장 ID 시험 추가 후). 해시 고정 설치를 새 가상환경에 해서 다시 확인했어요.
- PR #16 코드 리뷰 반영 후 테스트 14/14 통과. 새 시험 6개는 고치기 전 코드에서 실패하는 것을 확인했어요. 고친 뒤 실제 enforce 실행은 그대로 차단 후보 10 → 실제 차단 10, 미확인 0이에요.
- 시뮬레이션 60초 화면 확인(Firefox headless 스크린샷). 초당 약 350 frame으로, `can.yaml` 주기 합과 같아요.
- 이 브랜치의 실제 `canidpsd`를 root 없이 빌드해 enforce 모드로 실행했어요. 로컬 소켓으로 3개 frame을 보냈어요(정상 1, CRC 거부 1, 등록 패턴 1).
  - 그 출력을 ingest한 결과 오류 0건이었어요.
  - 차단 후보 1건이 실제 차단 1건으로 분류됐어요.
- root로 `idps-can-test.sh --decision-timeout-us 20000`를 실행했어요(실제 vxcan → Gateway → `canidpsd`, 결과 `20261130-135920_idps_can_8aed1fc0`, verdict PASS). 실행 중인 ingest가 세 case를 바로 읽었고 수집 오류는 0건이었어요.

  | case | 시험 출력 | 대시보드 |
  | --- | --- | --- |
  | observe | frames=80, blocked=0 | 관측 80, IDS 탐지 10, 관측만 10, 실제 차단 0 |
  | enforce | frames=80, blocked=10 | 관측 80, IDS 탐지 10, 차단 후보 10 → 실제 차단 10, 미확인 0 |
  | worker_failed | frames=80, blocked=0 | 관측 40(worker 종료 전까지), 탐지 0, 차단 0 |

## 아직 하지 않은 것 / 한계

- 실제 시험은 결과 파일이 다 만들어진 뒤 화면에서 확인했습니다. 시험이 도는 동안의 표시 지연은 따로 측정하지 않았습니다.
- 실시간 로그는 1초에 최신 15줄만 가져오므로, 짧은 시간에 많이 들어온 실제 시험 frame은 일부만 로그에 보입니다. 숫자 칸과 이벤트 목록은 전부 셉니다.
- 상태 표시의 3초 기준은 화면 표시용 선택값입니다. 탐지 지연 합격 기준이 아닙니다.
- 표시 지연은 아직 측정하지 않았습니다(ingest 0.25초 주기 + SSE 0.5초 주기). 기존 1초 탐지·기록 기준과는 따로 측정해야 합니다.
- 실시간 로그는 1초마다 최신 15개 frame만 보여 줍니다. 전체 기록은 IDPS 결과 파일과 SQLite에 있습니다.
- 현재 live IDPS 추가 판정은 **등록 패턴**뿐입니다. AutoHack 파일 IDS의 4개 규칙은 live 경로에 연결되지 않았습니다(`IDPS/docs/evidence/gateway-idps.md`).
- 대시보드 DB(`dashboard/var/`)는 로컬 전용이며 Git에서 제외합니다.
- 상태 계산은 화면을 연 사람마다 1초에 한 번씩 DB 전체 기준으로 다시 합니다(2026-11-30, 약 31만 줄에서 0.04초). 기록이 수백만 줄로 쌓이면 느려질 수 있어 별도 이슈로 남겼습니다.
- 2026-11-30 IDS 코드 리뷰에서 문제를 하나 찾았어요(아직 고치지 않음).
  - 상황: worker 응답이 늦어 Gateway가 우회하면, 그 우회 기록을 worker가 sequence 역행으로 보고 버릴 수 있어요.
  - 영향: 이 경우 화면에는 그 후보가 "우회"가 아니라 "미확인"으로 보여요.
- "IDPS 관측 기록" 수에는 우회 재보고가 같은 frame으로 한 번 더 들어갈 수 있어요. 그래서 이 수는 CAN 수신 frame 수와 똑같지 않습니다.
