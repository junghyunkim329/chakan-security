# Gateway IDPS 구현과 실차 차이

기준일: 2026-11-30 (Asia/Seoul). `748dd44` 검증 상태: 실제 vxcan 기본/장애 반복·native BodyControl 판단·관측/차단 각 30분 정상 흐름의 21개 case를 통과했다. 본문 말미에 근거와 측정 한계를 기록하며, 이를 전체 IDPS/실차 검증 완료와 구분한다.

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

## 2026-11-30 후속 검증 결과

사용자가 현재 SIL의 관측/시험용 등록 패턴 정책으로 검증하고 한계를 명시하도록 결정했다. 기존 Gateway ignition 판단을 조건 변경 없이 cache 공용 함수로 옮겨 실제 요청 경로와 검증이 같은 함수를 호출하게 했다. 실제 C worker·adapter·cache·BodyControl 판단을 연결한 일반 권한 시험에서 정상 허용 → 등록 패턴 거부·마지막 정상값/freshness 유지 → stale 창문 거부 → 정상 프레임 복귀 후 재허용을 확인했다. 이것은 native 판단 경계의 시험이며 원격 principal/IPsec/SOME/IP 요청·LIN actuator 전체 경로의 추가 증거를 의미하지 않는다.

일반 권한의 실제 UNIX socket 시험에서 지연 후 late DROP·재연결, 다른 순번/정책 hash 거부, 관측 queue 포화 시 누락 집계를 검증했다. 이전 sandbox 제한으로 skip했던 process 시험도 sandbox 밖의 동일 non-root 계정으로 실행했다. 새로운 코드에는 새 head에 대한 검토가 필요하며 과거 67fd859 검토를 그대로 적용하지 않는다.

확장 root 실행 명령(관측/차단 각각 30분이므로 전체 약 65분):

```bash
cd /home/shsh/chakan-security
bash ECU/scripts/run/idps-can-test.sh --decision-timeout-us 20000 --extended --normal-duration-s 1800
```

기존 세 case 뒤 실제 Gateway/vxcan에서 worker 정지·late response, worker 재시작/재연결, observer queue 포화를 각각 결정적 입력으로 5회 실행한다. short case가 실패하면 긴 정상 시험을 시작하지 않는다. 별도 native BodyControl case도 기록한다. 정상 구간은 공격 주입 loop 대신 production ECU 세 개와 AP consumer를 사용한다. 기존 SOME/IP evaluator의 전체 경로 p99 ≤50ms·validity/freshness·순번·counter 손실 기준과 추가 거부/우회/로그 누락 0을 함께 확인한다. 1800초 요청값만으로 장시간 합격을 표시하지 않고 실제 경과 시간과 성공 조건을 함께 검사한다. 결과를 받기 전에는 이 확장 CAN/장시간 시험을 완료로 표시하지 않는다.

`run-manifest.json`은 실행 명령·commit·실제 source/binary hash·정의 identity·kernel·CPU 수를 기록한다. 실행별 `metrics.json`은 native process의 1초 간격 CPU tick·RSS/VmHWM 표본이다. 표본 간 peak를 완전히 포착한다고 주장하지 않는다. CAN kernel socket drop은 현재 직접 계측하지 않으며 null로 남긴다. 기존 counter/event 순번 기반 손실 지표와 이를 혼동하지 않는다. 실차 bitrate/arbitration·전기적 장애와 OEM 정상 범위 전체는 이 시험의 범위 밖이다.

로컬 실행 `20261130-021417_idps_can_cb37cfbb`의 **21/21 case가 통과**했다. 기록된 모든 source/binary hash를 현재 파일과 대조했다. 정상 관측 총 1,265,602개의 순번·검증 상태·처리 결과를 스트리밍으로 독립 검산했고, 차단 모드의 632,801개 적용 ACK도 순번·CAN ID·원본 payload·source 시각으로 전수 대조했다. 모든 정상 보안 이벤트 파일은 비어 있었다.

