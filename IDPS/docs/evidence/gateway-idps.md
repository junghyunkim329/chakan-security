# Gateway IDPS 구현과 실차 차이

기준일: 2026-11-28 (Asia/Seoul). 상태: native 코드·빌드·로컬 회귀 검증과 실제 vxcan의 관측·등록 패턴 실제 거부·worker crash 이후 기존 처리 유지 시험을 확인했다. 이 세 시험 통과와 전체 IDPS/실차 검증 완료를 구분한다.

## 구현 구조

기존 Gateway가 CAN frame을 수신하고 기존 codec으로 검사한다. IDPS adapter는 원본 frame·검사 결과·monotonic 시각·실제 interface·순번·정의 hash를 별도 C 프로그램 `canidpsd`에 전달한다. `observe`는 추가 차단 없이 실제 처리 결과를 비동기로 기록한다. `enforce`는 기존 검증을 통과한 frame에 대해 등록 패턴의 추가 판정을 받고, 일치하면 Gateway cache 갱신을 거부한다. counter 검증은 차단 전의 원래 입력으로 계속 수행한다.

| 위치 | 책임 |
| --- | --- |
| `IDPS/include/canidps.h`, `src/idps_wire.c` | 버전 1 고정 길이 big-endian IPC. 원본 CAN storage와 잘못된 DLC도 보안 관측으로 보존한다. C 구조체 padding을 전송하지 않는다. |
| `IDPS/src/idps_client.c` | 동일 UID local peer, nonblocking 관측/적용 결과 전송, 명시적 전체 요청 deadline, 순번·정책 hash 검증과 오류 시 우회 |
| `IDPS/src/idps_main.c` | 별도 C11 프로세스. SIL 정의에 묶인 등록 패턴 정책, 원본 관측·보안 후보·실제 적용 결과 기록 |
| `ECU/src/gateway/idps_adapter.*` | 기존 codec/cache 연결. 판정을 기다릴 때 cache mutex를 잡지 않는다. 정상 반영·기존 거부·추가 거부를 구분한다. |
| `ECU/src/gateway/idps_environment.cpp` | 현재 namespace inode·ifindex·vxcan kind와 root 소유 marker·run ID 확인 |
| `ECU/tests/integration/idps_can.py` | 새로 소유한 격리 namespace·vxcan에서 production Gateway/native worker를 실행하는 시험. 소유 marker·종류 검증 후에만 송신한다. |

AutoHack 파일 IDS와 Python fit/evaluate는 그대로 유지한다. AutoHack 프로파일을 이 Gateway의 자체 SIL PDU에 이식하지 않는다. live 입력의 `gateway_monotonic_ns`와 파일 데이터 상대 시각을 혼동하지 않는다. 현재 live 추가 판정은 등록 패턴이며, AutoHack의 네 시간/coverage 규칙을 live 경로에 연결했다고 표현하지 않는다.

## 정책과 실행 입력

root build는 `build/generated/idps-observe-policy.json`에 빈 관측 정책을 만든다. 정의 identity는 CAN YAML·진단 YAML·codec 상태 정의 header의 SHA-256을 조합한다. ECU·버스별 정의를 분리하고 잘못 연결한 정책을 거부하려는 프로젝트 선택이며 인증 서명이나 OEM 승인 증거가 아니다.

추가 판정 정책은 `schema_version=1`, `kind=registered_frame_patterns`, `definition_sha256`, `purpose`, `rules`를 갖는다. rule은 고유 `id`, 11-bit `can_id`, `dlc`, 8-byte `mask`·`value`다. 해당 ID의 규칙만 직접 찾고, 같은 ID에서는 정책 순서의 첫 일치를 사용한다. DLC 밖의 mask나 mask 밖의 value는 거부한다. 관측 정책/시험 정책을 구분하고, `enforce`에는 비어 있지 않은 `sil_test` 정책만 허용한다. 제품의 비공개 rule format을 재현한 것이 아니다.

