# Adaptive Vehicle Cybersecurity SIL

[English](#english) · [한국어](#한국어)

## English

Thank you for visiting this project. **Adaptive Vehicle Cybersecurity SIL** is a software-in-the-loop environment for learning and experimenting with automotive communication and cybersecurity on a single Ubuntu virtual machine. It uses freely available software and draws on AUTOSAR Adaptive architectural concepts to explore how vehicle ECUs, a gateway, and central applications interact.

The project brings together simulated engine, brake, and steering ECUs, CAN communication through Linux SocketCAN, a software LIN body domain, and SOME/IP services using vSomeIP. It also includes DoIP/UDS diagnostics and process lifecycle management, allowing communication, fault handling, and recovery to be studied together.

For cybersecurity experiments, the repository provides a standalone C11 file-based intrusion detection system (IDS) and a separate C worker connected to the gateway for intrusion detection and prevention (IDPS) experiments. AutoHack is the primary dataset for file-based IDS development and evaluation; the live gateway path uses separately defined, registered test patterns. A read-only dashboard helps users inspect observations, detection events, and gateway decisions.

The aim is to make vehicle software interactions and security decisions easier to understand through reproducible experiments and documented evidence. This is an educational SIL project; its results are limited to the tested software environment and do not establish AUTOSAR compliance, production readiness, functional safety, or real-vehicle performance.

For further details, please see:

- [Project specification](project.en.md) — architecture, scope, and design decisions (English; [Korean original](project.md)).
- [IDS/IDPS guide](IDPS/README.md) — implementation, datasets, and usage (Korean).
- [Dashboard guide](dashboard/README.md) — monitoring and visualization (Korean).

## 한국어

프로젝트를 찾아주셔서 감사합니다. **Adaptive Vehicle Cybersecurity SIL**은 한 대의 Ubuntu 가상 머신에서 차량 통신과 사이버보안을 학습하고 실험할 수 있도록 구성한 소프트웨어 기반 시험 환경입니다. 무료로 이용할 수 있는 소프트웨어와 AUTOSAR Adaptive의 구조적 개념을 참고하여, 차량 ECU와 게이트웨이, 중앙 애플리케이션이 상호작용하는 과정을 살펴보고자 합니다.

엔진·제동·조향 ECU 시뮬레이션, Linux SocketCAN 기반 CAN 통신, 소프트웨어 LIN 차체 도메인, vSomeIP 기반 SOME/IP 서비스를 함께 구성했습니다. 여기에 DoIP/UDS 진단과 프로세스 수명주기 관리를 포함하여 통신뿐 아니라 장애 처리와 복구 과정도 함께 실험할 수 있도록 했습니다.

사이버보안 실험을 위해 독립 C11 파일 기반 침입 탐지 시스템(IDS)과 게이트웨이에 연결되는 별도 C 판정 프로세스 기반 침입 탐지·예방(IDPS) 실험 기능을 제공합니다. 파일 IDS는 AutoHack을 주 데이터셋으로 개발·평가하며, 실시간 게이트웨이 경로에는 별도로 정의한 등록 시험 패턴을 사용합니다. 읽기 전용 대시보드에서는 관측 기록과 탐지 이벤트, 게이트웨이의 처리 결과를 확인할 수 있습니다.

이 프로젝트는 재현 가능한 실험과 검증 근거를 통해 차량 소프트웨어의 동작과 보안 판단 과정을 이해하는 것을 목표로 합니다. 교육용 SIL이므로 결과의 적용 범위는 시험한 소프트웨어 환경에 한정되며, AUTOSAR 적합성이나 양산 적용성, 기능안전, 실차 성능을 입증하는 것은 아닙니다.

자세한 내용은 아래 문서를 참고해 주시기 바랍니다.

- [프로젝트 기준서](project.md) — 아키텍처, 적용 범위 및 설계 결정
- [IDS/IDPS 안내](IDPS/README.md) — 구현 내용, 데이터셋 및 사용 방법
- [대시보드 안내](dashboard/README.md) — 모니터링 및 시각화
