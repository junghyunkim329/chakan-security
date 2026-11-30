# Phase 7 공격 시나리오 계획 (공격 시나리오 담당)

## 1. 목적

정상 주행 트래픽에 제한된 공격을 섞어 넣고, IDS 규칙이 공격마다 기대한 이벤트를 1초 안에 기록하는지 확인한다. 이 문서는 어떤 공격 기법을 테스트할지 미리 정해서, IDS 규칙 담당이 공격별 탐지 규칙과 기대 이벤트를 맞춰 작성할 수 있게 하기 위한 것이다.

근거: project.md §11.2 IDS 규칙, §11.3 공격 도구 제한, §12 TARA 공격 경로, §15 완료 기준.

## 2. 공통 실행 조건

공격 도구는 project.md §11.3의 제한을 그대로 따른다.

- 대상: 프로젝트가 만든 가상 CAN(vcan/vxcan)만 사용한다. 물리 CAN 인터페이스는 거부한다.
- 한도: 최대 1000 frame/s, 최대 10초, 최대 10,000 frame. Ctrl+C나 timeout이 걸리면 즉시 멈춘다.
- 실행 전 확인: namespace, 인터페이스 종류, 프로젝트 소유 marker를 확인한다.
- 반복: 공격마다 seed를 고정해 5회 실행한다. 정상 시나리오는 30분 동안 1회 실행한다.
- 기록: 결과 폴더에 manifest.json, labels.jsonl(공격 시작·종료 시각과 종류 = 정답), ids-events.jsonl, summary.md를 남긴다.
- 합격 기준: 정상 트래픽에서 오탐 0건, 공격마다 기대 이벤트 발생, 공격 시작 후 1초 안에 탐지.

## 3. 테스트할 공격 기법

### A. CAN 공격 (차량 CAN 영역에 frame 주입)

| 번호 | 공격 기법 | 방법 | 기대 IDS 이벤트 |
|---|---|---|---|
| A1 | Flooding (DoS) | 정상 ID(예: 0x100) 또는 우선순위가 높은 ID를 정해진 한도 안에서 빠르게 반복 전송 | 1초 동안 ID별 예상 횟수의 3배 초과 |
| A2 | Unauthorized ID | 정의에 없는 CAN ID(예: 0x123, 0x7FF) 전송 | 등록되지 않은 CAN ID |
| A3 | Fuzzing (DLC/reserved 변조) | 정상 ID에 DLC를 바꾸거나 reserved bit를 채워 전송 | DLC 또는 reserved 불일치 |
| A4 | Out-of-range spoofing | CRC와 counter는 맞추고 신호 값만 범위 밖으로 전송(예: rpm 9000, speed 300 km/h) | 신호 범위 초과 |
| A5 | CRC 변조 | 정상 frame에서 CRC byte만 틀리게 바꿔 전송 | CRC 오류 |
| A6 | Counter 변조 | alive counter를 중복, 역행, 큰 폭 점프로 바꿔 전송 | alive counter 중복·역행·점프 |
| A7 | Replay | 정상 trace를 녹화해 두었다가 그대로 다시 재생 | counter 중복·역행, 주기 대비 횟수 초과 |
| A8 | Suspension (메시지 중단) | 대상 ECU 송신을 멈추게 한 상태에서 비교 | 3주기 이상 메시지 누락 |

### B. 진단 공격 (DoIP/UDS)

| 번호 | 공격 기법 | 방법 | 기대 IDS 이벤트 |
|---|---|---|---|
| B1 | 진단 요청 flooding | 초당 20회를 넘는 UDS 요청을 2초 넘게 계속 전송 | 진단 요청 과다 |
| B2 | 세션/리셋 남용 | 인증 없이 Extended 세션 전환, ECU Reset, DTC 삭제를 반복 요청 | 거부 응답(NRC) 반복과 진단 남용 |
| B3 | SecurityAccess brute force | 틀린 key로 SecurityAccess를 반복 시도 | 60초 안에 SecurityAccess 실패 5회 |

### C. SOME/IP 공격 (Ethernet 영역)

| 번호 | 공격 기법 | 방법 | 기대 IDS 이벤트 |
|---|---|---|---|
| C1 | Unknown service/method | 정의에 없는 service ID 또는 method ID로 요청 | 알 수 없는 SOME/IP service/method |
| C2 | Malformed payload | payload 길이나 protocol/interface version을 틀리게 전송 | SOME/IP 길이 또는 version 불일치 |
| C3 | Service Discovery flooding | SD 메시지를 짧은 간격으로 과다 전송 | Service Discovery 과다 전송 |

