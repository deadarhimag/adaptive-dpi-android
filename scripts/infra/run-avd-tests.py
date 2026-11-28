"""Безопасный запуск локальных AVD-тестов (INFRA-005).

Все команды установки APK и инструментального тестирования адресуются только
однозначно выбранному эмулятору (avd_guard). ANDROID_SERIAL задаётся явно на всех
путях исполнения, чтобы Gradle/UTP не задействовал другие подключённые устройства.
Физические устройства не выбираются ни при каких условиях.

Валидация режимов, наличия APK и получение фильтра тестов выполняются ДО любых
операций, изменяющих состояние устройства. Итоговый результат определяется по
фактическим результатам тестов (XML/вывод инструментации), а не только по коду
завершения внешнего процесса.

Ограничение: защита действует только для запусков через этот скрипт. Прямой запуск
gradlew/adb вне скрипта не запрещается системно; там ANDROID_SERIAL и выбор
устройства нужно задавать вручную.

Запуск:
  python scripts/infra/run-avd-tests.py --serial emulator-5554 --connected \
      --transport-target 10.0.2.2 --transport-cert <base64 DER> [--fixture-required]
  python scripts/infra/run-avd-tests.py --serial emulator-5554 --install-only
  python scripts/infra/run-avd-tests.py --serial emulator-5554 \
      --instrument org.adaptivedpi.android.SafFixtureInstrumentedTest

Фикстура транспорта (scripts/transport-fixture.py) для --connected запускается
отдельно; скрипт её не поднимает и не трогает сеть хоста.
"""

import argparse
import datetime
import importlib.util
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import avd_guard

ROOT = Path(__file__).resolve().parents[2]


def default_adb():
    home = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if home:
        candidate = Path(home) / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
        if candidate.is_file():
            return str(candidate)
    return "adb"


def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd))
    return subprocess.run(cmd, **kw)


def instrumentation_ok(text):
    """Успех инструментации по выводу: реально выполненные тесты, без кодов ошибок."""
    match = re.search(r"OK \((\d+) tests?\)", text)
    if not match or int(match.group(1)) < 1:
        return False
    for bad in ("INSTRUMENTATION_STATUS_CODE: -1", "INSTRUMENTATION_STATUS_CODE: -2",
                "INSTRUMENTATION_STATUS_CODE: -3", "Error in", "FAILURES"):
        if bad in text:
            return False
    return True


