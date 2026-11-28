"""Негативные тесты защиты выбора устройства (INFRA-005).

Подставной ADB и синтетические идентификаторы; физическое устройство не
задействуется. Проверяется, что установка/тесты невозможны без однозначно
выбранного эмулятора и что физические устройства никогда не выбираются.
"""

import importlib.util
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