### D. LIN 공격 (차체 도메인)

| 번호 | 공격 기법 | 방법 | 기대 IDS 이벤트 |
|---|---|---|---|
| D1 | LIN 응답 누락 | Slave가 응답하지 않도록 만들기(mute) | LIN 응답 연속 3회 누락 |
| D2 | LIN 응답 변조 | protected ID 또는 checksum을 틀리게 응답(corrupt) | LIN PID, checksum 위반 |

## 4. 우선순위

1차로 반드시 할 것은 project.md §11.3에 직접 적힌 시나리오다.

- A1 Flooding, A2 Unauthorized ID, A4 Out-of-range spoofing, A5·A6 CRC·counter 변조, A7 Replay
- B2 세션/리셋 남용, B3 SecurityAccess 반복 실패
- D1 LIN 응답 누락

2차로 시간이 남으면 할 것: A3 Fuzzing, A8 Suspension, B1 진단 flooding, C1~C3 SOME/IP 공격, D2 LIN 응답 변조.

## 5. CAN Dataset 활용 계획

팀 CAN Dataset 페이지의 후보 7개 가운데 우리 공격 시나리오에 맞는 것을 골라 역할을 나눈다.

### 5.1 데이터셋별 역할

| 우선 | 데이터셋 | 우리 프로젝트에서 쓰는 곳 | 이유 |
|---|---|---|---|
| 1 | AutoHack (2023년식 현대차, C-CAN·P-CAN·B-CAN) | 공격 분류 기준과 시나리오 설계의 주 참고 자료 | 최신 차량에서 여러 버스를 함께 수집했다. 진단(UDS) 공격과 replay도 들어 있어 우리 구조(파워트레인·섀시 CAN, 차체 LIN, 진단)와 가장 비슷하다. |
| 2 | HCRL Car-Hacking | A1·A3·A4의 기준 형태와 기존 논문 비교 | DoS, Fuzzy, RPM/기어 Spoofing이 우리 A1(Flooding), A3(Fuzzing), A4(범위 초과 위장)와 바로 대응된다. 많이 인용되어 결과를 설명하기 쉽다. |
| 3 | ROAD | 한계 분석 근거 | 실제 차량에서 공격 효과를 물리적으로 검증한 자료다. 정상 범위 안의 교묘한 위장처럼 우리 규칙 기반 IDS가 놓칠 수 있는 공격을 6절 한계 설명의 근거로 쓴다. |
| 참고 | CAN-MIRGU | 주행 중 공격 패턴 참고 | AutoHack과 성격이 비슷하다. 필요할 때만 본다. |
| 제외 | CICIoV2024, CANdid, comma2k19 | Phase 7에서는 쓰지 않음 | ML 실습, 신호 해석, 정상 패턴 학습용이다. 우리는 규칙 기반 IDS이고 정상 트래픽은 직접 생성한다. comma2k19는 약 100GB라 VM 용량에도 맞지 않는다. |

### 5.2 공격 시나리오와 데이터셋 대응

| 우리 공격 | 대응하는 데이터셋 공격 유형 | 참고 데이터셋 |
|---|---|---|
| A1 Flooding | DoS | HCRL, AutoHack |
| A3 Fuzzing | Fuzzy / Fuzzing | HCRL, AutoHack |
| A4 범위 초과 위장 | RPM/기어 Spoofing, Spoofing | HCRL, AutoHack |
| A7 Replay | Replay | AutoHack |
| B2·B3 진단 공격 | UDS Spoofing | AutoHack |
| A2, A5, A6, A8 | 데이터셋에 같은 유형 없음 | 우리 PDU 구조(CRC, counter, 주기)에 맞춰 직접 설계 |
| C(SOME/IP), D(LIN) | CAN 데이터셋 범위 밖 | 직접 설계 |

### 5.3 AutoHack 상세 (논문 확인)

출처: Song et al., "AutoHack: A Physically Verified Multi-Bus CAN Dataset for Intrusion Detection System Evaluation", USENIX VehicleSec 2026. 데이터는 Zenodo(doi:10.5281/zenodo.20321379)에서 CSV로 공개되어 있고 라이선스는 CC BY 4.0이다(출처 표기 필요).

- 수집: 2023년식 현대차를 대학 캠퍼스 내부 도로에서 실제로 주행하며 수집했다. Gateway 뒤에서 C-CAN(항상 수집), P-CAN(주행 중), B-CAN(주차 중)을 Kvaser 2채널 장비로 같은 시계 기준에 맞춰 기록했다.
- 6개 클래스: 정상(Normal)과 공격 5종이다.

