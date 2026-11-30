# Adaptive Vehicle Cybersecurity SIL

[한국어 원문](project.md) · English

Document baseline date: 2026-11-30

Design reference: AUTOSAR Adaptive Platform R25-11

Execution environment: Ubuntu 26.04.1 LTS virtual machine

Document status: agreed baseline for implementation and all subsequent work

This is the English translation of the Korean [project specification](project.md), based on Git commit `9761cbf`. Section numbering, project decisions, historical records, and verification boundaries follow the source. The Korean document remains the implementation source of truth. Historical proposals and implementation paths are retained as recorded; later dated decisions describe subsequent changes.

## 1. Project definition

This project is an isolated Software-in-the-Loop (SIL) environment that reproduces vehicle domain ECUs, a central gateway, Adaptive applications, CAN/LIN/SOME-IP communication, UDS/DoIP diagnostics, intrusion detection, and log analysis using free software and a single Ubuntu virtual machine.

Its goal is to experience the following software structures and workflows as closely as practical, rather than replicate a real vehicle's electrical and mechanical behavior:

- A distributed architecture with multiple ECUs running as independent processes.
- Lower-level vehicle networks comprising CAN and LIN.
- An Ethernet/SOME-IP central computing node.
- A vehicle gateway between CAN/LIN and Ethernet.
- Service discovery, state management, diagnostics, logging, and fault recovery.
- IDS verification using a normal-driving baseline and bounded attack experiments.
- Traceability between requirements, implementation, test results, and the scope of claims.

The precise description of this project is **“a free, isolated Linux vehicle cybersecurity SIL inspired by the AUTOSAR Adaptive architecture.”**

Do not describe it as:

- Fully compliant with AUTOSAR Adaptive.
- Officially certified by AUTOSAR.
- Ready for production vehicles.
- Having completed real-vehicle control validation.
- Having completed functional-safety or real-time validation.
- Demonstrating physical CAN bus performance through vcan results.

## 2. Design evidence and classification of values

Classify every requirement and numerical value into one of the following five categories.

| Category | Meaning | Documentation treatment |
| --- | --- | --- |
| Standards evidence | Structures or behavior confirmed in official AUTOSAR or Linux documentation | Record source links and the applicable scope. |
| Public implementation evidence | Features actually provided by public implementations such as vSomeIP or DLT | Record the version used and verification results. |
| Project choice | IDs, periods, or thresholds chosen by this project to build the free SIL | State that these are not manufacturer requirements. |
| Measurement result | A value obtained by testing on the same VM and configuration | Record the date, version, load, samples, and command. |
| Unavailable information | Information not supplied, such as manufacturer DBCs, ECU specifications, or safety goals | Leave it unconfirmed rather than infer it. |

No manufacturer- or model-specific DBC, timing requirements, security keys, diagnostic data, or functional-safety analysis has been supplied. The CAN IDs, signal layouts, periods, diagnostic addresses, IDS thresholds, and acceptance times below are therefore **project-selected values** and must not be presented as real-vehicle manufacturer requirements.

Here, “free” means no additional software-license or vehicle-communication-hardware purchase cost, assuming an existing PC and virtualization environment. It does not mean that the PC, electricity, internet connection, or storage costs nothing.

Before changing the architecture, protocol, or acceptance criteria, update this document's baseline date and relevant section, and record the reason, supporting sources, affected configuration, and tests to rerun. Do not change implementation first or restore material from `tmp/legacy/` without evidence. Treat physical CAN/LIN or HIL as a separate extension beyond this free SIL.

### 2.1 Decision principle: prioritize realistic vehicle behavior

For architecture, protocols, roles and trust boundaries, IDs and addresses, ports, permissions, limits, data formats, error handling, acceptance criteria, and testing, **prioritize the most vehicle-like choice that this SIL can support with evidence.** Ease of implementation or passing tests must not take precedence over realistic vehicle structure, role separation, security boundaries, or protocol behavior.

For unspecified values or behavior, consult evidence in this order:

1. Regulations and standards applicable to the project.
2. Official explanations and public material from standards bodies or institutions.
3. Official public automotive implementations and well-established vehicle architectures.
4. Actual vehicle ECU roles, communication paths, and trust boundaries.
5. Project-selected values consistent with the above.

This principle applies to current and future design, implementation, configuration, tests, code reviews, documentation, evidence collection, and completion claims. Record each choice's evidence category, source, rationale, and SIL claim boundary here. If the free SIL cannot reproduce the real architecture directly, choose the closest supportable alternative and state its differences, reasons, effects, and unverifiable aspects rather than assume equivalence.

Stop work dependent on a decision and obtain user confirmation if:

- More than one realistic vehicle architecture or behavior remains after applying the evidence.
- An OEM-specific value or nonpublic requirement is needed and public evidence cannot resolve it.
- The choice materially affects architecture, protocol behavior, IDs, addresses, ports, security boundaries, permissions, limits, formats, acceptance criteria, test evidence, or claims.
- User instructions, required regulations/standards, this document, implementation, or test evidence conflict.

When requesting confirmation, state the unresolved item, why it matters now, affected work, realistic options, and recommendation. Do not silently invent temporary values, OEM requirements, or development-convenience defaults. Continue only independent work.

#### 2.1.1 Prioritize real data when building the IDS (confirmed by the user on 2026-11-24)

**Build the IDS on real data and confirmed vehicle behavior. If confirmed facts in real data conflict with existing assumptions or project choices here, prioritize the data and update this document.** The user has already decided this precedence; do not request approval for the same precedence again.

- AutoHack is the primary dataset; HCRL is for comparison. Confirm original data and label meanings per dataset, vehicle, bus, and driving session. Derive ID, DLC, and timing characteristics from that vehicle's normal data; do not copy values from another vehicle or the existing SIL.
- Separate observed normal characteristics from detection-threshold choices. Preserve measurements, formulas, normal intervals used, sources, and hashes. Do not inflate performance by tuning values to attacks or final evaluation results. An observed normal list is not a complete OEM allowlist.
- Do not assume corruption, label inconsistencies, or capture gaps represent actual vehicle behavior. Record data-quality issues and interpretation evidence. Do not implement guessed checks when signal layouts, physical ranges, checksums, or counters are undefined; state the supported scope.
- SIL IDs, formats, timing, and values in §5, §9, and §11.2, and acceptance criteria in §15, are not external dataset specifications. Test against observable attacks and available ground truth. Do not count inapplicable conditions as passed.
- If data conflicts with assumptions, link the evidence, reason, affected IDS configuration, and revalidation items here and in `IDPS/docs/evidence/`. OEM-specific values or multiple substantive choices unresolved by original-data analysis still require §2.1 confirmation.

This decision applies to IDS data interpretation, rules, and verification evidence. High original-data rates do not automatically authorize changing virtual CAN transmission limits. Physical CAN prohibitions, isolation, and transmission limits in §11.3, and future IDPS permission decisions, remain in force. Direct file analysis is distinct from CAN transmission.

### 2.2 Reference vehicle and scope (confirmed by the user on 2026-11-23)

Build the vehicle domain ECUs **with reference to public CAN information for gasoline Toyota RAV4 models from 2019–2021.** This family permits comparison with public communication implementations and signal definitions while retaining internal-combustion roles such as engine, braking, steering, and transmission. Hybrid and Prime are excluded.

The project comprises **“a vehicle domain referencing public CAN information for the gasoline RAV4, plus a project-specific Adaptive/Gateway layer.”** The goals remain a free Linux SIL, learning the AUTOSAR Adaptive structure, CAN/LIN/Ethernet integration, and subsequent IDPS verification.

