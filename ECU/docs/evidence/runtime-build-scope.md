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
