"""Безопасный запуск локальных AVD-тестов (INFRA-005).

Все команды установки APK и инструментального тестирования адресуются только
однозначно выбранному эмулятору (avd_guard). ANDROID_SERIAL задаётся явно, чтобы
Gradle/UTP не задействовал другие подключённые устройства. Физические устройства
не выбираются ни при каких условиях.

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
import os
import subprocess
import sys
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

    try:
        target = avd_guard.resolve_target(args.adb, args.serial)
    except avd_guard.GuardError as error:
        print("ОТКАЗ:", error, file=sys.stderr)
        return 2
    print("Целевой эмулятор:", target)
    env = dict(os.environ, ANDROID_SERIAL=target)
    adb = [args.adb, "-s", target]

    debug_apk = ROOT / "app/build/outputs/apk/debug/app-debug.apk"
    test_apk = ROOT / "app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk"
    for apk in (debug_apk, test_apk):
        if not apk.is_file():
            print(f"APK не собран: {apk}", file=sys.stderr)
            return 2
        result = run(adb + ["install", "-r", str(apk)], env=env)
        if result.returncode != 0:
            return result.returncode

    if args.install_only:
        return 0

    if args.instrument:
        result = run(adb + ["shell", "am", "instrument", "-w", "-r", "-e", "class",
                            args.instrument,
                            "org.adaptivedpi.android.test/androidx.test.runner.AndroidJUnitRunner"],
                     env=env)
        return result.returncode

    if args.connected:
        filter_proc = subprocess.run(
            [sys.executable, str(ROOT / ".github/scripts/verify-android-test-results.py"), "--filter"],
            capture_output=True, text=True, env=env)
        test_filter = filter_proc.stdout.strip()
        gradle = [str(ROOT / ("gradlew.bat" if os.name == "nt" else "gradlew")),
                  "--no-daemon", ":app:connectedDebugAndroidTest",
                  "-Pandroid.injected.androidTest.leaveApksInstalledAfterRun=true",
                  f"-Pandroid.testInstrumentationRunnerArguments.class={test_filter}",
                  f"-Pandroid.testInstrumentationRunnerArguments.transportTarget={args.transport_target}"]
        if args.transport_cert:
            gradle.append(f"-Pandroid.testInstrumentationRunnerArguments.transportCertificate={args.transport_cert}")
        if args.fixture_required:
            gradle.append("-Pandroid.testInstrumentationRunnerArguments.requireTransportFixture=true")
        result = run(gradle, env=env, cwd=str(ROOT))
        return result.returncode

    print("Укажите --install-only, --instrument или --connected", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
