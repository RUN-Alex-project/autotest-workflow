# C13 Hypium UI baseline

Status: `DISCOVERY_READY`, `BUILD_NOT_VERIFIED`, `DEVICE_NOT_VERIFIED`,
`L3_NOT_RUN`

## Scope

This baseline records one real OpenHarmony standard-system Hypium UI case from
`test/xts/acts/testfwk/uitest`. It is evidence for static discovery and for the
`hypium_ui` adapter contract. It is not a build, installation, device, or UI
acceptance result.

The authoritative tracked reference and supporting evidence are:

```text
tests/fixtures/hypium/reference/
tests/fixtures/hypium/reference-evidence/
```

The original bounded capture remains under
`.hi-super-dev/sdd/evidence/2026-11-24/c13/reference/` for audit history only;
tests do not depend on that local path.

The copy has no Git metadata of its own. Its execution identity is therefore:

```text
UNKNOWN-REFERENCE-SOURCES-NO-GIT
```

The original bounded source revision is recorded separately and must not be
treated as local Git HEAD:

```text
37cc613a2dfb0d5517bd03f9483f767d6f5eddea
```

## Frozen case

| Fact | Value |
|---|---|
| Describe suite | `uitestUiWindowTest` |
| Case item | `testApi9_UiWindow_getBundleName` |
| Case node | `uitestUiWindowTest#testApi9_UiWindow_getBundleName` |
| Source | `test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/test/UitestUiWindow.test.ets` |
| Hypium dependency | `@ohos/hypium` `1.0.11` |
| Bundle | `com.uitest.acts` |
| Test module | `entry_test` |
| TestAbility | `TestAbility` |
| On-device TestRunner | `OpenHarmonyTestRunner` |
| Framework route | `hypium` |
| Execution route | `UiDriver+hdc` |
| xDevice driver type | `OHJSUnitTest` |
| Result report convention | `reports/<run-id>/result/entry_test.xml` |

The selected case creates a `Driver`, calls
`findWindow({ bundleName: 'com.uitestScene.acts' })`, reads
`window.getBundleName()`, and asserts that the returned value is
`com.uitestScene.acts`. The enum-only and Hilog samples do not satisfy this UI
operation requirement.

## Configuration evidence

The module configuration names `entry_test`, declares `TestAbility`, and keeps
the test source under `entry/src/ohosTest`.

`Test.json` supplies:

- `driver.type = OHJSUnitTest`;
- bundle `com.uitest.acts`;
- module `entry_test`;
- test timeout and shell timeout;
- `uitest dumpLayout` in the ShellKit setup;
- install artifacts `ActsUiTest.hap`, `ActsUiTestScene.hap`, and
  `ActsUiTestEntry.hap`.

`BUILD.gn` defines `ActsUiTest` and its `ActsUiTestEntry` dependency.
`OpenHarmonyTestRunner` starts `TestAbility`, and `TestAbility` imports Hypium
and invokes `Hypium.hypiumTest`.

The xDevice implementation evidence is the real
`test/testfwk/xdevice/plugins/ohos/src/ohos/drivers/oh_jsunit_driver.py`,
including `OHJSUnitTestDriver`, `OHJSUnitTestRunner`, and the result path
construction under `reports/<run-id>/result/<module>.xml`.

## Real command and artifact contracts

The only accepted L3 command grammar is:

```text
python -m xdevice run acts -l ActsUiTest \
  -ta class:uitestUiWindowTest#testApi9_UiWindow_getBundleName \
  -sn <validated-device-sn> -rp <run-id>
```

`-l` and `-tc` are mutually exclusive. Device selection uses `-sn`; `-d` is not
part of this contract. The result XML is rooted under
`reports/<run-id>/result/`, and the L3 plan also declares stdout, stderr, task
logs, the HAP build manifest, the HAP manifest, and the raw `dumpLayout`
capture.

The L2 command is the real OpenHarmony entry:

```text
./build.sh --product-name <approved-product> --build-target ActsUiTest
```

The script must be the real `build.sh` bytes inside an isolated build root. No
wrapper or `--product`, `--target`, `--output-root`, or `--sdk-fingerprint`
argument is accepted. HAP records are produced after the build and carried
forward through a build manifest.

The captured xDevice XML shape has no required root `skipped` attribute. A
successful selected case has `status="run"` and `result="completed"`; failures,
errors, disabled, ignored, unavailable, and skipped outcomes are rejected.

The raw ShellKit `uitest dumpLayout` payload has `attributes` and `children`,
with `attributes.bundleName` on window nodes. Run, device, case, source hash,
query, observation, and assertion bindings live in a separate capture manifest.

## Current hashes

All hashes are lowercase SHA-256 of the bytes in the bounded reference copy.

| File | SHA-256 |
|---|---|
| `test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/test/UitestUiWindow.test.ets` | `7062bf7925a26f806568a2938cece424556fedc2cecdc03b335a6af4a78e48f5` |
| `test/xts/acts/testfwk/uitest/oh-package.json5` | `fcda7e9839ea8c8b37527109b2684554b9067de4b7e7f787522ecc9d334ca234` |
| `test/xts/acts/testfwk/uitest/BUILD.gn` | `aa439f3fd3525474d777519df0659d76fe355ea04f055d7b8d46ba6a509b9946` |
| `test/xts/acts/testfwk/uitest/Test.json` | `5b785334cad3931143295c509b66cd4a6526904648b413ea8fc42921fa402234` |
| `test/xts/acts/testfwk/uitest/entry/src/ohosTest/module.json5` | `03014f8f98572669bb6cae7fdc1b0def868694f556c94946d3ee4fd4191dad43` |
| `test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/testability/TestAbility.ets` | `e2c891e8deb83eb912cb3302810b257fdfb5bce68f4ba72b52790131d3b63d33` |
| `test/xts/acts/testfwk/uitest/entry/src/ohosTest/ets/testrunner/OpenHarmonyTestRunner.ts` | `0e5dcbe2d8d6171cca4bb1d02d8f5234e0977ede367811f95aacc3013d3db779` |
| `test/testfwk/xdevice/plugins/ohos/src/ohos/drivers/oh_jsunit_driver.py` | `5d339ccb24221a3e58e218c5cbb6e375283584aa9e249bed9b7989ab9a07898c` |

## Adapter boundary

Static discovery may be `ready` only when the exact case node, source hash,
Hypium dependency, module configuration, TestAbility/runner, `BUILD.gn`,
`Test.json`, `OHJSUnitTest`, and xDevice driver evidence are present.

Static discovery does not imply:

- an approved standard-system product or SDK;
- matching signing and permission configuration;
- a successful HAP build;
- three current HAP byte sets;
- an authorized device or hdc transport;
- a completed xDevice run;
- a safe xDevice result XML;
- a current `dumpLayout` UI observation.

The six blocking input codes are:

```text
hypium_product_sdk
hypium_signing_permission_config
hypium_build_artifacts
hypium_device
hypium_hdc_transport
hypium_result_backend
```

No L2 build command or L3 device command may be emitted unless its own inputs
exist. A build result alone, an exit code of zero, console output, a screenshot,
or a self-reported backend status never proves this UI case passed.

## Explicitly not run

No HAP build, SDK installation, hdc invocation, device access, HAP
installation, UI action, screenshot, CV610 execution, or OpenHarmony runtime
test was performed.

The real build, device, and L3 status remains `NOT_RUN`.
