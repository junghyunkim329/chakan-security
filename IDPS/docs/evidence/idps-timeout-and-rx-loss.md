# IDPS 응답 대기시간과 커널 수신 손실 (#13)

2026-11-30 사용자 확정: enforce의 실행별 timeout은 양수 1~20,000µs를 허용하고 기본값을 두지 않는다. 20ms는 기존 SIL 장애·장시간·backlog 시험 설정을 유지하면서 과도한 대기를 거부하기 위한 프로젝트 상한이다. OEM budget, 안전 시간 또는 실제 복귀 시간의 보장은 아니다. 기존 전체 경로 p99 50ms를 IPC 예산으로 전용하지 않는다. 더 짧은 값은 여전히 실행자가 명시할 수 있다.

`CANIDPS_MAX_TIMEOUT_US`를 C client와 Gateway CLI에서 공통 사용한다. 0·음수·상한 초과·overflow를 거부하며 관측 모드는 timeout을 받지 않는다. 가상 CAN runner도 같은 입력 범위를 검사한다. 수신 스레드는 동기 판정 구조를 유지하므로 지속적으로 느린 정상 응답에 따른 backlog는 이 상한만으로 방지되지 않는다. 기존 커널 수신 timestamp에 따른 freshness·BodyControl 검증을 유지한다.

## 수신 손실의 의미

`CanReceive`가 socket 생성 직후 설정된 `SO_TIMESTAMPNS_NEW`와 `SO_RXQ_OVFL`을 함께 사용한다. recvmsg ancillary 버퍼는 두 control message를 모두 수용하고, drop은 timestamp 처리와 독립적으로 읽는다. Linux의 32-bit 누적 snapshot을 delta로 합산하여 같은 snapshot을 여러 번 더하지 않으며 32-bit wrap 한 번을 처리한다. snapshot 사이에 2^32 이상 손실이 생기는 경우까지 보장하지 않는다.

Gateway report는 `kernel_rx_drops`(마지막 전달 패킷들에서 관측한 누적 커널 수신 손실), `rx_metadata_errors`(잘린 ancillary 또는 잘못된 drop metadata), `kernel_rx_drops_tail_unknown: true`를 기록한다. 기존 `lost_frames`는 PDU counter 기반 손실, `idps.queue_drops`는 worker 관측 전송 손실이므로 서로 대체하거나 합쳐 해석하지 않는다. ancillary가 잘리면 수신 timestamp를 유효한 값으로 사용하지 않는다.

[Linux socket(7)](https://man7.org/linux/man-pages/man7/socket.7.html)의 SO_RXQ_OVFL은 수신 skb에 붙는 누적 counter이다. 마지막으로 전달된 패킷 뒤의 손실은 새 패킷이 전달되기 전까지 나타나지 않을 수 있다. 따라서 snapshot 0은 종료 순간까지 완전한 CAN 수신 무손실의 증거가 아니다. 물리 CAN arbitration/controller 손실도 이 수치로 측정하지 않는다.

## 검증

- C API/CLI/runner의 0·음수·20,000·20,001·uint64 경계와 timeout 필수 입력을 검증한다.
- 실제 C client를 멈춘 peer에 연결하고 작은 UDP 수신 queue에 Classical CAN byte를 넣어 overflow를 유도했다. 203개 중 수신 11개·kernel drop 192개, query 실측 20.951ms였다. 추가 marker 두 개로 같은 누적 snapshot이 중복 집계되지 않고 timestamp도 잘리지 않는지 확인했다. UDP는 socket ancillary 처리 회귀이며 실제 CAN 송신 시험과 구분한다.
- 사용자 root 실행 `20261130-203935_idps_can_22833acd`는 실제 소유 vxcan·production Gateway에서 20/20 case를 통과했다. worker 정지·재연결·observer 포화를 각각 5회, 기존 backlog/freshness와 BodyControl native 경계를 확인했다. 정지 case의 query 실측 최대는 20.274~20.468ms이며 해당 Gateway snapshot drop과 metadata 오류는 모두 0이었다. 정상 30분과 원격 BodyControl→LIN 전체 경로는 이번 실행에 포함하지 않았다.
- 실행 당시 source 16개·binary 8개 hash가 manifest와 모두 일치함을 `issue13-identity-audit.json`으로 확인했다. 이 실행 뒤 #12의 unread reply 연결 종료 분류, 첫 재연결 실패 처리와 우회 중복 기록 방지 보정을 추가했으며 이 경계는 별도 실제 IPC 회귀로 검증했다. 해당 CAN 실행이 그 후속 변경까지 실행한 것으로 주장하지 않는다.
- 사용자 터미널 CTest 19/19와 전체 ECU/IDPS pytest를 확인했다. 실행 산출물은 로컬 결과 폴더에 보관한다.

재현:

```sh
cmake -S . -B build -DSIL_REQUIRE_RUNTIME_DEPS=ON
cmake --build build
cmake -S IDPS -B IDPS/build
cmake --build IDPS/build
python3 -m pytest -q ECU/tests/tools/test_receive_overflow.py ECU/tests/tools/test_idps_timeout.py IDPS/tests/test_idps_client_faults.py
sudo bash ECU/scripts/run/idps-can-test.sh --decision-timeout-us 20000 --extended
```

근거: project.md §10.1의 별도 판정 프로세스·실패 시 추가 판정 우회, §2.1의 사용자 결정, 누적 R155 §7.3.3·§7.3.4·§7.3.6·§7.3.7과 Annex 5 M13의 가용성·시험·분석 취지, 지정 KISA 2025-12-31 매뉴얼 §3-1~3-2. R155 base 2021-03-04와 amendments 1(2022-11-25), 2(2024-03-04), 3(2025-03-12)는 누적으로 읽었다. R156 base 2021-03-04 §7.2.1.1은 업데이트 진위성·무결성으로 이 IPC 수치의 근거가 아니다. 규정은 이 timeout 값이나 필드 이름을 지정하지 않는다.