- Public implementation evidence: start with `TOYOTA_RAV4_TSS2` in the [commaai/opendbc Toyota vehicle definitions](https://github.com/commaai/opendbc/blob/master/opendbc/car/toyota/values.py) and [Toyota communication implementation](https://github.com/commaai/opendbc/tree/master/opendbc/car/toyota). This community implementation is not a complete Toyota OEM specification or DBC.
- Application: incorporate CAN IDs, signal layouts, units, counters/checksums, and transmit/receive behavior confirmed for the gasoline configuration, with sources. Pin the public commit, files, model years, market, configuration, and validation evidence before use; link them to requirements, code, and tests.
- Unconfirmed information: public CAN information alone does not establish complete body/LIN specifications, internal ECU permission policies, keys, or OEM diagnostic, timing, or safety requirements. Obtain a §2.1 decision before applying model-year, market, trim, or ECU/firmware differences that affect implementation.
- Project-specific layer: classify Adaptive applications, SOME/IP services, gateway translation, LIN simulation, and DoIP diagnostics as educational project designs until their use in that RAV4 is independently confirmed. Do not claim that the entire network or security architecture matches the RAV4.
- Relationship to implementation: this records the reference-vehicle choice for later work, not completion of a RAV4 migration of CAN definitions, configuration, or code. Existing IDs, layouts, periods, addresses, ports, permissions, security controls, and acceptance criteria in §5–§11 remain project choices until their evidence is checked and the baseline updated. Current BodyControl UID, vSomeIP credentials, and IPsec are not claimed as actual RAV4 controls.
- Subsequent verification: after CAN-definition changes, revalidate codecs, counters/checksums, input validation, ECU periods, gateway payloads/SOME-IP integration, diagnostics, and affected LIN scenarios and IDS fixtures. Distinguish external vehicle-dataset IDS evaluation from SIL results. Compare before/after IDPS using the same configuration, scenarios, and observation points.

## 3. Execution environment

### 3.1 Virtual machine

- Ubuntu 26.04.1 LTS, 64-bit.
- 4 vCPU.
- 8GB RAM.
- 60GB virtual disk.
- External networking only for package installation and updates.
- Vehicle networking isolated inside Linux network namespaces.
- Host/VM shared folders only for source transfer, not vehicle communication.

Resources exceed Ubuntu's official minimum to allow vSomeIP builds, multiple ECU processes, packet capture, DLT, SQLite, and the dashboard to run together. This is an operating baseline, not a performance guarantee.

### 3.2 Languages and build

- Adaptive applications and gateway: C++20.
- CAN ECU control cores and PDU codec: C11.
- IDS executable: C11. Under the user's 2026-11-25 decision, a standalone C process handles policy loading, file input, detection, and buffered event recording without Python. Python is limited to normal-profile generation and post-run evaluation/analysis. Python detection/FFI implementations remain comparison references outside the runtime path. On 2026-11-28, a separate C worker was connected after SocketCAN reception in the existing C++ gateway; three vxcan integration tests passed for observation, additional test-pattern rejection, and worker-crash bypass. SocketCAN input and dashboard integration for the file IDS itself remain subsequent work.
- Test scenarios, attack tools, result analysis, and dashboard API: Python 3.
- Build: CMake.
- C/C++ unit tests: CTest.
- Python tests: pytest.
- Static analysis: available free options among compiler warnings, clang-tidy, and cppcheck.

C++20 follows the compiler requirement of the current public vSomeIP repository. Lower-level ECUs use C11 with small state machines and separate codecs to practice MCU-style code organization. Linux processes and PC compilers do not reproduce actual MCU memory, interrupts, or RTOS tasks.

## 4. E/E architecture

### 4.1 Logical nodes

`Adaptive Central Node`

- Execution Manager
- State Manager
- Vehicle State Consumer
- Diagnostic Client
- Security Event Manager
- DLT Client
- Dashboard API

`Vehicle Gateway`

- SOME/IP Service Provider
- CAN Signal Gateway
- LIN Master and LIN Gateway
- DoIP Entity
- UDS Router
- PDU validation
- Network boundary policy

`CAN Domain`

- Engine ECU
- Brake ECU
- Steering ECU
- Transmission ECU

`LIN Body Domain`

- Door ECU
- Window ECU
- Interior Light ECU

### 4.2 Linux isolation

- `ns_ap`: Adaptive Central Node.
- `ns_gateway`: Vehicle Gateway.
- `ns_vehicle`: CAN ECU processes and vehicle-side CAN interface.

Connect `ns_ap` and `ns_gateway` with virtual Ethernet `veth`, and `ns_gateway` and `ns_vehicle` with a `vxcan` pair. AP applications must be unable to open the vehicle CAN interface directly; they must use the gateway.

Do not assume a separate observer can see all namespaces. The test runner starts bounded capture processes inside each target namespace using `ip netns exec` and writes to a shared results directory. Capture CAN in `ns_vehicle`, and SOME/IP/DoIP in `ns_gateway` and `ns_ap` separately.

This does not reproduce physical ECU separation. It isolates network devices, IP addresses, routes, ports, and firewalls by namespace so trust boundaries can be tested within one VM. Official Linux documentation describes network namespaces as isolating network devices and protocol stacks, with `veth` and `vxcan` available for cross-namespace connections.

## 5. CAN network

### 5.1 Design principles

- Classical CAN, 11-bit identifiers, payloads up to 8 bytes.
- Logical bitrate: 500kbit/s.
- Communication API: Linux SocketCAN.
- Interfaces: `vcan` and `vxcan`.
- Group related signals in one 8-byte PDU rather than assign an ID per signal.
- Include an alive counter, validity, and CRC in every cyclic PDU.
- Check CAN ID, DLC, counter, CRC, validity, and physical range before interpreting data.
- Use a monotonic clock for period measurements and timezone-qualified timestamps in user logs.

500kbit/s is a project value for calculations and configuration documentation. `vcan` does not implement physical bitrate or arbitration; do not claim physical bus-utilization measurements.

### 5.2 Common protection format

Use bytes 6 and 7 of each PDU as follows:

- Byte 6 upper 4 bits: alive counter, wrapping through `0~15`.
- Byte 6 bit 3: data valid.
- Byte 6 bit 2: degraded.
- Byte 6 bit 1: fault present.
- Byte 6 bit 0: reserved; transmit as `0`.
- Byte 7: CRC-8.

Project CRC-8 profile:

- Polynomial: `0x1D`.
- Initial value: `0xFF`.
- Final XOR: `0xFF`.
- Input: the CAN ID as 2-byte big-endian followed by payload bytes 0–6.

This **profile references AUTOSAR E2E concepts** for exercises in loss, duplication, reordering, and simple corruption. It does not claim AUTOSAR E2E Profile conformance. Such a claim would require full implementation and traceability of the selected profile's data ID, counter, CRC, state machine, and test requirements.

### 5.3 PDU specification

| CAN ID | PDU | Period | Main data | DLC |
| --- | --- | --- | --- | --- |
| `0x100` | `PT_EngineStatus` | 10ms | RPM, throttle, coolant, engine state | 8 |
| `0x110` | `PT_VehicleDynamics` | 20ms | speed, longitudinal acceleration, direction | 8 |
| `0x180` | `CH_BrakeStatus` | 10ms | pressure, pedal, brake switch, ABS state | 8 |
| `0x200` | `CH_SteeringStatus` | 10ms | angle, angle rate, assist torque, EPS state | 8 |
| `0x280` | `PT_TransmissionStatus` | 20ms | actual gear, selected range, shaft speed, state | 8 |
| `0x600` | `GW_NetworkHealth` | 100ms | domain validity, error counters, gateway state | 8 |

#### `0x100 PT_EngineStatus`

- Bytes 0–1: RPM, uint16 big-endian, 1rpm/bit, 0–8000rpm.
- Byte 2: throttle, uint8, 0.5%/bit, 0–100%.
- Bytes 3–4: coolant, int16 big-endian, 0.1°C/bit, -40.0–150.0°C.
- Byte 5: ignition, running, degraded, fault bitfield.
- Byte 6: alive counter and validity.
- Byte 7: CRC-8.

#### `0x110 PT_VehicleDynamics`

- Bytes 0–1: speed, uint16 big-endian, 0.01km/h/bit, 0–250.00km/h.
- Bytes 2–3: longitudinal acceleration, int16 big-endian, 0.01m/s²/bit.
- Byte 4: direction, `0=standstill`, `1=forward`, `2=reverse`.
- Byte 5: signal state and reserved bits.
- Byte 6: alive counter and validity.
- Byte 7: CRC-8.

#### `0x180 CH_BrakeStatus`

- Bytes 0–1: requested pressure, uint16 big-endian, 0.1bar/bit, 0–200.0bar.
- Byte 2: pedal position, uint8, 0.5%/bit, 0–100%.
- Byte 3: brake switch, ABS active, degraded, and fault bitfield.
- Bytes 4–5: reserved; transmit as `0x00`.
- Byte 6: alive counter and validity.
- Byte 7: CRC-8.

#### `0x200 CH_SteeringStatus`

- Bytes 0–1: steering angle, int16 big-endian, 0.1°/bit, -780.0–780.0°.
- Bytes 2–3: steering angle rate, int16 big-endian, 0.1°/s/bit.
- Byte 4: assist torque, int8, 0.1Nm/bit.
- Byte 5: EPS active, degraded, and fault bitfield.
- Byte 6: alive counter and validity.
- Byte 7: CRC-8.

#### `0x280 PT_TransmissionStatus`

- Byte 0: actual gear, int8, `1=R`, `0=N`, `1~8=forward gear`.
- Byte 1: selected range, `0=P`, `1=R`, `2=N`, `3=D`.
- Bytes 2–3: input shaft speed, uint16 big-endian, 1rpm/bit.
- Bytes 4–5: transmission state and reserved.
- Byte 6: alive counter and validity.
- Byte 7: CRC-8.

These IDs, signal ranges, and periods were not taken from a public manufacturer DBC. They are project choices for handling different control periods, packed PDUs, alive counters, and CRCs. During implementation, move this table into one machine-readable signal definition shared by transmitters, gateway, IDS, and tests.

### 5.4 Freshness criteria

- Before the first message: `UNKNOWN`.
- No new message for 3 normal periods: `DEGRADED`.
- No new message for 5 normal periods: `STALE`.
- CRC error or counter regression: discard the current PDU.
- 3 consecutive errors: mark the corresponding ECU `DEGRADED`.
- The last valid value may remain visible, but must carry `stale=true`.

These multiples and counts are project policies for SIL tests, not manufacturer fault-tolerance timing requirements.

2026-11-30, PR #11 receive-queue-delay fix: freshness uses the kernel receive timestamp from `SO_TIMESTAMPNS_NEW`, not userspace dequeue time. Apply the gateway `recvmsg` path in observe, enforce, and IDPS-disabled modes while preserving the existing 3/5-period criteria and BodyControl conditions. Linux timestamps use realtime; conservatively convert them using the largest realtime/monotonic correlation offset observed around reception during the run. A backward clock step may overestimate age; never reduce a historical offset during the run to make old data appear fresh. Log missing, truncated, or future timestamps to stderr and exclude them from the cache. This receive-time validation is separate from bypassing additional IDPS decisions on failure. It uses the software receive time described in [official Linux timestamp documentation](https://docs.kernel.org/networking/timestamping.html); it guarantees neither physical CAN controller/hardware timestamps nor sending-ECU generation time. It cannot detect every clock discontinuity that occurs and reverses between samples. OEM synchronization and real-time guarantees are separate. Regression tests use 10ms input, 15ms ALLOW, and a 20ms decision limit to check that queued frames older than 50ms remain STALE and cannot pass the ignition gate.

The actual vxcan rerun of `5b388f3` that day (`20261130-150815_idps_can_d5ab2d0e`) passed the 3 basic cases but timed out on the backlog case, so the overall run failed. `CAN_ERR_FLAG` in the test receive filter selected the kernel error subscription list instead of normal data. The filter was corrected to the official Linux SFF combination (EFF/RTR/SFF mask), and a real kernel-subscription regression under ordinary permissions was added. Gateway/C IDPS runtime and freshness criteria remain unchanged; do not report backlog success before actual revalidation. Evidence, failure records, and rerun commands are in `IDPS/docs/evidence/gateway-idps.md`.

After the filter fix, vxcan rerun `20261130-151354_idps_can_f2fdd401` at `06875c7` passed observation, enforcement, worker failure, and receive-queue backlog: 4/4. Each basic case handled 80 frames with zero timestamp errors, existing counter losses, or input rejections; it confirmed 10 additional registered-pattern rejections and 40 decision bypasses after worker failure. With 16 EngineStatus frames and 15ms ALLOW / 20ms timeout, the backlog case confirmed STALE and ignition rejection at a cache receive age of 90.899ms, zero bypasses, and 54/54 native checks. Hashes for 16 source files and 8 binaries, and basic raw observations/application ACKs, were cross-checked. This verifies receive helpers, validator, C IPC, and cache ignition gate regressions; it is not full remote BodyControl/LIN or physical CAN validation, nor a repeat of both 30-minute performance runs after the change.

### 5.5 Phase 2 detailed decisions (proposed 2026-11-02; team confirmation required)

The following fills gaps in §5.2–§5.4. All are project choices; `config/signals/can.yaml` is the single source.

| Item | Decision | Rationale |
| --- | --- | --- |
| `0x110` transmitting ECU | Brake (ABS/ESC); retain `PT_VehicleDynamics` | In vehicles, ABS/ESC derives vehicle speed from wheel speeds; longitudinal acceleration comes from the ESC sensor. |
| Status bitfield positions | Bits 0–1 function-specific, bit 2 degraded, bit 3 fault, bits 4–7 reserved. Byte 5 for `0x100`/`0x110`/`0x200`, byte 3 for `0x180` | The baseline names fields only; use a common pattern across PDUs. |
| Byte 6 degraded/fault | OR summary of functional bits | Defines their relationship to the §5.2 common format. |
| Previously unspecified ranges | Longitudinal acceleration ±15.00m/s², steering rate ±2000.0°/s, assist torque ±12.0Nm, direction 0–2 | Passenger-car/steering-sensor scale, within integer representation. |
| Reserved | Unused signal bits in bytes 0–5, plus byte 6 bit 0; transmit 0, reject received 1 | §5.2 and §11.2 reserved mismatch. |
| CRC reflection | None; CRC-8/SAE-J1850 check `0x4B` | §5.2 polynomial, initial value, and final XOR match SAE J1850. |
| Receive-check order | ID → DLC → CRC → reserved → counter → valid → range | Check CRC before counter so corruption cannot alter counter state. |
| Counter decision | Delta 1 normal; 2–3 accepted with loss recorded; 0 duplicate rejected; 4–15 jump/regression rejected, then resynchronize | Threshold for §11.2 abnormal jumps. |
| Transmit-period acceptance | 1000 consecutive intervals per PDU: mean within ±1%, 99% within ±2ms, none above twice the period, all frames pass validation | Project acceptance criteria on an unloaded VM. |
| Normal scenario | Deterministic 30-second loop: stopped → accelerate 0–60km/h → cruise → brake → stopped | Reproducible baseline, not a vehicle-dynamics model. |

Deferred: §5.3 encodes reverse for `0x280` actual gear as `1`, the same as first gear. Add Transmission ECU and the `0x280` definition after team confirmation (proposal: `-1=R`). `0x600` is gateway-transmitted and to be defined in Phase 3.

Implementation: `tools/sil_can/` (YAML interpretation and Python reference codec), `tools/codegen/gen_can_signals.py` (C table generation), `src/common/` (CRC, codec, scenario, cyclic transmission), `src/ecu/{engine,brake,steering}/`; tests in `tests/unit/` (CTest/pytest) and `tests/integration/test_ecu_period.py` (`scripts/run/ecu-period-test.sh`, requires root).

## 6. LIN Body Domain

### 6.1 Structure

The gateway's LIN Master process owns the schedule table. Door, Window, and Interior Light are independent Slave processes. Slaves respond only in slots requested by the Master and cannot seize the bus arbitrarily.

### 6.2 Frames and schedule

| LIN ID | Frame | Publisher | Period |
| --- | --- | --- | --- |
| `0x10` | `Body_DoorStatus` | Door ECU | 100ms |
| `0x11` | `Body_WindowCommand` | Gateway Master | 50ms |
| `0x12` | `Body_WindowStatus` | Window ECU | 50ms |
| `0x13` | `Body_LightCommand` | Gateway Master | 100ms |
| `0x14` | `Body_LightStatus` | Interior Light ECU | 100ms |

- Logical bitrate: 19.2kbit/s.
- Master schedule tick: 10ms.
- Validate protected identifier parity.
- Apply enhanced checksums to unconditional frames.
- Declare communication failure after 3 consecutive missed responses.
- Sleep after 5 seconds without commands or state changes.
- Resume the schedule on a Master wakeup event.

The LIN broker handles the protected identifier and checksum outside each payload. Frame payloads are fixed as follows.

For frame-ID bits `ID0~ID5`, protected identifier parity is `P0 = ID0 XOR ID1 XOR ID2 XOR ID4` and `P1 = NOT(ID1 XOR ID3 XOR ID4 XOR ID5)`. The enhanced checksum is the inverse of the 8-bit carry-around sum of the protected identifier and data bytes. Add classic checksums for currently unused diagnostic frames `0x3C/0x3D` only after separate approval of UDS-on-LIN scope.

- `0x10 Body_DoorStatus`, DLC 2: byte 0 bits 0–3 FL/FR/RL/RR door open; byte 1 bit 0 central lock, bit 1 child lock, bit 7 valid; all others 0.
- `0x11 Body_WindowCommand`, DLC 2: byte 0 target position `0~100`, with `0=fully closed`, `100=fully open`; byte 1 bit 0 execute, bit 1 cancel; all others 0.
- `0x12 Body_WindowStatus`, DLC 3: byte 0 actual position `0~100`; byte 1 `0=stopped`, `1=opening`, `2=closing`; byte 2 bit 0 obstruction injection, bit 1 fault, bit 7 valid.
- `0x13 Body_LightCommand`, DLC 2: byte 0 target brightness `0~100`; byte 1 bit 0 fade enable; all others 0.
- `0x14 Body_LightStatus`, DLC 2: byte 0 actual brightness `0~100`; byte 1 bit 0 active, bit 1 fault, bit 7 valid.

The 100ms major schedule repeats the following 10ms slots.

| Offset | Frame |
| --- | --- |
| 0ms | `0x11 Body_WindowCommand` |
| 10ms | `0x12 Body_WindowStatus` |
| 20ms | `0x13 Body_LightCommand` |
| 30ms | `0x14 Body_LightStatus` |
| 40ms | `0x10 Body_DoorStatus` |
| 50ms | `0x11 Body_WindowCommand` |
| 60ms | `0x12 Body_WindowStatus` |
| 70ms | idle/reserved |
| 80ms | idle/reserved |
| 90ms | idle/network management |

`config/lin/network.yaml` is the single LIN definition source, containing IDs, publishers, subscribers, DLCs, signal bit positions, checksum modes, schedules, and timeouts. LIN Master, Slaves, gateway, and fixtures use the same file.

### 6.3 Slave state and recovery

- Initial state: all doors closed, central lock on, window 0, interior light 0, all signals valid.
- Window ECU: update the target for each valid execute command; move at most 5% per 50ms response period.
- Cancel or obstruction injection: stop immediately and hold position; obstruction sets the fault bit.
- Interior Light ECU: apply the target immediately with fade off; with fade on, change at most 10% per 100ms.
- Door ECU: the scenario changes door/lock inputs; the Slave reports status in its next slot.
- 3 consecutive missed responses: the gateway marks that Slave degraded.
- 3 consecutive checksum-valid responses after fault removal: restore normal.
- Stop the cyclic schedule while asleep; after Master wakeup, restart at 0ms of the next major cycle.

These movement rates, initial values, and recovery counts are project values for repeatable UI/state-transition tests, not actual window-motor, anti-pinch, or body-controller calibration.

AUTOSAR LIN Driver and LIN Interface belong to the Classic Platform. Do not describe the LIN Slaves as connected directly to Adaptive applications. The gateway connects the Classic-style CAN/LIN domain with the Adaptive Ethernet domain.

The Linux-process LIN broker logically reproduces headers, protected IDs, publishers, responses, checksums, scheduling, sleep/wakeup, and timeouts. It cannot reproduce UART break, sync-field waveforms, dominant/recessive voltage, oscillator error, actual baud rate, or EMC.

## 7. Ethernet and SOME/IP

### 7.1 Network

- `ns_gateway`: `10.10.0.1/24`.
- `ns_ap`: `10.10.0.10/24`.
- SOME/IP Service Discovery: UDP `30490`.
- SOME/IP-SD multicast: `224.244.224.245`.
- Cyclic offer delay: 1000ms.
- Service TTL: 3 seconds.
- Initial delay: a deterministic seeded value between 10–100ms.
- Repetition: 3 times, base delay 200ms.
- Default firewall policy: deny.
- Allowed traffic: only the specified SOME/IP, DoIP, DLT, and management loopback traffic.

Although no physical Ethernet hardware is used, `veth` supports exercises in IP addressing, UDP/TCP, multicast, discovery, port filtering, and failures. Virtual Ethernet is essential: removing Ethernet would remove the central-node experience through SOME/IP and DoIP from the Adaptive architecture.

### 7.2 VehicleState service

- Service ID: `0x1000`.
- Instance ID: `0x0001`.
- Major version: `1`.
- Minor version: `0`.
- Method `0x0001`: `GetSnapshot`.
- Event `0x8001`: `VehicleStateChanged`.
- Event Group: `0x0001`.
- Event period: 20ms.
- UDP event port: `30501`.
- TCP method port: `30502`.

Events carry the latest gateway-validated vehicle state, validity/freshness per signal, source timestamp, and event sequence. Consumers must not use invalid or stale values as valid control inputs.

`VehicleStateChanged` and the `GetSnapshot` response share a 28-byte payload in network byte order.

| Offset | Type | Field | Scale |
| --- | --- | --- | --- |
| 0 | uint32 | event sequence | 1 |
| 4 | uint64 | Gateway monotonic timestamp | microsecond |
| 12 | uint16 | RPM | 1rpm/bit |
| 14 | uint16 | vehicle speed | 0.01km/h/bit |
| 16 | uint8 | throttle | 0.5%/bit |
| 17 | int16 | coolant | 0.1°C/bit |
| 19 | uint16 | brake pressure | 0.1bar/bit |
| 21 | uint8 | ABS state | 0/1 |
| 22 | uint16 | validity bitmap | one bit per signal |
| 24 | uint16 | freshness bitmap | one bit per signal |
| 26 | uint8 | Gateway state | 0=Startup, 1=Running, 2=Degraded, 3=Shutdown |
| 27 | uint8 | reserved | transmit as 0 |

`GetSnapshot` requires an empty request payload; reject nonempty requests. If the response is not 28 bytes or its reserved byte is nonzero, the consumer must not update state and must record a security event.

### 7.3 BodyControl service

- Service ID: `0x1100`.
- Instance ID: `0x0001`.
- Method `0x0001`: `SetWindowPosition`.
- Method `0x0002`: `SetInteriorLight`.
- Event `0x8001`: `BodyStatusChanged`.
- Event Group: `0x0001`.
- UDP event port: `30511`.
- TCP method port: `30512`.

Convert a method request into a LIN command only after it passes requester authorization, range, vehicle-state, and rate-limit checks below. Service IDs, method IDs, and ports are project choices.

Do not authorize BodyControl requesters using the SOME/IP client ID. It serves only request/response routing and correlation, not application identity. Apply every layer below in the practice configuration:

- Run the client under deployment-specified dedicated non-root `BODY_CONTROL_UID` and `BODY_CONTROL_GID`, removing all supplementary groups. These must differ from the workspace UID/GID of other AP processes. Numeric IDs are OEM/target deployment inputs, so no repository defaults are provided. Operational convenience change on 2026-11-23: setup automatically looks up the UID and primary GID of the user-designated `vehicle-body-control` account for this deployment. Stop if it is absent; never create it automatically. An explicit UID/GID pair retains precedence; reject partial pairs. LIN tests use setup's recorded principal unless explicitly supplied values differ, in which case they stop. Retain trust boundaries, ports, and addresses; revalidate lookup, absent accounts, partial/explicit inputs, and existing tests.
- Do not expose the developer's home to the dedicated principal. The scenario runner installs only the client and workspace-local shared libraries under root-owned `/run/chakan-security/body-runtime` to model a deployment-image boundary.
- Enable UNIX-credential checks and routing credentials in vSomeIP local security; restrict UNIX-domain socket (UDS) permissions to `0600`. Generate credential-bound configuration under root-owned `/run/chakan-security/vsomeip` at runtime so other AP processes cannot use the routing manager as a proxy.
- `ns_ap` nftables allows TCP/30512 transmission only from sockets owned by the dedicated UID and bound to the required XFRM policy. Outer ESP lacks a socket UID after XFRM transformation, so separately allow ESP only for the fixed AP→Gateway address pair.
- Protect TCP/30512 with an XFRM/IPsec transport policy between `ns_ap` and `ns_gateway`. Gateway nftables allows outer ESP for the fixed AP→Gateway pair and requests that passed the required inbound policy. Allow response ESP only for the fixed Gateway→AP pair.
- The gateway rejects method requests received over UDP/30511 and handles only reliable TCP requests. It then checks payload, range, vehicle state, rate limit, and LIN state, without using `req->get_client()` for authorization.

Generate a random IPsec AEAD key at each setup, use it transiently only in setup process arguments and the two namespaces' kernel state, and never save it in files or results. This SIL choice verifies protected inter-ECU transport and principal separation; it does not implement OEM PKI, long-term provisioning/rotation, AUTOSAR IAM, or a production key lifecycle. Compromise of the dedicated UID/GID, root/CAP_NET_ADMIN, gateway namespace, or direct access to LIN wiring is outside this requester threat model. Evidence comes from impersonation/M9/M10 in cumulative R155 Annex 5, SOME/IP's routing-identifier role, and Adaptive IAM's separation of caller identity and policy.

2026-11-23, Issue #1 verification: `docs/results/20261123-181657_lin/summary.md` and `verdict.json` report 38/38 passed. Requests using the dedicated UID with both the original and alternate client IDs succeeded; another UID's attempt to start a routing manager was blocked by lock permissions. ESP was observed on veth; plaintext TCP/30512 was not. The connection fault caused by a missing outbound ESP allowance was resolved in this run. Actual proxy mode and direct sockets bypassing vSomeIP remain additional test work.

2026-11-23, Issue #8 test enhancement: replace lock-error-based decisions with AP UID firewall traces/counters for direct TCP sockets and `connect()` permission errors against a running routing UDS in actual Proxy mode. Test gateway rejection of unprotected TCP/30512 and UDP/30511 methods separately through test-only root L2 injection in isolated `ns_ap/veth_ap`. This injection does not represent an untrusted non-root principal's permissions or attack success. Keep actual firewall/XFRM policies unchanged; create and remove only observation nftrace tables and proxy configuration, and include policy equality and cleanup in the verdict. Check ESP for valid requests both before and after intentional plaintext injection. Procedures and verdict criteria are in `ECU/docs/evidence/issue-8-boundary-regression.md`. The first root run, `docs/results/20261123-235144_lin/`, failed at 40/43. Two proxy denials were confirmed, but the tool's mistaken JSON parsing of XFRM text prevented completing direct-socket/gateway verdicts and restoration checks. After fixing the tool, the user's root rerun `docs/results/20261123-235545_lin/` **passed 44/44**, with 10 detailed probe/restoration reports and actual traces and before/after policies checked. Also passed 18 unit tests and 16 CTests. This satisfies Issue #8 SIL test-enhancement completion, not real-vehicle security validation.

`BodyStatusChanged` is a 20-byte network-order payload: `sequence(uint32)`, `timestamp_us(uint64)`, `door_bits(uint8)`, `window_position(uint8, 0~100)`, `light_state(uint8, 0/1)`, `status_flags(uint8)`, `freshness(uint8)`, `reserved(3-byte, 0)`.

`SetWindowPosition` takes a 1-byte target `0~100`; `SetInteriorLight` takes 1 byte `0/1`. The 1-byte response is `0=accepted`, `1=invalid argument`, `2=state rejected`, or `3=LIN timeout`. Out-of-range or incorrectly sized payloads must not generate LIN commands.

### 7.4 Implementation scope

Use vSomeIP for SOME/IP messages, Service Discovery, request/response, and events. Generate C++ types and provider/consumer wrappers from project interface definitions, or validate them at build time.

`config/services/*.yaml` is the single service-definition source. Build tools generate C++20 serializers/deserializers and golden-byte fixtures. This YAML and generator are project-specific, not ARXML or an AUTOSAR code generator.

Do not call this an `ara::com` implementation: it does not use the full AUTOSAR ARXML model, official generator, Manifest schema, or commercial Adaptive Runtime. Do not extend AUTOSAR-conformance claims beyond the functions actually verified with public components.

### 7.5 Phase 3 detailed decisions (proposed 2026-11-08; team confirmation required)

| Item | Decision | Rationale |
| --- | --- | --- |
| vSomeIP | 3.7.6 (commit `4187431d`, 2026-09-17); exclude 3.8.0, released only 5 days earlier | §11.1 version pinning; latest 3.7 patch. |
| Boost | Ubuntu amd64 packages 1.90.0-6ubuntu1. Pre-pin package name, version, architecture, filename, size, and SHA-256 in `ECU/config/dependencies/boost-debs.manifest`. Download via APT in isolated staging; validate the complete file set, digests, and Debian metadata; extract only listed files into a new root and atomically replace via Linux renameat2. Verify every build, without bypassing checks because an existing root is present | Use only approved build inputs without changing server packages. |
| Installation | `third_party/vsomeip`, inside the workspace, no root required; `scripts/setup/build-vsomeip.sh` | Same reason. |
| Current phase scope | VehicleState (0x1000) only; BodyControl (0x1100) with LIN in Phase 6 | BodyControl needs the LIN Master. |
| Receive validation | Reuse the Phase 2 codec in gateway `CanInputValidator`; first reject 29-bit IDs, RTR, and error frames as `ERR_FRAME_FORMAT` | §5.1 Classical 11-bit only. |
| Validity/freshness bitmap | Bit 0 RPM, 1 speed, 2 throttle, 3 coolant, 4 brake pressure, 5 ABS; others 0 | §7.2 specifies only one bit per signal. |
| Validity bit | At least one value received, fewer than 3 consecutive PDU errors, and last valid frame's fault bit = 0 | §5.4 three consecutive errors. |
| Freshness bit | 1 only for `FRESH` (less than 3 periods since last valid reception); 0 for UNKNOWN/DEGRADED/STALE | One-bit representation of §5.4 3/5-period criteria. |
| Error handling | Rejected frames do not replace the last valid value; 3 consecutive errors degrade the PDU; 1 valid frame recovers it | §5.4. |
| Gateway state | `Startup` until every PDU is received validly at least once; `Degraded` if any is not FRESH or has ≥ 3 consecutive errors; otherwise `Running`; `Shutdown` on exit | §8.1 states. |
| Payload timestamp | Time the gateway `read()` the most recent valid frame among PDUs used in the payload (CLOCK_MONOTONIC, µs) | §7.2 source timestamp. |
| Latency measurement | AP event-receive time minus payload timestamp; same VM shares monotonic time. Measures reception rather than publication, stricter than §15.2 | §15.2 p99 50ms. |
| Runtime account | Phase 3 gateway, VehicleState consumer, and ECUs use the non-root workspace owner; BodyControl uses §7.3's dedicated deployment UID/GID | §11.1 non-root execution and requester separation. |
| vSomeIP local socket | Different `network` names per namespace: `vsomeip-sil-gateway`, `vsomeip-sil-ap` | Namespaces share `/tmp`; avoid routing-manager collisions. |
| SD initial delay | Configure only the 10–100ms range; vSomeIP chooses randomly and cannot fix its seed | §7.1 deterministic seed is unavailable in vSomeIP configuration; document this limitation. |
| Malformed requests | Reject nonempty `GetSnapshot` requests with `E_MALFORMED_MESSAGE` and record a security event | §7.2. |

Known limitation: in-range forged frames with correctly recalculated CRC/counter pass the gateway (`test_forged_frame_is_accepted_known_limit`). Message authenticity verification at R155 Annex 5 M10 / AUTOSAR SecOC level is not implemented.

2026-11-23, Issue #7 supply-chain control change: place implementation in `ECU/scripts/setup/`, retaining root-level build commands as compatibility entry points. Trust the reviewed Git manifest and host APT archive keyring, along with the build user and host. Do not reuse existing `third_party/debs` or extracted roots as trusted inputs. On verification failure, stop the build and preserve the existing root. Archive-header timestamps persist, so rebuild vSomeIP with `--clean-first` every time to prevent stale-object reuse, prioritizing input traceability over incremental speed. This project choice approximates **production build and supply-chain controls for vehicle software**; it does not model APT running on the ECU.

Evidence: cumulative designated R155 base plus Amendments 1–3, 5.1.1(a), 7.2.2.5, and 7.3.2 on supply-chain information verification, supplier dependencies, and supplier risk management; KISA's ISO/SAE 21434-based manual (2025-12-31), §3-3-2 p.22 on open-source provenance/signature checks. It corresponds to [AGL's](https://docs.automotivelinux.org/en/master/04_Developer_Guides/02_AGL_Platform_Development/01_AGL_Yocto_Layers/01_Overview/) Yocto/OpenEmbedded architecture and [Yocto's](https://docs.yoctoproject.org/dev-manual/new-recipe.html#fetching-code) advance recipe checksums and isolated WORKDIR. Regulations do not prescribe a particular SHA-256 manifest or staging implementation. Add a project-approved byte list above [APT](https://manpages.ubuntu.com/manpages/noble/man8/apt-secure.8.html) archive authentication. Production internal artifact repositories, OEM approvals/key management, complete SBOMs, signed build provenance, and fully hermetic builds are outside this SIL verification scope. R156 7.2.1.1 protects authenticity/integrity of deployed updates as a separate downstream control. Detailed mappings are in `ECU/docs/evidence/boost-package-integrity.md`.

Implementation: `src/gateway/` (input validation, state cache, payload, `vehicle_gateway`), `src/adaptive/vehicle-state/` (`vehicle_state_consumer`), `config/services/vehicle_state.yaml`, `tools/codegen/gen_services.py`, `config/vsomeip/`; unit tests `tests/unit/test_{can_input_validator,vehicle_state_cache,vehicle_state_payload}.cpp`; integration `scripts/run/gateway-someip-test.sh`.

## 8. Adaptive execution and state management

### 8.1 Execution Manager

An educational Execution Manager reads a version-controlled manifest and:

- Checks executables and arguments.
- Checks each process's user and capabilities.
- Starts processes in dependency order and stops them in reverse order.
- Monitors heartbeats and process exits.
- Enforces restart budgets.
- Records state transitions and audit logs.

States are limited to:

- `Startup`
- `Running`
- `Degraded`
- `Shutdown`

Run processes independently with CPU and memory limits. Grant `CAP_NET_RAW` only to the minimum processes requiring CAN or packet capture.

The design references AUTOSAR Execution Management's responsibility for configured application lifecycles, dependency-ordered startup/shutdown, and state-management support. This educational supervisor does not fully implement AUTOSAR Manifests or Execution Management APIs.

### 8.2 Project timing targets

- Service discovery within 5 seconds of startup.
- Declare failure after three missing 500ms heartbeats: about 1.5 seconds.
- Attempt restart within 3 seconds if the budget remains.
- Stop automatic restarts and enter `Degraded` after 3 failures of the same process within 60 seconds.

These are project acceptance times for observing failures and automating VM tests, not vehicle-function FTTIs, OEM timing budgets, or ISO 26262 safety requirements. Do not apply them to real-time braking/steering control paths.

### 8.3 Phase 4 detailed decisions (proposed 2026-11-09; team confirmation required)

| Item | Decision | Rationale |
| --- | --- | --- |
| Manifest | `config/manifests/execution.json`; fill `${VAR}` at runtime using `--var`, shared by practice `hj_*` and formal `ns_*`. Validate names, absolute paths, arguments, limits, and CPU lists when loading | §8.1 and §11.1 schema validation; parse JSON using pinned header-only Boost.PropertyTree. |
| Managed processes | engine, brake, steering, gateway, consumer: 5 | Phase 2/3 processes. |
| Startup order | 3 CAN ECUs → gateway after all are ready → consumer after gateway is ready. Ready means first heartbeat received | §8.1 dependencies; meaningful gateway services require CAN input. |
| Shutdown order | Reverse startup, SIGTERM one at a time; SIGKILL if not stopped in 2 seconds | §8.1. |
| Heartbeat | Main loops send a UNIX datagram `HB1 <name> <seq>` every 500ms to the EM socket. Authenticate using kernel sender PID (SO_PASSCRED); ignore unmanaged PIDs/name mismatches and log security events | §8.2; trusting only names permits heartbeat impersonation. |
| Failure detection | Unexpected exit, 3 missed heartbeats (1.5 seconds), or no first heartbeat within 5 seconds of startup | §8.2. |
| Restart | 500ms after failure, only once the old process fully exits; stop automatic restarts after 3 failures in 60 seconds | §8.2 three-second retry and three failures per minute. |
| State transitions | `Startup` until all have reached Running at least once; `Running` when all run; `Degraded` if any is restarting or restart-disabled; `Shutdown` after a shutdown request | §8.1 four states. |
| Runtime permissions | Only EM runs as root for namespace entry and privilege dropping. Children use manifest setresuid/setresgid, no supplementary groups, zero capabilities, `no_new_privs`, and own process groups. Immediately verify uid, CapEff, CapPrm, NoNewPrivs, CPU, and netns from `/proc`; terminate mismatches | §8.1 checks and §11.1 non-root/minimal capabilities. |
| CAP_NET_RAW | Grant to no process; reject manifests specifying capabilities | CAN_RAW sockets work without it, verified as `nobody` in Phase 2 period tests. |
| Resource limits | `RLIMIT_AS`: ECU 64MB, gateway/consumer 1024MB; `RLIMIT_NOFILE`; core 0; CPU `sched_setaffinity`: ECU cpu1, gateway cpu2, consumer cpu3, cpu0 for system/SSH; nice | §8.1. Avoid cgroup quotas that change server settings; CPU affinity restricts available cores, not utilization. |
| Executable validation | Absolute path, regular executable file, no group/other write access, owner root or runtime user, no world-writable ancestors; arguments passed as an array to execve without a shell | §8.1. |
| Audit log | JSONL: timezone-qualified time, monotonic ns, type (start, ready, verify, exit, failure, restart_scheduled, budget_exhausted, stop, kill, state, security), process, PID, detail | §8.1 and §10 event fields. |

Limitations: no AUTOSAR Execution Management API, Function Groups, or State Management. Heartbeats show only that a main loop is progressing, not that functionality is correct. EM itself has no monitor; there is no vehicle watchdog hardware.

Implementation: `src/adaptive/execution-manager/` (`supervisor` decision logic, `manifest`, `execution_manager`), `src/common/heartbeat.c`; tests `tests/unit/test_supervisor.cpp`, `tests/unit/test_manifest.cpp`; scenarios `scripts/run/em-scenario-test.sh`.

## 9. Diagnostics

### 9.1 Path

`Adaptive Diagnostic Client → DoIP → Gateway → ISO-TP → UDS ECU Server`

- DoIP TCP/UDP port: `13400`.
- Tester logical address: `0x0E80`.
- Gateway logical address: `0x1000`.
- Engine logical address: `0x1001`.
- Brake logical address: `0x1002`.
- Engine ISO-TP request/response: `0x7E0` / `0x7E8`.
- Brake ISO-TP request/response: `0x7E1` / `0x7E9`.

Logical addresses and CAN IDs are project choices. Use Linux kernel ISO-TP sockets to test multi-frame paths with First Frame, Flow Control, and Consecutive Frames as well as Single Frames.

### 9.2 UDS services

- `0x10 DiagnosticSessionControl`: Default and Extended sessions.
- `0x11 ECUReset`: reset ECU-process internal state only.
- `0x14 ClearDiagnosticInformation`.
- `0x19 ReadDTCInformation`.
- `0x22 ReadDataByIdentifier`.
- `0x27 SecurityAccess`.
- `0x3E TesterPresent`.

Programming Session, download/upload, flash memory, and bootloader updates are excluded initially. Avoid implementing a mock update without signature verification, rollback, or power-loss recovery and presenting it as production update experience.

### 9.3 Project DIDs

- `0xF100`: Engine speed.
- `0xF101`: Vehicle speed.
- `0xF102`: Coolant temperature.
- `0xF110`: Brake pressure.
- `0xF111`: ABS state.
- `0xF180`: Software version.
- `0xF181`: ECU state.
- `0xF182`: Active fault bitmap.

These are internal project values, not OEM DIDs.

### 9.4 Authorization and timeouts

- Default Session: read-only state and DTC access.
- Extended Session: reset and DTC clear only after successful SecurityAccess.
- Return to Default Session after 5 seconds without TesterPresent.
- Delay 10 seconds after 3 SecurityAccess failures.
- Lock until ECU restart after 5 failures in the same execution cycle.

Educational SecurityAccess uses a 16-byte seed and an HMAC-SHA-256 response. Store practice keys outside source in a local secret file with `0600` permissions. ECU and key share a VM; this is not equivalent to an HSM, secure element, or OEM key provisioning.

### 9.5 Phase 5 detailed decisions (proposed 2026-11-10; team confirmation required)

`config/diagnostics/uds.yaml` is the single source shared by C (ECU), C++ (gateway), and Python (tester).

| Item | Decision | Rationale |
| --- | --- | --- |
| DoIP version | ISO 13400-2:2012, protocol `0x02`; also accept `0xFF` for vehicle-identification requests only | Widely used edition of the public standard. |
| Vehicle identification | VIN `SILTEST0000000001` (not a real VIN), EID/GID `02:00:00:00:10:00` (locally administered MAC format) | Previously unspecified; avoid confusion with real vehicles/manufacturers. |
| Routing activation | Only tester `0x0E80` and activation type `0x00`; otherwise reject and close. Diagnostic messages before activation receive NACK `0x02`, then close | ISO 13400-2, §9.1. |
| Connections | One tester connection; immediately close a second. Close after 2 seconds without activation or 5 minutes of inactivity | ISO 13400-2 T_TCP_Initial/General_Inactivity. |
| Gateway itself | `0x1000` only for vehicle identification; no gateway UDS; diagnostic messages receive NACK `0x03` | §9.1 does not define gateway UDS services. |
| Forwarding | Forward UDS via ISO-TP without interpreting it, then positive ACK; asynchronously forward ECU responses as received. Missing Flow Control causes NACK `0x06` | Requests without responses, such as TesterPresent `0x80`, must not block later requests. |
| ISO-TP | Kernel CAN_ISOTP socket, 8-byte padding `0xCC`; kernel defaults for BS/STmin/N_Bs | §9.1 kernel ISO-TP. |
| Per-ECU DIDs | Engine `F100 F102 F180 F181 F182`; Brake `F101 F110 F111 F180 F181 F182`; raw units match CAN signals | §9.3; Brake transmits vehicle speed (§5.5). |
| F181 / F182 | F181 = [session, security state: 0 locked, 1 unlocked, 2 delay, 3 lockout]; F182 = testFailed bitmap by DTC index | Formats for §9.3 ECU state/active fault bitmap. |
| DTCs | Engine `P0117` (0x011700), `P0335` (0x033500); Brake `C0035` (0x403500). ISO 15031-6/SAE J2012 common format; status bit 0 testFailed + bit 3 confirmed. Trigger only via test `--inject-dtc` | Previously unspecified; common rather than OEM-specific codes. |
| 0x19 | `0x01` count and `0x02` list only | §9.2 scope. |
| 0x14 | Whole group `FFFFFF` only | Per-group clearing is out of scope. |
| 0x11 | hardReset `0x01` only; reset session/security state, retain DTC memory and SecurityAccess failure counts/lockout | §9.2 internal-state reset; §9.4 restart means process restart. |
| 0x27 | Levels `0x01/0x02`; 32B response = HMAC-SHA-256(key, ECU logical address 2B ∥ seed 16B). Seed valid once; return zero seed when already unlocked | §9.4; binding the address prevents reusing one ECU's response on another. |
| Failure handling | Third failure: NRC `0x36` + 10-second delay; seed requests during delay receive `0x37`. Fifth failure: `0x36` + lockout until process restart | §9.4. |
| Session | Relock on every session transition; return to Default after S3 5 seconds without a request | ISO 14229-1, §9.4. |
| Timing | P2 50ms, P2* 5000ms (reported in responses), S3 5000ms | ISO 14229-2 defaults. |
| Key file | `~/.config/vehicle-sil/diag_key`, 32B; enable diagnostics only if owned by the runtime user with mode `0600` | §9.4. |
| Tester | Test Python tester `tools/diag/doip_tester.py` acts as Diagnostic Client in the AP namespace | §3.2 Python test tools; operational C++ client is out of scope. |

Limitations: the HMAC key is a file on the ECU process's VM, protected only by file permissions, without HSM. The gateway does not inspect UDS content; a diagnostic firewall is out of scope. DoIP does not use TLS (the ISO 13400-2:2019 secure connection).

## 10. Logging, storage, and dashboard

- C/C++ runtime logs: COVESA DLT.
- Security/diagnostic event storage: SQLite.
- Dashboard API: FastAPI.
- UI updates: choose WebSocket or Server-Sent Events during implementation.
- Packet evidence: `candump`, `tcpdump`, and Wireshark captures.

Every event includes:

- Timezone-qualified occurrence time.
- Monotonic observation time.
- Experiment ID.
- Source node and interface.
- Rule ID.
- Severity.
- CAN/LIN/SOME-IP/UDS identifiers.
- Observed value.
- Threshold and window.
- Processing outcome.

The dashboard is a monitoring path without vehicle-control authority. ECU/gateway communication must continue if it stops.

### 10.1 IDS dashboard integration and IDPS extension direction (specified by the user on 2026-11-24)

Build the IDS to allow later evolution into IDPS, and connect a dashboard to detection results. The confirmed scope at this point is the extension direction and dashboard-integration goal, not activation of prevention/blocking.

- Record detections as common events so storage, queries, and display trace the same decision evidence. Detection must not depend on the UI running.
- Follow §10's SQLite/FastAPI direction. Confirm WebSocket/SSE, API/event schemas, addresses, and ports before implementation, retaining monitoring permission boundaries.
- Make future prevention policies/outcomes linkable but distinguishable from detection facts. Separately decide placement, allowed actions, permissions, false-positive impact, failure behavior, release, and recovery under §2.1.
- Evidence: user goals, §2.2 before/after IDPS comparisons, §10 asynchronous monitoring boundaries, and cumulative R155 §7.3.6/7.3.7 on testing, detection, prevention, and forensic data. Regulations do not prescribe a module structure or dashboard. This records direction without changing code, configuration, or execution permissions.

Detailed criteria are in `IDPS/IDS_제작_기준.md` §6.1–§6.2. Later tests must check dashboard outages, reconnection, slow-consumer effects on detection and ECU/gateway traffic, and display/storage consistency. Compare IDPS using identical configuration, scenarios, and observation points; do not generalize results to real-vehicle prevention performance.

2026-11-26 follow-up decision: **another contributor will build the dashboard; this work proceeds as an IDPS extension directly connected to the existing ECU gateway. Preserve forwarding on IDPS errors, including gateway bypass when the separate C decision process exceeds its response timeout.** Bypassing additional prevention does not disable existing ID/DLC/CRC/reserved/counter/valid/range checks or BodyControl authorization/vehicle-state checks. Distinguish the `vehicle_gateway` cache-application boundary from the separate `doip_gateway` diagnostics path. Do not claim removal of frames already transmitted on the same CAN or whole-vehicle prevention.

This settles the connection target, failure direction, and process separation, not implementation completion or blocking activation. Initial blocking rules, rate aggregation, shared-cache/BodyControl impact, automatic/manual recovery, and IPC contracts still require detailed decisions. Do not invent IPC timeout/deployment defaults or repurpose the end-to-end p99 50ms as an IPC budget. Do not transplant AutoHack normal profiles as SIL PDU blocking policies. `IDPS/docs/evidence/idps-public-design-basis.md` distinguishes public automotive IDPS structures from unconfirmed OEM settings. Record approved additional policies here before testing C rules, IPC, gateway/cache, BodyControl, forwarding during failures, recovery, latency, and loss. Also track the current setup's failure to create the §11.3 ownership marker for resolution before IDPS tests.

2026-11-28 implementation instruction: proceed in order, document each stage's code checks, real-vehicle differences and reasons, and prioritize supportable vehicle structures. Start with an observation connection forwarding gateway validation results and raw CAN observations to a separate C process. Neither additional blocking above three times the rate nor mandatory manual restart is confirmed. The later blocking engine handles only explicit registered-pattern policies bound to SIL signal/diagnostic definition hashes; observation policies must not automatically generate blocking rules. Operators must specify policy hash, response timeout, and recovery mode for blocking experiments, without defaults. This SIL design references public N-IDPS registered patterns, pre-application verification, and minimizing vehicle-function impact; it is not OEM-approved policy. Distinguish candidates, actual application, missing records, and failure bypass, documenting evidence and vehicle differences under `IDPS/docs/evidence/`.

2026-11-28 first virtual CAN integration run, `IDPS/docs/results/20261128-141236_idps_can_44298d42/`: observation handled 80 frames with 0 additional rejections; enforce handled 80 with 10 actual registered-pattern rejections. Failure testing failed because waiting for the worker-stop wrapper took about 2.1 seconds; the 2-second gateway had exited before the remaining 40 frames were sent. Do not use this as bypass-success evidence. Instead of extending shutdown waits, inject abrupt failure with `SIGKILL` against the test-owned worker process group and recheck subsequent CAN handling while the gateway is alive. Keep normal shutdown for cleanup. This changes test injection, not operational timeout/recovery policy.

2026-11-28 rerun `20261128-142152_idps_can_3c43b9c6` passed all three tests: observe 80 frames/0 additional rejections; enforce 80/10 actual pattern rejections; after worker SIGKILL, 40 subsequent frames bypassed additional decisions, passed existing processing, and updated RPM to 7000. Cross-check gateway outcomes against worker raw/candidate/applied records. This verifies registered SIL patterns and process crashes, not latency, saturation, reconnection, BodyControl, long-duration, or real-vehicle completion. The user's conditional rename request is now satisfied: move `IDS/` to `IDPS/`, updating builds, Python modules, tests, documents, and ignore paths. Preserve original data and historical run contents, including historical `IDS/` paths. Renaming changes no values, decisions, or permissions.

2026-11-30 follow-up verification decision: the user confirmed testing remaining failure, BodyControl, and normal 30-minute scenarios using current observation/test-pattern policies, with limits stated. RPM=7000 pattern results are not an OEM operational-policy false-positive rate. Move existing gateway ignition/freshness decisions into a shared cache function used by both real requests and tests without changing conditions, permissions, or thresholds. Judge worker delays/saturation/reconnection, BodyControl denial/recovery, and normal long-duration production ECU→SOME/IP tests separately from actual results. This paragraph is not a completion claim.

2026-11-30 results: local run `IDPS/docs/results/20261130-021417_idps_can_cb37cfbb/` passed 21/21 cases. Real gateway/vxcan worker-delay, reconnection, and observer-saturation scenarios each ran 5 times with deterministic inputs. During delay, existing checks processed the subsequent 40 frames; after reconnection, 10 test patterns were rejected again. Under saturation, the gateway processed 4,080 frames and explicitly reported 3,166 missed observation transmissions, then recovered observations through the final sequence. Missing observations are not counted as successes.

Normal production ECU→Gateway→SOME/IP consumer tests ran for at least 1,800 actual seconds each in observe and enforce modes. Each gateway received 632,801 frames with zero additional rejections, bypasses, log omissions, existing counter losses, or input rejections. End-to-end reception p99 was 9.481ms in observe and 8.170ms in enforce, meeting the existing 50ms criterion. All normal observation sequences/states and enforce application ACKs were checked. These results apply to that SIL scenario/test pattern, not OEM-policy normal false positives. CPU/RSS samples, evidence, and scope are in `IDPS/docs/evidence/gateway-idps.md`.

BodyControl passed 37 checks using the real C worker, adapter, cache, and request decisions: additional blocking does not refresh data; stale data rejects window requests; valid-frame recovery restores permission. This native-boundary test does not complete remote principal/IPsec/SOME-IP-through-LIN-actuator integration verification. Kernel socket drops were not directly measured and remain unmeasured in this run. The ordinary Linux delay test's 20ms request timeout reached about 20.56ms in measurement, not a hard-real-time/WCET guarantee. Run source/binary hashes matched files at verification time.

2026-11-30, Issue #12 bypass-evidence correction: preserve the wire format. Immediately after the same peer PID reconnects, associate a bypassed observation with the last unacknowledged QUERY only when sequence and the entire original frame match. Record observation/application without double-counting the frame or candidate; reject other duplicates or modified frames. Commands and evidence boundaries follow Issue #12 in `IDPS/docs/evidence/gateway-idps.md`.

2026-11-30, Issue #13 user confirmation: operators must still specify enforce response timeout, but limit the SIL setting to 20,000µs (20ms). This project configuration limit is based on existing 20ms failure/backlog tests, not OEM timing requirements or a budget derived from §15.2's end-to-end p99 50ms. Ordinary Linux scheduling may return later; no hard-real-time/WCET guarantee is made. Update CLI/C-client validation and kernel CAN receive-drop instrumentation together; separately revalidate wait time and loss in worker-stop regressions.

2026-11-30, Issue #13 instrumentation verification: record SO_RXQ_OVFL's last delivered cumulative snapshot as `kernel_rx_drops` in gateway reports, distinguishing ancillary-data errors and potentially unobserved tail drops after termination. Do not combine it with PDU counter loss or IDPS observation-transmission loss. Actual vxcan tests passed 20/20 cases, including 5 runs each of worker stop/reconnection/saturation, backlog, and native BodyControl boundaries; CTest passed 19/19. Measured stopped-worker query maxima were 20.274–20.468ms, without real-time claims. Forced socket overflow separately confirmed 11 received frames and 192 kernel drops. Reproduction, source/binary identity, later changes, and claim boundaries are in `IDPS/docs/evidence/idps-timeout-and-rx-loss.md`.

### 10.2 CAN dataset experiment direction (specified by the user on 2026-11-24)

Extend IDS development criteria to include CAN dataset experiments. Under §2.1.1, prioritize real data over conflicting assumptions/project choices and update the baseline. Distinguish existing SIL implementation from external vehicle-data evaluation under §2.2. Do not directly apply §5 project IDs, byte layouts, CRC/counters, or ranges to external data. Confirm its vehicle, bus, format, labels, signal definitions, and available scope before fixing supported rules.

The related Notion meeting record [08 Attack Tools and IDS](https://app.notion.com/p/40c3c28c0c7a80478e33d0f09c0e3385) specifies using `CAN Dataset` material. **Reconfirmed 2026-11-24: AutoHack is the primary dataset/reference for IDS development and evaluation. HCRL Car-Hacking is comparison material and the first file-analysis target; ROAD supports analysis of rule-based detection limitations.** HCRL was analyzed first because obtaining AutoHack originals was delayed, not because the primary dataset changed. Compare acquired files to sources and record actual release, vehicle, bus, and file list.

Map the AutoHack paper against detection coverage for all attack scenarios in `IDPS/docs/evidence/attack-scenario-coverage.md`. Do not equate paper classes with individual §11.2 rules, or interpret the mapping as completed external-vehicle validation or approval of unresolved thresholds.

2026-11-24 original AutoHack analysis: independently counted train 6,922,600/test 2,711,497 frames in user-supplied `Autohack2025_Dataset.zip` (309,108,946 bytes, SHA-256 `7b6112b98f775e2b66ca3aea229754ab1eb30b11020343a674f4c5723d570a51`). Row-level data/label correspondence across 12 CSVs and CRCs for 21 ZIP entries matched. Representations without `Interface` merge UDS sublabels into Spoofing; retain bus-aware representations and original labels. Normal DLCs span 2–8; C-CAN `0x366` normally has DLC 7. There are 321 normal test frames with IDs absent from the training normal list. B-CAN capture gaps cannot serve as Suspension ground truth. Under §2.1.1, do not impose SIL DLC 8, byte 6/7 protection, or uniform period/missing-message criteria on external data. Evidence is in `IDPS/docs/evidence/autohack-file-profile.md`. This paragraph records original-data analysis; subsequent C11 implementation/file evaluation is linked in §11.2 and `IDPS/docs/evidence/autohack-rule-ids.md`. CAN replay has not yet been performed.

HCRL source: [Car-Hacking dataset](https://sites.google.com/hksecurity.net/hcrl/Datasets/car-hacking-dataset). Read user-supplied `9) Car-Hacking Dataset.zip` from `/tmp/hcrl-car-hacking.zip` and retain it locally under `IDPS/docs/results/20261124_hcrl_profile/raw/`. Begin with source preservation, formats, ground-truth labels, IDs, DLCs, and time distributions; link results through the run manifest and selected `IDPS/docs/evidence/` documents. Public `T/R` labels distinguish injected/normal frames, not ground truth for an entire attack-impact interval. Attack names RPM/gear do not establish OEM signal positions or permissible physical ranges.

2026-11-24 HCRL file analysis independently confirmed 17,558,346 valid frames. Four attack CSVs share the same 891,068-row normal suffix, so splitting by file alone does not prevent duplicate leakage. Do not treat long capture gaps as ECU-suspension ground truth. Distinguish the separate 506.436571-second normal log and its one incomplete final row. Observations/reproduction limits are in `IDPS/docs/evidence/hcrl-file-profile.md`. This verifies quality/applicability, not IDS performance completion or changes to acceptance criteria.

2026-11-24 confirmed experiment order: **first verify IDS by direct dataset-file analysis, then replay the data on virtual CAN to check collection, detection, and dashboard integration.** Distinguish data time, execution time, and processing delay between stages; obey §11.3 ownership checks/transmission limits during replay. Replay tools, conversion format, bus mapping, and speed are not yet confirmed.

Detailed external-data input, timing, and evaluation boundaries are in `IDPS/IDS_제작_기준.md` §3.3. Keep §15 SIL criteria separate from external-dataset performance acceptance. This records dataset direction and confirmed sources without changing execution settings, security boundaries, or numerical acceptance criteria.

2026-11-30, Issue #15 user confirmation: allow the final LF/CRLF after a normal record as a CSV terminator; reject actual empty records created by additional newlines at either the end or middle of a file. Continue allowing the final record without a terminating newline. Preserve original bytes/hash and line positions; report the empty record's physical line number and `blank CSV record` reason to stderr and source metadata `error`/`error_line`. Apply the same rules to ZIP members. This is a user choice and §2.1.1 data-quality policy, not a regulatory or OEM CSV requirement.

## 11. Security architecture and attack experiments

### 11.1 Baseline controls

- Namespace-based network boundaries.
- nftables allowlists and default deny.
- Non-root execution.
- Minimum Linux capabilities.
- Pinned dependency versions and recorded checksums.
- Local secrets outside source.
- Validation of input lengths, IDs, DLCs, and ranges.
- Asynchronous logging and dashboard handling.
- Configuration-schema validation.

### 11.2 IDS rules

2026-11-25 instruction: **make the entire IDS runtime a standalone C program, separating Python as external analysis tooling.** Preserve the existing four rules, policy JSON v1, observed values, and time boundaries while C directly handles ZIP/CSV input, policy validation, detection, and event recording. Use direct bus/ID indexing and reusable buffers. Initially allocate per-ID windows from the maximum normal training observation count. If attack load exceeds it, record growth and peak use. Never silently treat out-of-memory, recording failures, or interruptions as frame/event loss. This is not an OEM limit or a fixed-memory/hard-real-time guarantee.

2026-11-30, Issue #14 error-recording correction: if the file IDS receives SIGINT/SIGTERM after it has already failed, preserve exit code 2, status failed, and the first failure cause; record an additional `interrupted` boolean. Pure interruption retains exit code 130/status interrupted. Revalidate SIGTERM during cleanup after event-write failure and ordinary interruption; detailed boundaries follow `IDPS/docs/evidence/native-c-ids.md`.

The initial runtime is the AutoHack file exercise using C11, json-c, libarchive, and OpenSSL EVP. One thread writes full buffers to a local file with backpressure, without waiting for UI/network delivery. Measure recording delay from process read through kernel write completion at batch flush, separately from durable disk persistence or live CAN receive latency. SocketCAN requiring a collector/interface-to-bus mapping, dashboard integration, and prevention authority remain subsequent scope. Compare throughput, CPU, peak RSS, recording delay, and frame counts against Python/FFI using the same originals, fixed policy, and complete-event recording; report measured improvements. The 2026-11-24 paragraphs below are historical implementation/evaluation records.

2026-11-25 standalone C file-IDS verification: all observations for the original 2,711,497 AutoHack test frames and 254,885 events matched the previous baseline, preserving TP 144,840, FP 62,583, TN 2,494,597, FN 9,477. In 3 alternating measurements under identical full JSONL recording, median process wall time changed from Python/FFI 19.111 seconds to C 2.895 seconds, median CPU from 19.09 to 2.88 seconds, and peak RSS from 31,448 to 10,204 KiB. These apply to that VM's file/cache/local-recording conditions, not live CAN or WCET guarantees. Passed 77 tests, native CTest, ASan, UBSan, and LeakSanitizer. Runtime contracts, memory growth, recording delay, measurement boundaries, and independent review are in `IDPS/docs/evidence/native-c-ids.md`.

Following the user's 2026-11-24 implementation instruction, implement the initial external AutoHack file-IDS experiment under `IDPS/`. From training `Normal` rows, fix per-bus/ID observed ID/DLC sets, minimum spacing between consecutive same-ID observations when both are Normal, and maximum Normal count in `(t-1 second,t]`. Detect on unlabeled Frames, recording intervals below the minimum and counts above the maximum. This normal-observation-boundary method is an initial experimental project policy, not an OEM requirement or guarantee of detecting every attack. Do not retune using test data. Store external policies as version 1 JSON with source, derivation, and hashes; keep actual values in local run outputs. The planned `config/security-policy.yaml` is separately for SIL profiles. Event v1 records anomalies as `warning`/`log_only`, not vehicle-risk grades or blocking commands. API, dashboard, and IDPS authority remain separate scope.

2026-11-24 follow-up confirmation: use C11 for the detection core and Python for analysis, policy generation, and evaluation. The C API takes profiles and 11-bit CAN frames, returning evidence for four rules without labels or transmission/blocking authority. Separate ID state by C/P/B bus and bound relative timestamps to 0–INT64_MAX microseconds. Run C unit tests and compare decisions with the Python reference. Distinguish Python/FFI, parsing, and logging costs in the file path from C-core performance; claim neither real-vehicle real-time behavior nor WCET.

2026-11-24 external-data IDS v1 implementation/evaluation: implemented C11 API/core (`IDPS/include/canids.h`, `IDPS/src/canids.c`) and Python tools (`IDPS/canids/`). Fixed 306 normal profiles and evaluated the original 2,711,497 test frames: TP 144,840, FN 9,477, FP 62,583, TN 2,494,597. All decision evidence matched across 254,885 C/Python reference rule events. The normal alarm rate is 2.4473%; this does not establish per-episode detection within 1 second or all SIL acceptance criteria. Passed 51 Python/adapter/CLI tests, native CTest, ASan, UBSan, and LeakSanitizer. Rule evidence, measured policies, class-specific misses/false positives, core-versus-file-tool performance, and limits are in `IDPS/docs/evidence/autohack-rule-ids.md`. SocketCAN collection, dashboard, and prevention remain subsequent work at this stage.

The list and values below belong to the existing SIL profile. Apply §2.1.1/§10.2 to external IDS data, primarily AutoHack. Select checks supported by real data/definitions and derive evidence from each vehicle/bus's normal behavior. Do not force existing three-times/three-period values onto external data as requirements.

- Unregistered CAN ID.
- DLC or reserved-byte mismatch.
- Signal range violation.
- CRC error.
- Alive-counter duplication, regression, or abnormal jump.
- Messages missing for at least 3 periods.
- Per-ID count above 3 times the expected count in a 1-second window.
- Unknown SOME/IP service/method.
- SOME/IP payload length or version mismatch.
- Excessive Service Discovery transmission.
- Diagnostic requests above 20 per second for at least 2 seconds.
- 5 SecurityAccess failures within 60 seconds.
- LIN protected-ID, checksum, or schedule violation.
- 3 consecutive missed LIN responses.

Manage SIL thresholds in `config/security-policy.yaml` and save them with logs. External AutoHack v1 uses the JSON policy with sources, formulas, and hashes defined above. Report normal false positives separately for each input scope.

### 11.3 Attack-tool restrictions

- Allow only project-created `vcan` or `vxcan` interfaces.
- Reject physical CAN interfaces.
- Maximum 1000 frames/s.
- Maximum 10 seconds.
- Maximum 10,000 frames.
- Handle Ctrl+C and timeout termination.
- Check namespace, interface type, and ownership marker before running.
- Validate capture-file IDs, DLCs, lengths, and timing intervals.

The setup script creates `/run/vehicle-sil/owned-interfaces.json`, recording `run_id`, namespace, interface, `vcan`/`vxcan` kind, and creation time. Attack tools run only when the current `run_id` and `ip -details -json link show`'s `linkinfo.info_kind` both match. Stop if the interface is not `vcan`/`vxcan` or the marker is absent. Report only frames/s and payload bytes/s, without converting them to physical CAN utilization.

Scenarios include flooding, out-of-range spoofing, counter/CRC modification, replay, unauthorized IDs, UDS session/reset abuse, repeated SecurityAccess failure, and missing LIN responses.

Without authentication information in payloads, in-range spoofing cannot be conclusively identified. Counters and CRCs help detect accidental errors and simple replay, but attackers can recalculate them because they are not secret-key authentication. Record this limit in IDS results.

## 12. TARA scope

Key assets:

- Integrity and availability of vehicle state supplied by CAN ECUs.
- Gateway translation policies and routing.
- SOME/IP services and Service Discovery.
- UDS sessions and authorization.
- LIN body commands and state.
- Security logs and experimental evidence.
- Local secrets and configuration.

Key attack paths:

- Virtual CAN frame injection.
- SOME/IP service impersonation or malformed requests.
- DoIP/UDS diagnostic abuse.
- Gateway or ECU process termination.
- Configuration tampering.
- Log flooding.

TARA links assets, threat scenarios, attack paths, impacts, likelihood evidence, mitigations, and residual risks. Separate SIL results from real-vehicle assumptions. Without manufacturer risk criteria, H/M/L ratings are only internal project priorities.

## 13. Similarities to real vehicles and supporting evidence

### 13.1 Domain gateway architecture

The gateway converts lower-level CAN/LIN networks into Ethernet services; the Adaptive central node does not own those buses directly. This supports learning E/E architectures where Classic-style ECUs coexist with Adaptive computing nodes. AUTOSAR describes integration of multiple vehicle buses in Classic, and POSIX-based virtual machines, services/APIs, and dynamic service connections in Adaptive.

### 13.2 Service-oriented communication

Separate providers/consumers, discovery, request/response, and events. vSomeIP provides SOME/IP, configuration, discovery, and E2E modules, enabling verification with real IP stacks and captures in a free environment.

### 13.3 Independent processes and lifecycles

Run each ECU and Adaptive application independently, managing manifests, dependencies, state, heartbeats, and restart budgets. This supports process-failure/isolation experiments better than calling every ECU as functions within one script. Reference AUTOSAR Execution Management's lifecycle, dependency-order, and state responsibilities.

### 13.4 Diagnostic path

Use a multistage DoIP→Gateway→ISO-TP/UDS ECU-server path. Linux SocketCAN and ISO-TP socket APIs support actual multi-frame transport tests rather than single-frame imitation.

### 13.5 Communication protection and state quality

Include counters, validity, and CRC in PDUs; the gateway conveys freshness and errors with service data. This supports handling loss, duplication, corruption, and stale data beyond simple value forwarding. The claimed similarity is conceptual, not AUTOSAR E2E conformance.

## 14. Differences from real vehicles, reasons, and verification boundaries

| Item | Real vehicle | This project | Reason for difference | Verifiable here | Not verifiable here |
| --- | --- | --- | --- | --- | --- |
| ECU hardware | Automotive MCU/SoC, watchdog, power/reset circuitry | Linux processes in an x86-64 VM | No dedicated ECU; free environment | Process separation, state machines, error handling | Power variation, MCU interrupts, watchdog circuitry |
| OS | RTOS or automotive POSIX OS, deterministic scheduling | General Ubuntu guest kernel | Free general-purpose environment | Lifecycle, resource limits, averages/distributions | Hard real-time, WCET, FTTI guarantees |
| CAN | Controller, transceiver, wiring, arbitration, error frames | SocketCAN `vcan`/`vxcan` | No CAN hardware | Frame API, ID/DLC/payload, filtering, routing | Voltage, bitrate error, arbitration delay, bus-off, EMC |
| LIN | Master header, physical transceiver, break/sync, voltage | Process broker and schedule timer | No LIN hardware | Schedule, publisher, checksum, timeout, sleep/wakeup logic | Wire timing, oscillator tolerance, dominant/recessive voltage |
| Ethernet | Automotive switch, PHY, possibly VLAN/TSN | `veth` and Linux IP stack | No physical switch | IP addresses, TCP/UDP, multicast, firewall, SOME/IP/DoIP | PHY faults, switch queues, TSN timing |
| Adaptive Runtime | ARA APIs, ARXML, formal Manifests, integrated toolchain | vSomeIP and project wrappers/manifests | Free public components only | Service lifecycle, packet-level behavior | Complete AUTOSAR APIs/conformance |
| Execution Management | Standards-based platform and safety argument | Educational supervisor | Full AP is out of scope | Startup/shutdown order, heartbeats, restart policy | Production safety, authenticated boot chain |
| E2E protection | Exact selected-profile rules and state machine | Project CRC/counter profile | Simplified for learning | Corruption/loss/duplicate/reorder injection | AUTOSAR E2E Profile conformance, malicious-forgery prevention |
| Diagnostics | OEM DID/DTC, permissions, workshop/backend integration | Project DID/DTC, educational SecurityAccess | No OEM material or HSM | ISO-TP, UDS sessions, NRCs, authorization state | OEM diagnostic conformance, real key provisioning |
| Keys | HSM/secure element, secure boot, manufacturing provisioning | Local secret with mode `0600` | No security hardware in the free VM | Nonexposure, permissions, failure limits | Physical attack resistance, hardware-backed keys |
| Vehicle dynamics | Sensors, actuators, powertrain/chassis plant | Reproducible software scenarios | No real vehicle or plant model | Message consistency, transitions, fault injection | Braking distance, steering stability, engine torque |
| IDS performance | Real traffic, ECU jitter, varied vehicle states | Synthetic SIL baseline and external AutoHack/HCRL traces | No own real-vehicle collection/deployment environment | Rule behavior, per-dataset false positives/misses, SIL detection latency | In-vehicle performance, generalization across all states |
| Safety/certification | ISO 26262 processes, goals, HIL/vehicle tests | Educational requirements and automated tests | No organization, target vehicle, or certification evidence | Requirement/test traceability and failure evidence | ASIL, homologation, production approval |

Most differences are not simply because the environment is free: target-vehicle requirements, hardware, DBCs, safety goals, and an approved test environment are absent. Similar software structure and proof of vehicle performance are separate matters.

## 15. Acceptance criteria

### 15.1 Builds and unit tests

- C11/C++20 builds succeed with warnings treated as errors.
- PDU codec tests pass for normal/boundary values, reserved bits, endianness, CRC, and counters.
- UDS positive responses and negative responses for unsupported services/subfunctions pass.
- LIN parity, checksum, schedule, and timeout tests pass.
- Zero false positives on normal IDS traces; expected events for each attack fixture.
- Collect one 30-minute normal run and 5 fixed-seed runs per attack scenario.

2026-11-30, Issue #4 build-scope correction: full ECU builds default to `SIL_REQUIRE_RUNTIME_DEPS=ON` and fail configuration when pinned local Boost.PropertyTree/vSomeIP are missing. CI explicitly builds execution_manager, test_manifest, vehicle_gateway, body_control_client, and vehicle_state_consumer via `ECU/scripts/ci/check-runtime-build.sh`, then runs CTest. Reduced unit builds use `build-reduced-unit` with explicit `-DSIL_REQUIRE_RUNTIME_DEPS=OFF`, warning about excluded runtime verification. This applies §7.5 pinned dependencies and cumulative R155 §7.3.6 test-scope traceability; it changes no SIL acceptance values, vehicle permissions, or real-vehicle claims. Reproduction/verification boundaries follow `ECU/docs/evidence/runtime-build-scope.md`.

### 15.2 Integration tests

- Direct CAN-device access fails from `ns_ap`.
- Only the gateway accesses both CAN and Ethernet.
- VehicleState service discovered within 5 seconds of startup.
- Validated CAN PDUs appear in SOME/IP events.
- CAN reception→SOME/IP event publication p99 ≤ 50ms on an unloaded VM.
- DoIP→Gateway→ISO-TP→UDS DID reads succeed.
- Reset/DTC clear rejected before authentication.
- ECU termination produces `Degraded` within 3 missed heartbeats.
- Restart attempted within 3 seconds when budget remains.
- LIN Slave termination recorded as an error within 3 missed responses.
- Corresponding IDS event recorded within 1 second of attack start.
- DLT and SQLite events share an experiment ID.

Each experiment saves `manifest.json`, `labels.jsonl`, `ids-events.jsonl`, and `summary.md` under `docs/results/YYYYMMDD-HHMMSS_<scenario>_<run-id>/`. The manifest records VM/kernel/dependency versions, commit, seed, start/end times, namespace/interface, rate/duration/frame counts, and commands. Labels record ground-truth start/end and attack type.

2026-11-24 user-confirmed retention policy: all per-run outputs, including `summary.md`, `verdict.json`, `report.json`, deployment hashes, captures, and raw logs, remain local and outside Git. Untrack previously committed outputs while preserving local originals. The same applies to ECU/IDS `docs/results/`. Curate reproduction commands, acceptance criteria, significant successes/failures, and limits for users in `ECU/docs/evidence/` or `IDPS/docs/evidence/`. Historical `docs/results/` paths in specifications/guides identify local runs, not files supplied in a fresh checkout. Completed internal agent plans/session records (`docs/superpowers/`, domain equivalents, `.superpowers/`) are also local-only; move enduring rationale to formal documentation. Keep test implementations, configuration, input fixtures, and guides versioned.

50ms, 1 second, and 3 seconds are project acceptance criteria for repeatable VM automation, not manufacturer requirements. Results must include VM resources, kernel/dependency versions, load, sample sizes, and measurement commands.

### 15.3 Long-duration tests

- Run the normal scenario for 30 minutes.
- No process crashes.
- No CRC/counter errors in normal PDUs.
- No unbounded event-queue growth.
- Explain differences between SQLite and DLT record counts.
- Record peak CPU and RAM usage.

This is development testing for leaks, queue buildup, and timing jitter, not endurance certification.

## 16. Implementation sequence

Run each phase independently and retain evidence before proceeding.

### Phase 0. Reproducible Ubuntu baseline

- Pin packages and dependency versions.
- Record VM specifications, kernel, and installation commands.
- Establish build/test commands.
- Completion evidence: reproduce the build environment on a fresh VM with the same commands.

### Phase 1. Network isolation

- Configure namespaces, veth, vxcan, and nftables.
- Idempotent setup/cleanup scripts.
- Completion evidence: direct AP CAN access fails; gateway access to both sides succeeds.

### Phase 2. CAN PDUs and ECUs

- Shared signal definitions and codec.
- Independent Engine, Brake, Steering, and Transmission processes.
- Normal scenarios and fault injection.
- Completion evidence: known payloads, CRC/counter tests, and period distributions.

### Phase 3. Gateway and SOME/IP

- CAN validation and state cache.
- VehicleState and BodyControl services.
- Service discovery and consumer.
- Completion evidence: automated CAN-input→SOME-IP-event integration tests.

### Phase 4. Execution and state management

- Manifests, dependencies, heartbeats, restart budgets.
- Startup/Running/Degraded/Shutdown.
- Completion evidence: crash, hang, and repeated-failure scenarios.

### Phase 5. DoIP and UDS

- DoIP entity.
- Linux ISO-TP sockets.
- Engine/Brake UDS servers.
- Sessions, DIDs, DTCs, SecurityAccess.
- Completion evidence: normal, insufficient-permission, timeout, and multi-frame tests.

### Phase 6. LIN Body Domain

- Master schedule and three Slaves.
- Checksum, parity, sleep/wakeup, missing responses.
- BodyControl SOME/IP mapping.
- Completion evidence: command/response, failure, and recovery scenarios.

### Phase 7. Attacks and IDS

- Generate normal baselines.
- Bounded attack tools.
- Rule-based IDS and aggregation.
- Completion evidence: false positives/misses, detection latency, and resource reports.

### Phase 8. Logs, dashboard, and TARA

- DLT, SQLite, and read-only dashboard.
- TARA and requirement/test traceability matrix.
- Completion evidence: full end-to-end demonstration and reproduction commands.

## 17. Target directory structure

```
.
├── CMakeLists.txt
├── project.md
├── README.md
├── cmake/
├── config/
│   ├── manifests/
│   ├── network/
│   ├── signals/
│   ├── security-policy.yaml
│   └── vsomeip/
├── src/
│   ├── common/
│   ├── ecu/
│   │   ├── engine/
│   │   ├── brake/
│   │   ├── steering/
│   │   └── transmission/
│   ├── gateway/
│   ├── adaptive/
│   │   ├── execution-manager/
│   │   ├── state-manager/
│   │   ├── vehicle-state/
│   │   └── diagnostics/
│   ├── lin/
│   ├── ids/
│   └── logging/
├── dashboard/
├── scripts/
│   ├── setup/
│   ├── run/
│   └── cleanup/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── scenarios/
│   └── fixtures/
├── tools/
│   ├── attacks/
│   ├── capture/
│   └── analysis/
├── docs/
│   ├── evidence/
│   ├── results/
│   └── tara/
└── tmp/
    └── legacy/
```

`tmp/legacy/` isolates earlier Wokwi work, presentations, historical documents, and build outputs. Exclude them from this project's builds, tests, requirements, and achievements. Reuse algorithms only after separate review against the new specification/tests and reimplementation in the new source tree.

## 18. Evidence required at completion

- Pinned dependencies and reproducible installation procedures.
- Namespace/firewall state.
- Complete CTest and pytest results.
- CAN/LIN/SOME-IP/DoIP captures.
- Experiment manifests for normal, fault, and attack runs.
- IDS confusion matrix and detection latency.
- CPU, RAM, and queue usage.
- Requirement/code/test traceability matrix.
- Differences from real vehicles and unverified items.
- Failed tests and remaining risks.

Evidence takes precedence over implemented features in the portfolio. Do not present unexecuted features, failed tests, or unavailable manufacturer requirements as completed work.

## 19. Official and public references

- AUTOSAR Adaptive Platform R25-11.
- AUTOSAR Explanation of Adaptive Platform Design R25-11.
- AUTOSAR Requirements on Execution Management R25-11.
- AUTOSAR Communication Management R25-11.
- AUTOSAR Adaptive Interface Guidelines R25-11.
- AUTOSAR Classic Platform.
- AUTOSAR LIN Requirements R25-11.
- AUTOSAR LIN Interface R25-11.
- Linux SocketCAN.
- Linux ISO-TP.
- Linux network namespaces.
- Linux ip-link: veth and vxcan.
- COVESA vSomeIP.
- COVESA DLT daemon.
- Ubuntu Desktop LTS.

External links support structure and tool capabilities. Their existence alone does not establish standards conformance, safety, or real-vehicle performance. Record the versions actually used and test results separately during implementation.