Gateway 활성화에는 socket·mode·recovery·marker·run ID가 필요하다. `enforce`에는 정책 파일 SHA-256과 양수 `--idps-timeout-us`를 추가로 요구한다. 배포 기본값은 없다. `restart`는 해당 실행에서 연결 실패 뒤 추가 판정을 우회하며, `reconnect`는 후속 frame에서 재연결하고 같은 정책 hash의 해당 순번 응답을 확인한 뒤 적용한다. 현재 패턴은 무상태다. 시간 기반 탐지를 추가할 때도 이 복구가 충분하다고 일반화하지 않는다.

이전 검토안의 ‘3배 초과 자동 차단’과 ‘수동 재시작 고정’은 채택하지 않았다. 현재 추가 차단의 실행값은 명시적 실험 정책이며 양산 배포값이 아니다.

## 기록과 장애 경계

- `observations.jsonl`: 원본 관측과 Gateway의 기존 검증 상태. 원본 8-byte storage는 DLC와 구분한다.
- `ids-events.jsonl`: 기존 Gateway 입력 거부와 등록 패턴 후보. 기존 거부를 새 IDPS의 추가 차단으로 세지 않는다.
- `applications.jsonl`: 순번과 원본이 맞는 Gateway의 실제 적용 확인. 후보만 있고 확인이 없으면 `unconfirmed`다.
- `manifest.json`: 실행 파일·정책·정의 hash, 관측·후보·적용 수, 순번 누락·프로토콜 오류·미확인 수와 완료 상태.

관측과 ACK는 nonblocking이다. 포화·쓰기/연결 실패·응답 지연·잘못된 순번 또는 hash에서 정상 frame은 기존 검증 경로를 계속 따른다. malformed CAN payload는 IPC 장애로 처리하지 않는다. worker가 로그를 쓰다가 막혀도 Gateway는 지정한 요청 대기 경계를 적용한다. 일반 Linux scheduling·poll 단위로 인해 hard real-time 또는 정확한 WCET를 보장하지 않는다.

동일 peer의 재연결은 순번 연속성을 유지하며 첫 관측 이전 누락도 집계한다. 부재한 frame의 내용을 복원하거나 SocketCAN kernel 수신 유실 0을 주장하지 않는다. 파일 flush/close 오류를 성공 manifest로 남기지 않는다. 입력·출력은 로컬 결과 폴더에 보관한다.

## 실차와의 차이·이유·검증

| 항목 | 현재 SIL 선택과 이유 | 확인하거나 더 필요한 것 |
| --- | --- | --- |
| 적용 위치 | 이미 존재하는 Gateway cache 반영 경계를 사용한다. 기존 차량 역할·권한 경계를 유지한다. | 같은 CAN에서 다른 ECU가 이미 받은 frame을 제거하거나 버스 DoS를 해소하는 기능은 아니다. |
| 차량 사양 | 현재 CAN YAML의 프로젝트 PDU를 사용한다. 공개 RAV4 전환이나 현대 AutoHack용 decoder 완료를 가정하지 않는다. | OEM/차종별 신호·권한·운영 상태 정의 확보 후 별도 정책으로 검증한다. |
| 등록 패턴 | 공개 N-IDPS의 등록 패턴·적용 전 검증 취지를 참고했다. 시험 signature는 유효 범위 RPM=7000이며 추가 거부 경로를 확인하는 인위적 fixture다. | 이 값이 공격이라는 실차 근거는 없다. 실제 배포 정책으로 사용하지 않는다. |
| 실행 플랫폼 | Linux C worker와 Gateway C++ process를 분리해 worker 종료/지연을 우회한다. | MCU/RTOS의 task·메모리·watchdog 격리와 같지 않다. 같은 UID·root·kernel 장애는 격리하지 못한다. |
| 오류 시 전달 유지 | 사용자가 선택한 추가 예방 오류 처리다. 기존 CRC/counter/범위·권한·상태 검사를 해제하지 않는다. | 실제 기능별 fail-open/fail-closed는 안전 분석·OEM 요구로 별도 결정해야 한다. |
| cache/BodyControl | 추가 거부 frame은 정상값과 freshness를 갱신하지 않는다. 기존 stale 표시와 차량 상태 검사를 유지한다. | 0x100이 차단되어 freshness가 저하되면 Window 요청도 거부될 수 있다. 전체 LIN/BodyControl 영향 시험은 별도다. |
| 복구 | 실행자가 선택한 restart/reconnect 동작과 정책·순번 검증을 구현한다. | 자동 복구 시간·재시도 정책을 OEM 값으로 만들지 않는다. stateful 탐지는 별도 재동기화가 필요하다. |
| 가상 CAN | 프로젝트가 새로 만든 vxcan과 namespace·root 소유 marker를 사용한다. | bitrate/arbitration·전기적 고장·bus-off·실제 장치 지연은 재현하지 못한다. |
| 예방 범위 | CAN→VehicleState 경계의 registered-pattern 추가 거부다. | 별도 doip_gateway의 진단 예방·H-IDS·완전한 AUTOSAR IdsM/IdsR·vSOC·대시보드는 이 구현의 완료 범위가 아니다. |

