# Machine Thought / FTLC Engine Port — Build Status

Work order: `MACHINE-THOUGHT-FTLC-ENGINE-PORT-001`
Integration repository: `ljrseals-dev/machine-pipeline`
Working branch: `machine-thought/complete-engine-port-001`
Ground truth: the seven repositories' `main` branches at the SHAs recorded below.

## Scope correction discovered during repository inspection

This ecosystem currently consists of an external FTLC compiler dependency, four FTLC provider plugins, a Python thought-kernel driver, a physics-inspired build-output cache, and a container appliance. The inspected `ftlc-dotnet` repository is the FSM provider plugin; its README and source do not establish that it is a complete .NET compiler or a replacement for the upstream FTLC compiler.

Therefore this work must not claim to have ported or reimplemented the FTLC compiler itself. The first integration target is a reproducible Machine Thought distribution that pins and verifies the upstream compiler, packages the existing providers, and composes the driver/cache/appliance. A native compiler port is a separate project requiring an explicitly identified compiler source tree and license/API audit.

## Source snapshot

| Repository | main SHA | Observed role | License observation |
|---|---|---|---|
| `Sat-Proof` | `7ec6b493d910e4320c0fe4437ee00bb837df2774` | SAT/DPLL rules provider; proof records embedded in generated code | MIT text present; GitHub metadata NOASSERTION |
| `cost` | `8bd6be57ef482561d8df22926ece4724aa95e3cd` | Complexity-bound consistency provider | MIT text present; GitHub metadata NOASSERTION |
| `cvs-data` | `d9b2ae54edc39ceb572adbbc2f64f9f0cdbfa649` | Numeric CSV-to-constexpr provider | MIT |
| `ftlc-dotnet` | `610591491d4ec5fe0b3ce36f878c07145eecf6b5` | FSM-to-C++ provider plugin | MIT text present; GitHub metadata NOASSERTION |
| `machine-readable` | `f45ec1be37623b3329f8672927fc8ac44165541c` | Python local-model/FTLC thought-kernel driver, examples, prompts and tests | MIT |
| `machine-pipeline` | `75fee9d62c6149fd1526854d7f47db6ed30e7298` | Gateway/runner appliance, Dockerfile and Compose deployment | MIT |
| `Phys-cache` | `114dd2f3e50d2c64ba9f2e42c8e8f79e23e318d2` | FTLC provider plus Python finished-artifact cache wrapper | MIT text present; GitHub metadata NOASSERTION |

The four provider repositories describe their test harnesses as using a stub `plugin/plugin.h`; their READMEs explicitly say they have not been tested inside a real FTLC build. Inspection of the upstream FTLC 0.6.1 `src/plugin/plugin.h` confirms the provider registration fields (`name`, `providers`, `provide`), `FileIn::bytes`, `FileIn::error`, and `Out::declare` used by these provider sources are present. This is a source-level API shape match only; real compiler integration remains unverified. `Phys-cache` likewise says its provider is not tested against a real FTLC build and its wrapper tests use a fake compiler. `machine-readable` allows a g++ shim when real FTLC is unavailable. The appliance README reports 16 Python tests using a g++ stand-in and explicitly says Docker build/Compose execution were not tested in its authoring environment.

## Component ownership and integration boundaries

- **Compiler dependency:** upstream FTLC. Pin a release/commit and verified artifact digest before distribution. Do not use a floating installer URL in a release build.
- **FSM provider:** `ftlc-dotnet/plugins/fsm`.
- **SAT provider:** `Sat-Proof/plugins/sat`.
- **Cost provider:** `cost/plugins/costzoo`.
- **CSV provider:** `cvs-data/plugins/csvdata`.
- **Physics cache:** `Phys-cache/plugins/physcache` and `Phys-cache/tools/physcache.py`. Keep the wrapper cache distinct from any native FTLC cache; verify cache keys include compiler identity, flags, all dependencies and plugin versions.
- **Thought driver:** `machine-readable/machine_thought_ftlc.py`, prompts, examples and tests.
- **Appliance:** `machine-pipeline/app`, Dockerfile, Compose and smoke tests.

Do not copy provider source into the appliance until each provider's license notice, dependency closure, plugin ABI and real-compiler behavior are verified. Prefer a pinned, checksum-verified source bundle or reproducible build context with preserved notices.

## Changes made in this build continuation

- Replaced the floating FTLC shell installer with a pinned FTLC 0.6.1 release download.
- Added architecture selection for x86-64 Linux and arm64 Linux.
- Added SHA-256 verification against the upstream release `checksums.txt` values: x86-64 `f56505e5a38926543695e3bebd81381c1316384a6386f5229e3ba3570633ccee`; arm64 `438dd4d96176ebb74bc7c5f2123ece3ee036b03ae09269c7b4734ee6498ac964`.
- Added a version check before recording the installed compiler path.
- Added GitHub Actions jobs for Python tests and Docker/Compose smoke testing.

## Required build sequence

1. Verify all seven source SHAs and record them in release metadata.
2. Identify the exact upstream FTLC release/commit supported by the provider API. Capture its source/artifact SHA-256 and installer behavior.
3. Build a plugin compatibility matrix against that exact FTLC version. Replace stub-only claims with real compiler integration tests.
4. Package the four providers through a deterministic plugin manifest; reject duplicate provider names and missing files.
5. Integrate FSM, SAT, cost and CSV examples into the thought driver with explicit capability discovery. Do not automatically expose providers to model-generated code without policy checks.
6. Integrate Phys-cache only after key completeness, atomic writes, corruption handling, concurrent writers and invalidation are tested.
7. Harden the compiler runner as an untrusted-code boundary. Textual policy screening is not a sandbox. Retain container/VM isolation, non-root execution, resource limits, no runner network, and fail-closed behavior.
8. Pin the upstream compiler and base image by digest; make installation inspectable and reproducible. Add native Linux and Docker build/smoke workflows.
9. Run end-to-end tests with the real FTLC binary and each provider. Record exact commands, outputs, platform and artifact hashes.
10. Publish installation/uninstallation/rollback instructions only after they have been exercised.

## Acceptance gates

- Real FTLC version and artifact digest pinned and verified.
- All four provider plugins compile and run against the pinned real FTLC API.
- Positive and negative FSM, SAT, cost and CSV fixtures tested.
- SAT proof output is checked against independent expected results; no claim that a complexity bound is true merely because the cost table is internally consistent.
- Phys-cache cold build, warm hit, dependency invalidation, compiler-version invalidation, corruption and concurrent-access tests pass.
- Thought driver compile/run/think paths pass against real FTLC.
- Appliance image builds; Compose starts; gateway authentication and runner isolation smoke tests pass.
- Installer/uninstaller/rollback exercised on a clean supported Linux host.
- No green verification status without a durable verification record.

## Evidence status at branch creation

- Repository tree/README/license inventory: **INSPECTED** at the SHAs above.
- Plugin source inspection: **PARTIAL**; representative provider source and integration entry points inspected.
- Real FTLC provider integration: **NOT RUN**.
- Docker build / Compose runtime: **NOT RUN**.
- Native Linux installation: **NOT RUN**.
- End-to-end seven-repository acceptance: **NOT RUN**.
- No source code has been copied or rewritten in this phase.

## Safety and change policy

Untrusted model output is data until explicitly approved for compilation. Compilation is not permission to execute. Denied operations must have no side effects. Cache integrity is not semantic correctness. Do not treat stub tests as real compiler integration. Do not silently fall back from real FTLC to g++ and report equivalent coverage. Preserve upstream attribution and license files. Work on feature branches; no force-push; no direct main commits; do not merge with failed or missing required checks.
