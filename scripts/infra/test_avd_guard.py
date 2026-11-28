"""Негативные тесты защиты выбора устройства (INFRA-005).

Подставной ADB и синтетические идентификаторы; физическое устройство не
задействуется. Проверяется, что установка/тесты невозможны без однозначно
выбранного эмулятора и что физические устройства никогда не выбираются.
"""

import importlib.util
import datetime
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, _HERE / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guard = _load("avd_guard", "avd_guard.py")
runner = _load("run_avd_tests", "run-avd-tests.py")
runner.avd_guard = guard  # единый экземпляр модуля: классы GuardError совпадают

EMU = "emulator-5554"
EMU2 = "emulator-5556"
PHYS = "R58M123ABC"
PHYS_WIFI = "192.0.2.10:38459"

DEVICES_MIXED = f"List of devices attached\n{EMU}\tdevice product:model\n{PHYS}\tdevice product:model\n"
DEVICES_PHYS_ONLY = f"List of devices attached\n{PHYS}\tdevice\n{PHYS_WIFI}\tdevice\n"
DEVICES_TWO_EMU = f"List of devices attached\n{EMU}\tdevice\n{EMU2}\tdevice\n"
DEVICES_EMU_ONLY = f"List of devices attached\n{EMU}\tdevice\n"


def props_emu(serial):
    return {"ro.kernel.qemu": "1", "ro.boot.qemu": "1"}


def props_phys(serial):
    return {"ro.kernel.qemu": "0", "ro.boot.qemu": "0"}


def test_parse_devices():
    devices = guard.parse_devices(DEVICES_MIXED)
    assert (EMU, "device") in devices and (PHYS, "device") in devices


def test_single_emulator_selected():
    assert guard.select_emulator(guard.parse_devices(DEVICES_EMU_ONLY), props_emu) == EMU


def test_physical_only_refused():
    with pytest.raises(guard.GuardError):
        guard.select_emulator(guard.parse_devices(DEVICES_PHYS_ONLY), props_phys)


def test_mixed_selects_emulator_not_physical():
    assert guard.select_emulator(guard.parse_devices(DEVICES_MIXED), props_emu) == EMU


def test_requested_physical_refused():
    with pytest.raises(guard.GuardError):
        guard.select_emulator(guard.parse_devices(DEVICES_MIXED), props_emu, requested=PHYS)


def test_requested_emulator_ok():
    assert guard.select_emulator(guard.parse_devices(DEVICES_MIXED), props_emu,
                                 requested=EMU) == EMU


def test_ambiguous_emulators_refused():
    with pytest.raises(guard.GuardError):
        guard.select_emulator(guard.parse_devices(DEVICES_TWO_EMU), props_emu)


def test_spoofed_serial_without_qemu_props_refused():
    with pytest.raises(guard.GuardError):
        guard.select_emulator(guard.parse_devices(DEVICES_EMU_ONLY), props_phys)


def test_offline_emulator_not_selected():
    text = f"List of devices attached\n{EMU}\toffline\n"
    with pytest.raises(guard.GuardError):
        guard.select_emulator(guard.parse_devices(text), props_emu)


def test_resolve_target_with_fake_adb(monkeypatch):
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)

        class R:
            returncode = 0
            stdout = DEVICES_MIXED if "devices" in cmd else "1\n"
        return R()
    monkeypatch.setattr(guard.subprocess, "run", fake_run)
    assert guard.resolve_target("fakeadb") == EMU
    assert all("-s" not in c or c[c.index("-s") + 1] == EMU for c in calls if "-s" in c)


def test_runner_refuses_without_emulator(monkeypatch, capsys):
    def refuse(adb, requested=None):
        raise guard.GuardError("нет подключённых эмуляторов")
    monkeypatch.setattr(runner.avd_guard, "resolve_target", refuse)
    rc = runner.main(["--install-only"])
    assert rc == 2
    assert "ОТКАЗ" in capsys.readouterr().err


def test_runner_never_targets_physical(monkeypatch):
    selected = []

    def fake_resolve(adb, requested=None):
        # имитируем подключённый только физический аппарат
        return guard.select_emulator(guard.parse_devices(DEVICES_PHYS_ONLY), props_phys, requested)
    monkeypatch.setattr(runner.avd_guard, "resolve_target", fake_resolve)
    rc = runner.main(["--install-only"])
    assert rc == 2
    assert not selected


FILTER = "org.adaptivedpi.android.BuildAndDiagnosticsUiTest"