def _expected_cases():
    """Ожидаемый набор базовых тестов — из проектного валидатора (единый источник)."""
    path = ROOT / ".github/scripts/verify-android-test-results.py"
    spec = importlib.util.spec_from_file_location("verify_android_test_results", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    classes = {**mod.CLASSES, mod.DIAGNOSTICS_CLASS: mod.DIAGNOSTICS_METHODS}
    return {(klass, method) for klass, methods in classes.items() for method in methods}


def connected_results_ok(results_dir, since=None):
    """Итог по XML: полный ожидаемый набор, без ошибок/пропусков, реально выполненные,
    принадлежащие текущему запуску (timestamp не старше since)."""
    xmls = list(Path(results_dir).rglob("TEST-*.xml"))
    if not xmls:
        return False
    cases = set()
    for path in xmls:
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError:
            return False
        for suite in root.iter("testsuite"):
            if any(int(suite.get(key, "0")) for key in ("failures", "errors", "skipped")):
                return False
            if since is not None:
                stamp = suite.get("timestamp")
                if not stamp:
                    return False
                try:
                    moment = datetime.datetime.fromisoformat(stamp)
                except ValueError:
                    return False
                if moment < since - datetime.timedelta(seconds=5):
                    return False
        for case in root.iter("testcase"):
            key = (case.get("classname"), case.get("name"))
            if key in cases or any(case.find(tag) is not None
                                   for tag in ("failure", "error", "skipped")):
                return False
            cases.add(key)
    if not cases:
        return False
    return cases == _expected_cases()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", help="явный serial эмулятора (emulator-<порт>)")
    parser.add_argument("--adb", default=default_adb())
    parser.add_argument("--install-only", action="store_true")
    parser.add_argument("--instrument", help="класс инструментального теста для adb am instrument")
    parser.add_argument("--connected", action="store_true",
                        help="базовый набор через gradlew :app:connectedDebugAndroidTest")
    parser.add_argument("--transport-target", default="10.0.2.2")
    parser.add_argument("--transport-cert", help="base64 DER сертификата фикстуры")
    parser.add_argument("--fixture-required", action="store_true")
    args = parser.parse_args(argv)

    # 1. Валидация режимов до любых операций с устройством.
    modes = [args.install_only, bool(args.instrument), args.connected]
    if sum(modes) != 1:
        print("ОТКАЗ: укажите ровно один режим: --install-only, --instrument или --connected",
              file=sys.stderr)
        return 2

    # 2. Фильтр тестов для --connected — до установки APK.
    test_filter = None
    if args.connected:
        filter_proc = subprocess.run(
            [sys.executable, str(ROOT / ".github/scripts/verify-android-test-results.py"), "--filter"],
            capture_output=True, text=True)
        test_filter = filter_proc.stdout.strip()
        if filter_proc.returncode != 0 or not test_filter:
            print("ОТКАЗ: не получен фильтр инструментальных тестов "
                  f"(rc={filter_proc.returncode})", file=sys.stderr)
            return 2

    # 3. Наличие всех необходимых APK до установки первого.
    debug_apk = ROOT / "app/build/outputs/apk/debug/app-debug.apk"
    test_apk = ROOT / "app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk"
    for apk in (debug_apk, test_apk):
        if not apk.is_file():
            print(f"ОТКАЗ: APK не собран: {apk}", file=sys.stderr)
            return 2

    # 4. Выбор эмулятора (только чтение состояния adb).
    try:
        target = avd_guard.resolve_target(args.adb, args.serial)
    except avd_guard.GuardError as error:
        print("ОТКАЗ:", error, file=sys.stderr)
        return 2
    print("Целевой эмулятор:", target)
    env = dict(os.environ, ANDROID_SERIAL=target)
    adb = [args.adb, "-s", target]

    # 5. Установка только на выбранный эмулятор.
    for apk in (debug_apk, test_apk):
        result = run(adb + ["install", "-r", str(apk)], env=env)
        if result.returncode != 0:
            return result.returncode

    if args.install_only:
        return 0

    if args.instrument:
        result = run(adb + ["shell", "am", "instrument", "-w", "-r", "-e", "class",
                            args.instrument,
                            "org.adaptivedpi.android.test/androidx.test.runner.AndroidJUnitRunner"],
                     env=env, capture_output=True, text=True)
        print(result.stdout)
        if result.returncode != 0 or not instrumentation_ok(result.stdout):
            print("ОТКАЗ: инструментальные тесты не подтверждены как успешные", file=sys.stderr)
            return 1
        return 0

    # args.connected
    gradle = [str(ROOT / ("gradlew.bat" if os.name == "nt" else "gradlew")),
              "--no-daemon", ":app:connectedDebugAndroidTest",
              "-Pandroid.injected.androidTest.leaveApksInstalledAfterRun=true",
              f"-Pandroid.testInstrumentationRunnerArguments.class={test_filter}",
              f"-Pandroid.testInstrumentationRunnerArguments.transportTarget={args.transport_target}"]
    if args.transport_cert:
        gradle.append(f"-Pandroid.testInstrumentationRunnerArguments.transportCertificate={args.transport_cert}")
    if args.fixture_required:
        gradle.append("-Pandroid.testInstrumentationRunnerArguments.requireTransportFixture=true")
    since = datetime.datetime.now()
    result = run(gradle, env=env, cwd=str(ROOT))
    results_dir = ROOT / "app/build/outputs/androidTest-results/connected"
    if result.returncode != 0 or not connected_results_ok(results_dir, since):
        print("ОТКАЗ: connected-набор не подтверждён как успешный по XML-отчётам",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