설계 근거는 [공개 IDPS 자료와 적용 경계](idps-public-design-basis.md), `project.md` §2.1/2.1.1·§10.1·§11.3·§15와 지정 R155 원문+Amendment 1~3 누적 §7.3.3/7.3.4/7.3.6/7.3.7 및 지정 ISO/SAE 21434 기반 매뉴얼을 따른다. R156의 업데이트 진위성·무결성은 별도 범위이며 원격 정책 업데이트를 추가하지 않았다.

## 검증 현황

2026-11-28 로컬 검증: 빌드 성공, IDS pytest 84 통과·5 skip, IDS native CTest 2/2, ECU CTest 18/18(종료 동작 회귀 2개를 실행하는 새 CTest 포함). skip 5개는 sandbox의 UNIX socket bind 제한으로 실행하지 못한 프로세스 통신 시험이다. 통과로 세지 않는다. wire codec의 ASan·UBSan 실행도 오류 없이 종료했다. 이 실행은 `ASAN_OPTIONS=detect_leaks=0`이므로 메모리 누수 검사 통과를 의미하지 않는다.

독립 코드 점검에서 첫 연결의 중복 guard, 주입 도구의 물리 CAN/소유 확인, 종료 시 cleanup, 시험 패킷 offset, 재연결 누락 기록, 잘못된 JSON root의 controlled rejection을 확인해 보완했다. 이 중 소켓·CAN 연동의 실제 효과는 root 실행 결과로 재확인해야 한다.

root 가상 CAN 실행 요청 명령:

```bash
cd /home/shsh/chakan-security
bash ECU/scripts/run/idps-can-test.sh --decision-timeout-us 20000
```

`20000us`는 이 재현 명령의 명시적 시험 입력이며 배포 기본값이 아니다. 이 시험은 새로 소유한 namespace에서 관측·등록 패턴 추가 거부·worker 종료 시 전달 유지를 비교한다. 결과는 `IDPS/docs/results/*_idps_can_*/`에 저장한다. 정상 30분, 공격 seed 고정 5회, 전체 CAN→SOME/IP p99·BodyControl·복구·부하 장시간 시험까지 통과했다는 뜻은 아니다.

### 첫 root 실행: 2/3 통과, 장애 시험 재검증 필요

로컬 실행 식별자: `20261128-141236_idps_can_44298d42`. 같은 정책 hash·정의 hash로 production Gateway와 C worker를 실제 vxcan에 연결했다. 각 정상 case의 송신 라벨·원본 관측·순번·정책 hash·후보·실제 적용 기록을 전수 대조했다.

| 시험 | Gateway 결과 | worker 결과 | 판정 |
| --- | --- | --- | --- |
| observe | 80 frame, 추가 거부 0건, 최종 RPM 7000 | 80 frame, 후보 10건, 실제 추가 거부 0건, 누락·프로토콜 오류·미확인 0 | 통과 |
| enforce | 80 frame, 실제 추가 거부 10건, 마지막 정상 RPM 1000 유지 | 후보 10건과 실제 거부 10건 일치, 누락·프로토콜 오류·미확인 0 | 통과 |
| worker_failed | 40 frame, 우회 0건, RPM 1000 | 정상 40 frame 이후 interrupted | 실패: 장애 이후 입력 처리 미검증 |

