"""Защита выбора целевого устройства для локальных AVD-тестов (INFRA-005).

Гарантирует, что установка APK и инструментальные тесты выполняются только на
однозначно выбранном эмуляторе. Физические устройства никогда не выбираются и не
используются как запасной вариант. Логика выбора отделена от ввода-вывода и
покрывается тестами с подставным ADB и синтетическими идентификаторами.
"""

import subprocess


class GuardError(RuntimeError):
    """Нарушение условий безопасного выбора устройства."""


def parse_devices(text):
    """Разбирает вывод `adb devices -l` в список (serial, state)."""
    devices = []
    lines = text.splitlines()
    for line in lines[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        serial = parts[0]
        state = parts[1] if len(parts) > 1 else ""
        devices.append((serial, state))
    return devices


def is_emulator_serial(serial):
    return serial.startswith("emulator-")


def emulator_props_ok(props):
    """Свойства, подтверждающие, что устройство — эмулятор Android."""
    return props.get("ro.kernel.qemu") == "1" or props.get("ro.boot.qemu") == "1"


def select_emulator(devices, props_lookup, requested=None):
    """Выбирает единственный подключённый эмулятор или явно запрошенный.

    devices: список (serial, state); props_lookup(serial) -> dict свойств.
    Бросает GuardError, если эмулятор не выбран однозначно или не подтверждён.
    """
    ready = [serial for serial, state in devices if state == "device"]
    emulators = [serial for serial in ready if is_emulator_serial(serial)]
    if requested is not None:
        if requested not in emulators:
            raise GuardError(
                f"запрошенное устройство {requested} не является подключённым эмулятором; "
                "физические устройства не допускаются")
        target = requested
    else:
        if not emulators:
            raise GuardError("нет подключённых эмуляторов; физические устройства не используются")
        if len(emulators) > 1:
            raise GuardError("подключено несколько эмуляторов; укажите --serial явно")
        target = emulators[0]
    props = props_lookup(target)
    if not emulator_props_ok(props):
        raise GuardError(
            f"{target}: свойства не подтверждают эмулятор (ro.kernel.qemu/ro.boot.qemu != 1)")
    return target


def adb_devices(adb):
    result = subprocess.run([adb, "devices", "-l"], capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise GuardError(f"adb devices завершился с кодом {result.returncode}")
    return parse_devices(result.stdout)


def adb_props(adb, serial):
    props = {}
    for key in ("ro.kernel.qemu", "ro.boot.qemu"):
        result = subprocess.run([adb, "-s", serial, "shell", "getprop", key],
                                capture_output=True, text=True, timeout=30)
        props[key] = result.stdout.strip()
    return props


def resolve_target(adb, requested=None):
    devices = adb_devices(adb)
    return select_emulator(devices, lambda serial: adb_props(adb, serial), requested)
