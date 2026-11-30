# Runtime dependency build gate (Issue #4)

2026-11-30. `SIL_REQUIRE_RUNTIME_DEPS=ON` is the default. Configuration requires Boost.PropertyTree in the pinned local Boost sysroot and the local vSomeIP CMake package. Host Boost is not substituted. A strict build requires `execution_manager`, `test_manifest`, `vehicle_gateway`, `body_control_client` and `vehicle_state_consumer` targets; the CI entry point explicitly builds all five before building the rest and running CTest.

Prepare the dependencies using `bash ECU/scripts/setup/build-vsomeip.sh` and confirm `--status` reports completion. CI uses `SIL_BUILD_CHILD=1` to run this same preparer in the foreground, retaining its failure exit code. The GitHub workflow uses a disposable Ubuntu 26.04 container and an unprivileged build account. It does not change the VM's dependency versions or vehicle runtime privileges.

```sh
bash ECU/scripts/ci/check-runtime-build.sh
python3 -m pytest -q ECU/tests/setup/test_runtime_dependencies.py
```

For explicitly limited unit work only:

```sh
cmake -S . -B build-reduced-unit -DSIL_REQUIRE_RUNTIME_DEPS=OFF
cmake --build build-reduced-unit
ctest --test-dir build-reduced-unit --output-on-failure
```

The reduced build warns that absent dependencies can exclude Execution Manager, manifest tests and all three SOME/IP processes. Its passing tests do not verify those omitted runtime paths or full integration. Separate directories prevent confusing reduced results with the strict CI build. Rerunning a reduced directory in strict mode must revalidate dependencies.

Regression tests configure the real project in isolated source layouts with absent Boost, with Boost but absent vSomeIP, and with both absent in reduced mode. They verify failure or declared scope and inspect the generated targets. These are build coverage checks; they do not establish ECU deployment, physical CAN behavior or AUTOSAR conformity.

Basis: project.md §3.2, §7.5, §15.1; cumulative R155 §7.2.2.5, §7.3.2 and §7.3.6; KISA 2025-12-31 manual §3-3-2 (p22). R155 amendments 1–3 were read together with the 2021 base; none specifies a CMake mode. R156 §7.1.3.3 concerns software verification, but this change adds no update/OTA implementation. Dependency preparation retains the approved manifest and source commit documented in boost-package-integrity.md.

## 2026-11-30 CI archive connection repair

Main runs #24 (46424513571), #25 (46424734427), #26 (46424851983) failed before compilation: archive.ubuntu.com and security.ubuntu.com TCP/80 connections timed out, APT index downloads failed, and package installation reported missing packages. Retrying #26 on another runner reproduced the same HTTP connection failure. These logs do not establish a source-code regression or an authentication-token failure.

Both CI containers now use the same official Ubuntu archive hosts over HTTPS. `ECU/scripts/ci/prepare-apt.sh` preserves suites/components/Signed-By, applies three acquisition retries, and treats any index acquisition error as a failed update. It cannot proceed to package installation using an unsuccessful update. It does not change the approved Boost package manifest or vSomeIP revision.

The minimal container may not yet have `ca-certificates` installed. The Ubuntu Actions runner's public CA bundle is mounted read-only at `/run/ci-host-ca.crt` and selected with APT's HTTPS CaInfo setting to bootstrap package installation. The helper requires a nonempty regular CA file; TLS peer/hostname checks and APT archive signature verification remain enabled. The normal `ca-certificates` package is then explicitly installed for subsequent Git/HTTPS tools. This reuses the already-trusted CI host's public trust store; no secrets, host system directories with write access, or production ECU credentials are introduced.

References: [Ubuntu APT source URI schemes](https://manpages.ubuntu.com/manpages/resolute/man5/sources.list.5.html), [APT HTTPS transport](https://manpages.ubuntu.com/manpages/resolute/man1/apt-transport-https.1.html), [GitHub job container volumes](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idcontainervolumes). The R155 dependency/build-coverage basis above is retained. This repairs a CI download path and makes failures explicit; it does not change SIL protocols, permissions or acceptance thresholds. YAML and all shell blocks were syntax-checked; actual runner verification is required before claiming the repair successful.