| 클래스 | 논문 속 공격 방식 | 확인된 물리적 영향 | 우리 시나리오 |
|---|---|---|---|
| Normal | 정상 주행·주차 트래픽 | - | 정상 기준 트래픽 |
| DoS | 가장 높은 우선순위 ID(0x000)를 매우 짧은 간격으로 전송 | 경고등, 시스템 오류 알람 | A1 |
| Fuzzing | 0x000~0x7FF 전체 범위에서 무작위 ID·DLC·payload 전송. 진단 ID 영역도 포함 | 주행 중 차량 정지, 긴급호출 자동 연결 | A3 (A2도 일부 해당) |
| Spoofing | 실제로 쓰는 ID에 정상처럼 보이는 메시지를 짧게 몰아서 전송 | 계기판 경고, "Check System" 메시지 | A4 |
| Replay | 미리 녹화한 정상 데이터를 원래 시간 간격 그대로 다시 전송 | 방향지시등, 창문 제어 간섭 | A7 |
| UDS Spoofing | 정비 장비의 정상 진단 순서를 흉내 내 진단 세션 강제 진입 | 레이더·카메라·조향 보조 기능 제한 | B2, B3 |

- 규모: 학습용 약 692만 frame(공격 약 33만), 시험용 약 271만 frame(공격 약 15만)이다.

### 5.4 AutoHack에서 얻은 설계 시사점

- Replay가 원래 시간 간격을 그대로 지키면, 횟수나 주기만 보는 규칙으로는 잡기 어렵다. 우리 PDU에는 alive counter가 있으므로, A7은 counter 중복·역행 규칙으로 잡는 것을 주 목표로 둔다.
- 진단(UDS) 트래픽은 정비 중에 정상적으로도 생기는 불규칙한 트래픽이다. 그래서 진단 요청이 있다는 것만으로 경보를 내면 오탐이 된다. 정상 기준 트래픽에 정상 진단 세션도 넣고, 실패 반복과 과다 요청만 경보로 본다.
- AutoHack의 Spoofing은 정상처럼 보이는 값을 쓴다. 이는 6절의 한계(범위 안 위장은 확정 불가)와 같은 문제다. 우리는 범위 초과(A4)만 확정 탐지 대상으로 둔다.
- 대회 참가 모델의 최고 점수도 F1 66%였다. 실제 차량 데이터에서는 탐지가 어렵다는 근거로 보고서에 인용할 수 있다.

### 5.5 사용 원칙

- 데이터셋 frame을 우리 SIL에 그대로 주입하지 않는다. 데이터셋의 CAN ID와 신호는 실제 현대차 것이고 우리 ID 체계(0x100, 0x110, 0x180, 0x200)와 다르기 때문이다.
- 데이터셋에서는 공격 패턴만 가져온다. 예를 들어 주입 빈도, 지속 시간, 값을 바꾸는 방식이다. 이 패턴을 우리 신호 정의(config/signals/can.yaml)에 맞게 다시 만든다.
- 공격 이름은 데이터셋 분류와 맞춘다(DoS, Fuzzy, Spoofing, Replay). 그래야 보고서에서 다른 연구와 비교할 수 있다.
- 데이터셋 원본은 용량이 크므로 Git에 올리지 않는다. 출처와 라이선스(CC BY 4.0이면 출처 표기 필요)는 보고서에 적는다.
- 데이터셋 탐지율과 우리 SIL 탐지율은 직접 비교하지 않는다. 데이터셋은 실차 트래픽이고, 우리는 합성 트래픽이기 때문이다.

## 6. 한계 (결과에 함께 적을 것)

- 범위 안의 값으로 위장하면(예: 실제 60 km/h인데 80 km/h로 보내기) 현재 규칙으로는 확정할 수 없다. payload에 비밀키 기반 인증(MAC)이 없기 때문이다.
- CRC와 counter는 공격자가 다시 계산할 수 있다. 그래서 CRC와 counter를 맞춘 정교한 replay나 spoofing은 탐지하지 못할 수 있다.
- 모든 결과는 가상 환경(SIL)에서 잰 값이다. 실제 차량의 탐지율로 일반화하지 않는다.

## 7. IDS 담당과 맞출 것

- 각 공격의 기대 이벤트 이름(rule ID)을 위 표 기준으로 합의한다.
- 임계값(3배, 3주기, 초당 20회, 60초에 5회 등)은 config/security-policy.yaml 한 곳에서 관리한다.
- labels.jsonl의 attack type 이름을 위 번호(A1~D2)로 통일해 결과 집계를 쉽게 한다.
