"""Проверяет готовность рабочей среды к сборке и исследованиям adaptive-dpi-android.

Ищет инструменты в PATH и стандартных расположениях, сверяет версии с требованиями
проекта (README.md) и пишет машиночитаемый JSON-отчёт. Не устанавливает и не изменяет
компоненты. Повторный запуск безопасен.

Запуск: python scripts/infra/check-environment.py [--report путь.json] [--strict]
Код возврата: 0 — обязательные компоненты готовы; 1 — есть отсутствующие обязательные.
С флагом --strict отсутствующие рекомендуемые компоненты тоже дают код 1.
"""

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IS_WINDOWS = platform.system() == "Windows"


def run(command):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return (result.stdout + result.stderr).strip()


def find_tool(name, extra_dirs=()):
    found = shutil.which(name)
    if found:
        return found
    for directory in extra_dirs:
        candidate = Path(directory) / (name + (".exe" if IS_WINDOWS else ""))
        if candidate.exists():
            return str(candidate)
    return None


def sdk_root():
    for variable in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        value = os.environ.get(variable)
        if value and Path(value).exists():
            return Path(value)
    local = ROOT / "local.properties"
    if local.exists():
        for line in local.read_text(encoding="utf-8").splitlines():
            if line.startswith("sdk.dir="):
                path = Path(line.split("=", 1)[1].replace("\\:", ":").replace("\\\\", "\\"))
                if path.exists():
                    return path
    default = Path.home() / "AppData/Local/Android/Sdk" if IS_WINDOWS else Path.home() / "Android/Sdk"
    return default if default.exists() else None


def first_version(text, pattern):
    if not text:
        return None
    match = re.search(pattern, text)
    return match.group(1) if match else None


def check_java():
    java = find_tool("java")
    text = run([java, "-version"]) if java else None
    version = first_version(text, r'version "([\d.]+)')
    major = int(version.split(".")[0]) if version else None
    ok = major is not None and major >= 17
    return {"status": "PASS" if ok else "FAIL", "path": java, "version": version,
            "requirement": "JDK 17+ (проект использует toolchain 17)"}


def check_git():
    git = find_tool("git")
    version = first_version(run([git, "--version"]) if git else None, r"(\d+\.\d+\.\d+)")
    return {"status": "PASS" if git else "FAIL", "path": git, "version": version}


def check_python():
    version = platform.python_version()
    major, minor = map(int, version.split(".")[:2])
    ok = (major, minor) >= (3, 10)
    return {"status": "PASS" if ok else "FAIL", "path": sys.executable,
            "version": version, "requirement": "Python 3.10+"}


def check_sdk():
    root = sdk_root()
    details = {"root": str(root) if root else None}
    if not root:
        return {"status": "FAIL", **details, "reason": "SDK не найден (ANDROID_HOME/local.properties)"}
    platforms = sorted(p.name for p in (root / "platforms").glob("android-*"))
    build_tools = sorted(p.name for p in (root / "build-tools").iterdir()) if (root / "build-tools").exists() else []
    ndk = sorted(p.name for p in (root / "ndk").iterdir()) if (root / "ndk").exists() else []
    local = ROOT / "local.properties"
    ndk_dir = None
    if local.exists():
        for line in local.read_text(encoding="utf-8").splitlines():
            if line.startswith("ndk.dir="):
                ndk_dir = line.split("=", 1)[1].replace("\\:", ":").replace("\\\\", "\\")
    if ndk_dir and Path(ndk_dir).exists():
        ndk.append(Path(ndk_dir).name + " (ndk.dir)")
    adb = find_tool("adb", [str(root / "platform-tools")])
    adb_version = first_version(run([adb, "version"]) if adb else None, r"Version ([\d.]+-[\d]+)")
    has_platform = "android-36" in platforms
    has_bt = "35.0.0" in build_tools
    has_ndk = any("28.2.13676358" in entry for entry in ndk)
    ok = has_platform and has_bt and has_ndk and adb
    return {"status": "PASS" if ok else "FAIL", **details, "platforms": platforms,
            "build_tools": build_tools, "ndk": ndk, "adb": adb, "adb_version": adb_version,
            "requirement": "platforms;android-36, build-tools;35.0.0, ndk;28.2.13676358, platform-tools"}


def check_simple(name, pattern, required=True, extra_dirs=()):
    tool = find_tool(name, extra_dirs)
    text = run([tool, "--version"]) if tool else None
    version = first_version(text, pattern) if text else None
    status = "PASS" if tool else ("FAIL" if required else "MISSING")
    return {"status": status, "path": tool, "version": version or (text.splitlines()[0] if text else None)}


def check_gradle_wrapper():
    wrapper = ROOT / ("gradlew.bat" if IS_WINDOWS else "gradlew")
    props = ROOT / "gradle/wrapper/gradle-wrapper.properties"
    version = None
    if props.exists():
        match = re.search(r"gradle-([\d.]+)-", props.read_text(encoding="utf-8"))
        version = match.group(1) if match else None
    return {"status": "PASS" if wrapper.exists() else "FAIL", "path": str(wrapper), "version": version}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="путь JSON-отчёта")
    parser.add_argument("--strict", action="store_true", help="рекомендуемые компоненты тоже обязательны")
    args = parser.parse_args()

    checks = {
        "java": check_java(),
        "git": check_git(),
        "python": check_python(),
        "android_sdk": check_sdk(),
        "gradle_wrapper": check_gradle_wrapper(),
        "openssl": check_simple("openssl", r"OpenSSL ([\d.]+\w*)", required=False,
                                extra_dirs=["C:\\Program Files\\Git\\usr\\bin"] if IS_WINDOWS else []),
    }
    recommended = {"cc": r"([\d.]+)", "make": r"([\d.]+)", "cmake": r"([\d.]+)",
                   "ninja": r"([\d.]+)", "tcpdump": r"([\d.]+)", "tshark": r"([\d.]+)",
                   "iperf3": r"([\d.]+)"}
    for name, pattern in recommended.items():
        checks[name] = check_simple(name, pattern, required=False)

    required_ok = all(c["status"] == "PASS" for c in checks.values()
                      if c["status"] != "MISSING") and not any(
        c["status"] == "FAIL" for c in checks.values())
    missing_recommended = [name for name, c in checks.items() if c["status"] == "MISSING"]
    report = {
        "schema": 1,
        "host_platform": platform.system(),
        "project_root": str(ROOT),
        "checks": checks,
        "missing_recommended": missing_recommended,
        "required_ready": required_ok,
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for name, check in checks.items():
        print(f"{check['status']:7} {name:16} {check.get('version') or ''}")
    print("Обязательные компоненты готовы:", "да" if required_ok else "нет")
    if missing_recommended:
        print("Рекомендуемые отсутствуют:", ", ".join(missing_recommended))
    failed = not required_ok or (args.strict and missing_recommended)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