enforce의 80회 query 중 관측 최대 대기시간은 641,410ns(약 0.641ms)였다. 이 작은 표본의 최댓값이며 전체 CAN→SOME/IP 지연·p99·WCET 또는 배포 timeout 근거가 아니다. Gateway `lost_frames=0`은 기존 counter 검사 결과이며 kernel 수신 유실 0을 뜻하지 않는다.

실패 원인: 정상 전송의 마지막 frame부터 후속 전송 첫 frame까지 2.101초가 걸렸다. worker manifest는 정상 전송 종료 약 0.011초 뒤 interrupted로 기록됐지만, 종료 래퍼를 기다리는 동안 2초짜리 Gateway가 먼저 끝났다. 후속 송신 라벨은 Gateway 최종 report보다 약 0.5초 뒤 기록됐다. 따라서 fail-open 고장으로 단정하거나 우회 성공으로 처리할 수 없다.

수정: 장애 주입만 시험 소유 worker process group에 SIGKILL을 보내 즉시 종료하고, 후속 CAN 주입 전 Gateway 생존을 확인한다. 정상 cleanup의 SIGTERM은 유지한다. 갑작스러운 process crash를 시험하므로 이 경우 worker의 종료 manifest를 기대하지 않는다. `fault.json`에 주입 전후 monotonic 시각·signal·Gateway 생존을 기록한다. 지연된 SIGTERM handler를 가진 실제 자식 프로세스와 정상 종료 자식 프로세스로 회귀 시험을 추가했다.

### 재실행: 3/3 통과와 작업 경로 변경

로컬 실행 식별자: `20261128-142152_idps_can_3c43b9c6`. 관측·차단 모드의 송신 라벨 80개씩을 worker 원본 관측과 순번·payload로 전수 대조하고, 차단 후보와 Gateway 적용 ACK도 대조했다. `fault.json`은 worker SIGKILL 뒤 Gateway 생존을 확인했다.

| 시험 | frame | 실제 추가 거부 | 추가 판정 우회 | 최종 cache RPM | 결과 |
| --- | --- | --- | --- | --- | --- |
| observe | 80 | 0 | 0 | 7000 | 통과 |
| enforce | 80 | 10 | 0 | 1000 | 통과 |
| worker_failed | 80 | 0 | 40 | 7000 | 통과 |

observe/enforce의 worker manifest는 `complete`이고 누락·프로토콜 오류·미확인은 0이다. enforce의 이번 80회 query 최대 대기는 475,108ns(약 0.475ms)였다. worker_failed는 정상 40개 이후 송신된 40개 모두 Gateway가 처리했다. 그 40개의 worker 관측 전송 실패는 Gateway `queue_drops=40`으로 남았으며, worker가 받은 것처럼 기록하지 않는다. `failures=80`은 판정 시도와 관측 전송의 실패 연산 합계이고 손실 CAN frame 수가 아니다. 강제 종료된 worker의 종료 manifest 부재는 예상된 결과다.

이 결과가 확인된 후 사용자의 조건부 요청에 따라 폴더를 `IDS/`에서 `IDPS/`로 옮겼다. root CMake·Python import/module·시험 도구·문서·Git 제외 설정도 갱신했다. 과거 로컬 결과 245개(4,809,363,010 byte)는 같은 inode·크기·수정 시각으로 보존됐고, 실행 기록 안의 당시 경로는 수정하지 않았다. CAN 실행은 이름 변경 전 경로에서 수행한 증거이며, 새 경로의 `canidpsd` 재빌드 SHA-256은 시험 manifest의 `799685318c447da10345dfde521172521ee382b36aef3733a70bd2610b237c6d`와 일치한다.

아직 별도 검증할 항목은 worker 정지/응답 지연과 늦은 응답, 포화·정책 불일치·재연결, 정상 30분·공격 5회, BodyControl·LIN 영향, 부하·전체 CAN→SOME/IP 지연이다. 이번 유효 범위 RPM 시험 패턴의 성공을 AutoHack 공격 전체 차단이나 실제 차량 보안 성능으로 일반화하지 않는다.