| 시험 | 반복/관측량 | 확인 결과 |
| --- | --- | --- |
| 기존 관측·패턴 차단·worker 종료 | 각 1회 | 모두 통과 |
| worker SIGSTOP/late response | 5회 × 80 frame | 후속 40개 우회, 추가 차단 0, 기존 counter 손실/거부 0 |
| worker 재시작/reconnect | 5회 × 160 frame | 장애 중 40개 우회, 회복 후 실제 거부 10건, ACK 오류·미확인 0 |
| observer 포화·회복 | 5회 × 4,080 frame | Gateway 모두 처리, 관측 누락 3,166건 명시, 914개 기록, 마지막 순번 4,080까지 회복 |
| BodyControl native 경계 | 37 checks | 마지막 정상값·freshness 유지, stale 거부와 정상 복귀 후 재허용 |

재시작 worker의 `sequence_gaps=80`은 새 worker가 보지 못한 이전 prefix를 뜻한다. 이전 worker의 정상 40개와 장애 구간 40개를 합친 prefix이며 CAN frame 80개가 유실됐다는 뜻이 아니다. observer 포화의 관측 누락도 Gateway CAN 수신 유실과 구분한다.

| 정상 구간 | 관측 모드 | 차단 모드 |
| --- | --- | --- |
| consumer 실제 실행 | 1,800.585s | 1,800.462s |
| Gateway 수신 | 632,801 | 632,801 |
| 추가 거부/우회/로그 누락 | 모두 0 | 모두 0 |
| 기존 CAN 거부/counter 손실 | 모두 0 | 모두 0 |
| 측정 event | 89,851 | 89,852 |
| event 순번 누락·malformed·invalid·not-fresh | 모두 0 | 모두 0 |
| CAN→SOME/IP 수신 p99 | 9.481ms | 8.170ms |
| 같은 지연의 관측 최댓값 | 23.491ms | 20.817ms |
| 정상 query 관측 최댓값 | 응답 대기 없음 | 6.280ms |

두 모드 모두 기존 p99 50ms 기준을 충족했다. 서로 다른 시간대에 한 번씩 실행했으므로 차단 모드가 더 빠르다는 성능 우위로 해석하지 않는다. native worker manifest는 두 모드 모두 complete, 후보·실제 추가 거부·프로토콜 오류·순번 누락·미확인 0이다. worker 지연 fixture에서 query 실측 최댓값은 20.096~20.564ms였다. 20ms 설정과 일반 Linux poll/scheduling의 실제 관측을 구분하며 정확한 20ms hard deadline을 보장했다고 표현하지 않는다.

| 1초 간격 표본 자원 | 관측 | 차단 |
| --- | --- | --- |
| Gateway 평균 CPU(한 코어=100%) | 3.245% | 5.357% |
| C worker 평균 CPU(한 코어=100%) | 0.981% | 3.343% |
| Gateway 최대 관측 VmHWM | 8,888 KiB | 8,908 KiB |
| C worker 최대 관측 VmHWM | 6,820 KiB | 6,816 KiB |

모드별 1,794개 표본, 약 1,799초 구간에서 native PID의 CPU tick 차이와 RSS/VmHWM을 독립 집계했다. 이 값은 전체 실행의 정확한 CPU 합계나 종료 직전까지 포함한 절대 peak가 아니다. 원본 `metrics.json`, `resource-audit.json`, `independent-audit.json`은 로컬 결과에만 둔다. 최신 일반 권한 회귀는 pytest 97개(미실행 0), ECU CTest 18/18·IDPS CTest 2/2다. BodyControl의 전체 원격 서비스/LIN 경로와 kernel socket drop·물리 CAN·OEM 배포 적합성은 여전히 이 결과의 완료 주장 범위 밖이다.

기록된 실행 환경은 x86_64·Linux 7.0.0-43-generic·논리 CPU 4개다. 동일 VM의 로컬 파일 기록과 지정한 입력 부하에서 얻은 결과이며 다른 target의 자원·지연 요구를 대신하지 않는다.


