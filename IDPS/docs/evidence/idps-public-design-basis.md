# IDPS 공개 근거와 Gateway 적용 경계

조사 기준일: 2026-11-26 (Asia/Seoul). 2026-11-28 반영: 아래는 구현 전 조사한 공개 설계 근거이며, 이후 C worker/Gateway 연결과 실제 vxcan 세 시험 결과는 [Gateway IDPS 구현 기록](gateway-idps.md)에 정리했다. [독립 C 파일 IDS](native-c-ids.md)의 데이터셋 평가와 SIL 예방 시험을 구분한다. 실차 검증 완료를 의미하지 않는다.

## 공개 자료에서 확인한 내용

| 근거 | 확인한 내용 | 이 프로젝트에 참고할 부분 |
| --- | --- | --- |
| [AutoCrypt IDS 국문 제품 설명](https://www.autocrypt.co.kr/autocrypt-ids/)의 SYSTEM/N-IDPS | 등록된 위협 패턴에 대한 차단과, 탐지·보고·차단을 하는 직렬 모드 및 탐지·보고를 하는 병렬 모드를 설명한다. | 관측·정책 판단·실제 거부 결과를 구분하고, 관측만 하는 검증 단계와 예방 적용 단계를 비교한다. 제품 모드의 내부 실행 구조까지 같다고 주장하지 않는다. |
| 같은 국문 자료의 FEATURE | N-IDPS/H-IDS의 탐지, IdsM의 SEv 정제, IdsR의 QSEv 전달, Policy Manager의 정책·시뮬레이션 역할을 구분한다. | 네트워크 frame 차단과 보고할 이벤트의 정제를 별도 책임으로 둔다. 보고 이벤트 수를 줄인 것을 CAN 공격 차단으로 세지 않는다. |
| [AutoCrypt IDS 영문 제품 설명](https://autocrypt.io/products/ids/)의 Overview/Highlights | DBC 기반 정책 생성·시뮬레이션, ECU·버스별 적용, 자원 최적화, MCU/AP 및 AUTOSAR/legacy 환경 통합을 설명한다. 기본 차량 제어 유지도 설계 목표로 제시한다. | 실제 정의에 근거한 정책 identity, 적용 전 검증, CPU·메모리·지연 측정과 차량 기능 영향 시험을 둔다. 해당 제품의 사용 언어·IPC·알고리즘은 이 자료로 확정하지 않는다. |
| [AUTOSAR AP R25-11 IdsM](https://www.autosar.org/fileadmin/standards/R25-11/AP/AUTOSAR_AP_SWS_IntrusionDetectionSystemManager.pdf), Document 978, 2025-11-27, §7.4~7.9 | 이벤트 filter chain·qualification·전달과 보고 traffic 제한을 정의한다. | SEv/QSEv 처리 취지를 참고하되 `ara::idsm` 구현·표준 적합성을 주장하지 않는다. IdsM의 이벤트 threshold를 CAN 차단 threshold로 옮기지 않는다. |

공식 제품 설명은 기능과 설계 목표의 공개 근거다. 실제 OEM 배포 구성, 비공개 소스 코드나 모든 차량 상태의 검증 결과를 제공하는 자료로 취급하지 않는다. 연결된 Notion [IDS / IPDS 분석 보고서](https://app.notion.com/p/4143c28c0c7a80cab085f0c9b0e6c06c)는 기존 조사 맥락으로 확인했으며 기술 판정은 위 1차 자료와 현재 코드로 대조했다.

## 사용자가 선택한 구조와 실차 관점의 해석

| 선택 | 지원 가능한 해석 | 아직 확정하거나 주장할 수 없는 내용 |
| --- | --- | --- |
| 기존 ECU Gateway 직접 연결 | 전달·상태 반영 경계에서 예방을 적용하는 구조를 검증한다. | 한 CAN 버스의 모든 수신 ECU를 보호하거나 원래 전송을 제거한다는 주장은 성립하지 않는다. |
| IDPS 오류 시 전달 유지 | 이번에 추가하는 예방 기능을 우회하고 기존 codec·권한·상태 검증을 계속한다. | 모든 ECU·기능에 fail-open이 적합하다는 OEM/안전 요구는 확보하지 않았다. 아우토크립토의 내부 고장 정책으로 확인된 값도 아니다. |
| 별도 C 판정 프로세스 | Linux SIL에서 판정 프로세스의 종료·정지·오류를 Gateway와 분리해 시험한다. | MCU/RTOS 배포까지 같은 프로세스 구조라는 뜻이 아니다. 같은 UID·root·kernel·공유 자원 장애에 대한 완전한 격리는 아니다. |
| 응답 제한시간 초과 시 우회 | 제한시간·late response·소켓 오류를 Gateway가 제어하고 통신 지연을 측정한다. | timeout의 숫자는 공개 제품 자료·규정에 없다. 기존 전체 경로 p99 50ms를 IPC 예산으로 그대로 쓰지 않는다. |
| 대시보드는 다른 담당자가 제작 | 기존 이벤트와 실제 예방 결과를 연결할 근거를 제공한다. | 모니터링 화면에 차량 제어권이나 정책 변경권을 새로 부여하지 않는다. |

이 해석은 공개 자료에 근거한 프로젝트 설계 판단이다. 제품의 비공개 구현을 재현했다고 표현하지 않는다.

## 첫 Gateway 연동에서 필요한 정책 구분

AutoHack은 현대차 C/P/B 버스 데이터다. 현재 Gateway는 `config/signals/can.yaml`의 자체 SIL PDU를 해석한다. 학습 정상에서 관측한 목록은 완전한 OEM 허용 목록이 아니며, AutoHack 정책을 SIL에 이식하지 않는다. AutoHack 파일 평가와 실제 SIL 예방의 입력·정답·정책·지표를 구분한다.

기존 `project.md`의 3배 초과는 **SIL 프로젝트 탐지 선택값**이다. 공개 자료에서 확인한 AutoCrypt 차단 기준이나 실차 OEM 값이 아니다. 이를 자동 차단하는 제안과 오류 뒤 수동 재시작을 고정하는 제안은 채택하지 않았다. 구현은 기본 차단 규칙을 자동 생성하지 않고 명시적인 SIL 시험용 등록 패턴 정책만 추가 판정한다. 실행자는 timeout·정책 hash·복구 방식을 지정한다.

현재 cache의 마지막 정상값을 갱신하지 않으면 freshness가 떨어진다. `gateway_main.cpp`의 `ignition_ok()`도 같은 cache를 사용하므로 `0x100` 차단은 정상 Window 명령 거부로 이어질 수 있다. 이 영향은 단순한 이벤트 표시 문제가 아니므로 차단·복구 시험과 사용자 결정에 포함한다. 오래된 상태를 정상 최신값으로 표시해 영향을 숨기지 않는다.

CAN payload 이상을 탐지 프로세스 장애로 처리하면 공격 frame 하나로 예방 우회를 유발할 수 있다. 탐지 대상인 malformed CAN frame과 내부 IPC 손상·실행 오류를 구분해야 한다. 알려진 주기 ID의 어떤 frame을 rate에 포함할지도 정책으로 명시하고 시험한다.

## 검증과 보관

- 후보 탐지, 실제 추가 차단, Gateway 반영, timeout/오류 우회와 정상 통신 손실을 별도로 측정한다.
- worker의 차단 후보 기록만으로 Gateway의 실제 차단 성공을 판정하지 않는다. 같은 관측 순번·정책 identity로 실제 적용 결과를 연결한다.
- 동일한 입력·구성에서 관측 모드와 예방 모드를 비교하고, BodyControl·freshness·counter 추적·장애 중 전달·복구를 확인한다.
- CPU·메모리·IPC 대기·CAN 수집 손실·기록 손실을 측정한다. 파일 처리 성능을 실시간 CAN 성능으로 대체하지 않는다.
- 물리 CAN 송신을 하지 않는다. 가상 CAN 시험의 namespace·종류·소유 marker·현재 run ID·한도는 `project.md` §11.3을 따른다. 기존 setup의 marker 미생성 차이는 후속 구현에서 명시적으로 해소해야 한다.
- 지정 R155 원문과 Amendment 1~3의 누적 §7.3.3/7.3.4/7.3.6/7.3.7 및 지정 ISO/SAE 21434 기반 테스트 매뉴얼을 위험·시험·증거 추적 근거로 사용한다. R156 §7.2.1.1은 업데이트 보호의 별도 범위다. 어느 자료도 이 프로젝트의 차단 배수·IPC timeout을 정한 것으로 표현하지 않는다.
- 원본 데이터·raw log·실행 산출물은 로컬 결과 폴더에 보관하고 Git에 올리지 않는다.

현재 구현 기준은 `project.md` §10.1과 [Gateway IDPS 구현 기록](gateway-idps.md)이다. 로컬 과거 설계안의 미채택 제안을 현재 정책으로 간주하지 않는다. 미확정 OEM 배포값이나 추가 예방 범위는 `project.md` §2.1에 따라 별도 확인한다.