def setup_runner(tmp_path, monkeypatch, with_apk=True, filter_rc=0, filter_out=FILTER,
                 gradle_rc=0, xml_failures=0, xml_skipped=0, xml_stale=False,
                 xml_partial=False, instrument_out="OK (1 test)"):
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    validator_src = Path(__file__).resolve().parents[2] / ".github/scripts/verify-android-test-results.py"
    validator_dst = tmp_path / ".github/scripts/verify-android-test-results.py"
    validator_dst.parent.mkdir(parents=True, exist_ok=True)
    validator_dst.write_text(validator_src.read_text(encoding="utf-8"), encoding="utf-8")
    if with_apk:
        for rel in ("app/build/outputs/apk/debug/app-debug.apk",
                    "app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk"):
            p = tmp_path / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"PK\x03\x04stub")
    monkeypatch.setattr(runner.avd_guard, "resolve_target", lambda adb, requested=None: EMU)
    calls = []

    def fake_run(cmd, **kw):
        calls.append((list(cmd), kw))

        class R:
            returncode = 0
            stdout = ""
            stderr = ""
        r = R()
        if "--filter" in cmd:
            r.returncode = filter_rc
            r.stdout = filter_out
        elif "am" in cmd and "instrument" in cmd:
            r.stdout = instrument_out
        elif any("connectedDebugAndroidTest" in str(c) for c in cmd):
            r.returncode = gradle_rc
            res = tmp_path / "app/build/outputs/androidTest-results/connected/debug"
            res.mkdir(parents=True, exist_ok=True)
            cases = sorted(runner._expected_cases())
            if xml_partial:
                cases = cases[:1]
            stamp = datetime.datetime.now()
            if xml_stale:
                stamp -= datetime.timedelta(hours=1)
            body = "".join(f'<testcase classname="{k}" name="{m}"/>' for k, m in cases)
            (res / "TEST-x.xml").write_text(
                f'<testsuite tests="{len(cases)}" failures="{xml_failures}" errors="0" '
                f'skipped="{xml_skipped}" timestamp="{stamp.isoformat(timespec="seconds")}">'
                f'{body}</testsuite>', encoding="utf-8")
        return r
    monkeypatch.setattr(runner.subprocess, "run", fake_run)
    return calls


def _installs(calls):
    return [c for c, kw in calls if "install" in c]


def test_runner_no_mode_no_install(tmp_path, monkeypatch):
    calls = setup_runner(tmp_path, monkeypatch)
    assert runner.main([]) == 2
    assert not _installs(calls)


def test_runner_two_modes_no_install(tmp_path, monkeypatch):
    calls = setup_runner(tmp_path, monkeypatch)
    assert runner.main(["--install-only", "--connected"]) == 2
    assert not _installs(calls)


def test_runner_missing_apk_no_install(tmp_path, monkeypatch):
    calls = setup_runner(tmp_path, monkeypatch, with_apk=False)
    assert runner.main(["--install-only"]) == 2
    assert not _installs(calls)


def test_runner_filter_failure_aborts_before_install(tmp_path, monkeypatch):
    calls = setup_runner(tmp_path, monkeypatch, filter_rc=1)
    assert runner.main(["--connected"]) == 2
    assert not _installs(calls)


def test_runner_filter_empty_aborts_before_install(tmp_path, monkeypatch):
    calls = setup_runner(tmp_path, monkeypatch, filter_out="")
    assert runner.main(["--connected"]) == 2
    assert not _installs(calls)


def test_runner_connected_checks_xml_not_just_rc(tmp_path, monkeypatch):
    setup_runner(tmp_path, monkeypatch, gradle_rc=0, xml_failures=1)
    assert runner.main(["--connected"]) == 1


def test_runner_connected_success(tmp_path, monkeypatch):
    setup_runner(tmp_path, monkeypatch, gradle_rc=0, xml_failures=0)
    assert runner.main(["--connected"]) == 0


def test_runner_instrument_checks_output(tmp_path, monkeypatch):
    setup_runner(tmp_path, monkeypatch, instrument_out="Error in someTest\nINSTRUMENTATION_CODE: -1")
    assert runner.main(["--instrument", "org.adaptivedpi.android.X"]) == 1


def test_runner_android_serial_on_all_paths(tmp_path, monkeypatch):
    calls = setup_runner(tmp_path, monkeypatch)
    assert runner.main(["--install-only"]) == 0
    for cmd, kw in calls:
        if "install" in cmd:
            assert kw.get("env", {}).get("ANDROID_SERIAL") == EMU
            assert cmd[cmd.index("-s") + 1] == EMU


def test_runner_connected_rejects_all_skipped(tmp_path, monkeypatch):
    setup_runner(tmp_path, monkeypatch, xml_skipped=45)
    assert runner.main(["--connected"]) == 1


def test_runner_connected_rejects_partial_set(tmp_path, monkeypatch):
    setup_runner(tmp_path, monkeypatch, xml_partial=True)
    assert runner.main(["--connected"]) == 1


def test_runner_connected_rejects_stale_xml(tmp_path, monkeypatch):
    setup_runner(tmp_path, monkeypatch, xml_stale=True)
    assert runner.main(["--connected"]) == 1


def test_instrumentation_rejects_zero_tests():
    assert runner.instrumentation_ok("OK (0 tests)") is False


def test_instrumentation_accepts_real_tests():
    assert runner.instrumentation_ok("OK (1 test)") is True


def test_connected_results_ok_full_fresh(tmp_path):
    res = tmp_path / "connected"
    res.mkdir()
    cases = sorted(runner._expected_cases())
    body = "".join(f'<testcase classname="{k}" name="{m}"/>' for k, m in cases)
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    (res / "TEST-x.xml").write_text(
        f'<testsuite tests="{len(cases)}" failures="0" errors="0" skipped="0" '
        f'timestamp="{stamp}">{body}</testsuite>', encoding="utf-8")
    assert runner.connected_results_ok(res, datetime.datetime.now()) is True


def test_connected_results_ok_rejects_unrelated_single(tmp_path):
    res = tmp_path / "connected"
    res.mkdir()
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    (res / "TEST-x.xml").write_text(
        f'<testsuite tests="1" failures="0" errors="0" skipped="0" timestamp="{stamp}">'
        f'<testcase classname="com.other.SomeTest" name="unrelated"/></testsuite>',
        encoding="utf-8")
    assert runner.connected_results_ok(res, datetime.datetime.now()) is False