## PR #11 수신 큐 지연 수정 (2026-11-30)

[리뷰 댓글](https://github.com/junghyunkim329/chakan-security/pull/11#issuecomment-7269961677)은 IDPS가 timeout 이내 ALLOW를 반환하더라도 CAN 수신 큐 대기가 계속 누적되면 dequeue 시각이 오래된 ignition 상태를 최신화하는 문제를 지적했다. 기존 21-case 결과는 `748dd44`의 증거이며 이 변경 이후 결과로 재사용하지 않는다.

`ECU/src/gateway/can_receive.hpp`와 Gateway의 `recvmsg` 수신 경로는 커널 `SO_TIMESTAMPNS_NEW` ancillary timestamp를 freshness·IDPS 관측 시각에 사용한다. 기존 3/5주기 임계값·정책·IDPS 판정 실패 우회·BodyControl ignition 조건은 유지한다. 수신 timestamp가 없거나 손상/잘림/미래값이면 dequeue 시각으로 대체하지 않고 캐시 갱신을 생략하며 `timestamp_errors`와 stderr로 기록한다. 기본·장애·정상 CAN 시험은 이 오류가 0인지 확인한다.

근거는 [Linux timestamping 공식 문서](https://docs.kernel.org/networking/timestamping.html)의 커널 소프트웨어 수신 시각이다. realtime timestamp를 monotonic 캐시와 연결하려고 수신 전후 clock 상관값을 샘플링한다. 관측한 최대 realtime-minus-monotonic offset을 유지해 시계 조정 시 나이가 축소되는 것을 보수적으로 제한한다. 뒤로 조정된 시계나 긴 샘플링 선점은 상태 나이를 과대평가할 수 있다. 샘플 사이에서 발생했다가 되돌아온 시계 불연속까지 검출하는 보장은 없으며, 하드웨어 timestamp·ECU 생성 시각·OEM 시간 동기화·물리 CAN 지연을 검증한 것은 아니다.

회귀 시험은 production 수신 helper·validator·C IPC·cache를 사용한다. 10ms마다 16개 정상 EngineStatus를 보내고 peer가 각 요청에 15ms 뒤 ALLOW를 반환한다(20ms timeout). 수정 전에는 54개 검사 중 3개가 실패해 실제 대기열의 50ms 초과 상태가 Fresh/ignition 허용으로 남는 것을 재현했다. 수정 후에는 판정 우회 0인 상태에서 STALE·ignition 거부를 확인했다. 일반 권한 시험은 UDP로 CAN 프레임을 운반하므로 vxcan 검증과 구분한다. CTest는 60ms 대기열 보존과 timestamp 누락/잘림 시 fallback 금지도 검사한다.

당시 실제 vxcan 재확인은 실행 전이었고, 후속 실패·수정·성공 기록은 아래에 이어진다. 다음 root 명령은 기존 기본 3-case와 새 `receive_backlog`를 수행한다. 새 case는 소유한 vxcan에서 실제 커널 수신 timestamp·validator·C IPC·cache ignition gate까지 검증하며, 지연 peer는 제어된 시험용 ALLOW 응답기다. full Gateway 경로는 앞의 기본 3-case가 다루며 LIN actuator 결과는 주장하지 않는다.

```bash
cd /home/shsh/chakan-security
bash ECU/scripts/run/idps-can-test.sh --decision-timeout-us 20000
```

원본 데이터·실행 결과는 Git에 포함하지 않는다. 이전 각 30분 측정값은 이전 리비전의 기록으로 유지하며 변경 후 장시간 성능 통과로 표현하지 않는다.

이번 수정의 일반 권한 검증: 전체 ECU/IDPS pytest 141개 통과, subtest 14개 통과, root 전용 ECU CAN 주기 시험 1개 미실행. `SIL_CODEC_VECTORS=.../build/codec_vectors python3 -m pytest ECU/tests IDPS/tests -q`로 C/Python codec 대조도 포함했다. ECU CTest 19/19, IDPS CTest 2/2와 전체 빌드·Python 구문·diff 검사를 통과했다. 새 CTest의 socketpair가 샌드박스에서 차단돼 첫 시도는 중단했으며, socket 접근이 허용된 일반 사용자 실행으로 다시 확인했다. 루트 권한은 사용하지 않았다.


### 실제 vxcan 재실행의 실패와 시험 필터 수정

로컬 실행 `20261130-150815_idps_can_d5ab2d0e` (`5b388f3`)은 **3/4 통과, 전체 실패**다. observe·enforce·worker_failed는 각 80 frame을 처리했고 timestamp 오류·기존 counter 손실·입력 거부는 모두 0이다. enforce에서 시험 패턴 10개를 실제 거부하고 worker 종료 뒤 후속 40개를 우회했다. 관측/차단의 원본 관측 80개씩과 차단 적용 ACK 80개를 송신 라벨·순번·payload·수신 시각으로 대조했다. 실행 manifest의 모든 source hash는 기록 commit과 일치하고 binary 8개도 현재 빌드와 일치한다.

새 receive_backlog는 EngineStatus 16개를 실제 송신했지만 native 수신 probe가 5초 제한에 도달했다. 따라서 STALE/ignition 회귀가 vxcan에서 검증됐다고 주장하지 않는다. 원인은 시험 필터 mask `0xE00007FF`에 CAN_ERR_FLAG가 들어간 것이다. [Linux v7.0 af_can.c `can_rcv_list_find`](https://github.com/torvalds/linux/blob/v7.0/net/can/af_can.c#L347-L355)는 mask의 이 비트가 설정되면 오류 메시지 전용 수신 목록을 선택한다. [공식 SocketCAN SFF 필터 설명](https://docs.kernel.org/networking/can.html#can-filter-usage-optimisation)에 따라 `CAN_EFF_FLAG | CAN_RTR_FLAG | CAN_SFF_MASK`로 고쳤다. 이는 시험용 수신 필터 수정이며 Gateway·IDPS 런타임과 freshness 임계값은 변경하지 않는다.

루트 권한 없는 회귀 시험은 실제 AF_CAN socket을 전체 interface 수신에 등록한 뒤 `/proc/net/can/rcvlist_sff`에서 EngineStatus 데이터 구독을 확인한다. interface 생성이나 CAN 송신은 수행하지 않는다. 수정 전에는 동일 필터가 `rcvlist_err`에만 등록되어 실패했고, 수정 후에는 데이터 목록 등록과 기존 15ms ALLOW 회귀 시험이 통과했다. 필터 수정 직후에는 새 vxcan 재실행 대기 상태였으며, 아래에 실제 재실행 결과를 기록한다.

필터 수정 후 전체 ECU/IDPS pytest는 142개 및 subtest 14개 통과, root 전용 CAN 주기 시험 1개 미실행이다. 별도 코드 검토에서 CAN 모듈 자동 로딩 이전의 `/proc` 접근 가능성을 지적해 socket 생성 뒤 수신 목록을 읽도록 보완했다.


### 수정 후 실제 vxcan 재확인: 4/4 통과

로컬 실행 `20261130-151354_idps_can_f2fdd401`, 코드 `06875c799328f06139f1defb632a41c145d90e41`, Linux `7.0.0-43-generic` / x86_64 / 4 logical CPU. 기본 observe·enforce·worker_failed와 receive_backlog **4개 모두 통과**했다. manifest의 source 16개를 기록 commit·현재 소스와 대조했고 binary 8개도 현재 빌드 hash와 일치했다.

| 항목 | 관측 | 차단 | worker 실패 |
| --- | --- | --- | --- |
| Gateway 처리 frame | 80 | 80 | 80 |
| 추가 차단 | 0 | 10 | 0 |
| 판정 우회 | 0 | 0 | 40 |
| timestamp 오류 | 0 | 0 | 0 |
| 기존 counter 손실 / 입력 거부 | 0 / 0 | 0 / 0 | 0 / 0 |
| worker 관측 / 적용 ACK | 80 / 0 | 80 / 80 | 40 / 40 |

원본 관측을 송신 라벨·순번·CAN ID·payload·기존 검사 결과로 대조했고, 적용 ACK의 source timestamp·순번·payload·실제 action도 확인했다. 차단은 등록된 시험 RPM=7000 EngineStatus 10개에만 발생했다. worker 실패 후의 로그 송신 누락 40개·판정 우회 40개는 의도한 장애 결과이며, CAN 입력 손실로 해석하지 않는다.

receive_backlog는 실제 vxcan에서 EngineStatus 16개를 수신했다. 송신 라벨의 인접 간격은 10.084~11.307ms였고, peer의 15ms ALLOW 지연 / 20ms timeout 시험 입력을 적용했다. native 출력은 `ingress_age_ns=90898971 bypasses=0`, **54 checks, 0 failures**이며 native/probe stderr는 비어 있다. 즉 마지막 캐시 상태의 수신 나이 약 90.899ms가 보존되어 기존 50ms STALE 기준을 넘었고 ignition gate를 통과하지 못했다. 판정 timeout 우회에 의존해 시험을 통과한 것이 아니다.

이 성공으로 PR 댓글의 수신 큐 freshness 회귀를 실제 vxcan·production 수신 helper·validator·C IPC·cache ignition gate 범위에서 확인했다. 지연 peer는 시험용 응답기이고 full Gateway 정상 경로는 기본 3-case로 별도 확인했다. 이번 실행은 확장 장애 5회 반복·각 30분 정상 측정을 다시 수행하지 않았으며, 이전 `748dd44`의 21-case 증거와 구분한다. full 원격 BodyControl/LIN actuator·물리 CAN·kernel socket drop·OEM 시간 동기화·양산 적합성은 검증 범위가 아니다. 원본 결과는 계속 로컬 전용으로 보관한다.

### Issue #12: 늦은 응답 뒤 재연결 우회 기록 (2026-11-30)

worker는 같은 peer PID의 마지막 미확인 QUERY를 연결 종료 뒤에도 기억한다. 같은 PID의 재연결 첫 패킷이 동일 sequence·timestamp·CAN ID·DLC·8-byte payload·검증 상태·정의 hash·interface를 가진 `OBSERVATION(bypassed=1)`이고 실제 동작이 추가 차단이 아닌 경우에만 그 QUERY의 우회 결과로 기록한다. 원본 QUERY와 우회 결과는 observations에서 구분하며, 같은 우회 결과를 applications에 중복 기록하지 않는다. frame·후보 수를 두 번 세지 않으며 미확인은 해소한다. wire format과 추가 차단 정책은 유지한다. 그 외 중복·변경된 frame·재연결 APPLIED는 기존 단조 검사에 따라 거부한다. 첫 재연결이 빈 연결 또는 잘못된 packet으로 끝나면 복구 기회를 소비하고 미확인 기록을 유지한다. 후속 PID로 바뀌거나 결과 없이 종료하면 미확인은 그대로 남긴다.

실제 C client와 C worker 사이에서 첫 reply의 send만 시험 전용 LD_PRELOAD fixture로 지연시켰다. client의 명시적 20ms timeout→같은 frame 우회 보고→다음 frame 판정을 확인한다. 회귀 명령: `python3 -m pytest -q IDPS/tests/test_idps_reconnect.py IDPS/tests/test_idps_process.py IDPS/tests/test_idps_client_faults.py`. 이는 로컬 IPC 장애 회귀이며 물리 CAN·전체 차량 예방·WCET 검증이 아니다. 근거는 누적 R155 §7.3.7(c)의 분석 데이터 보전 취지와 project.md §10.1의 후보·적용·오류 우회 구분이다.
