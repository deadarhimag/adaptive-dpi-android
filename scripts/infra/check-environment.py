"""Проверяет готовность рабочей среды к сборке и исследованиям adaptive-dpi-android.

Каждая обязательная проверка выполняет контрольный запуск инструмента: PASS ставится
только при успешном запуске (код 0), определённой версии и совместимости с требованиями
проекта. Наличие файла без работоспособного запуска даёт FAIL. Не устанавливает и не
изменяет компоненты. Повторный запуск безопасен.

Профили (--profile):
  build    — сборка Android на хосте (JDK 17 toolchain, Git, Python, SDK, Wrapper);
  lab      — Linux-лаборатория нативных и сетевых исследований (cc, make, tcpdump,
             tshark, iperf3, tc, Python, OpenSSL, Git); Android SDK не требуется;
  modeling — математическое моделирование (Python + научные библиотеки);
  auto     — build на Windows, lab на остальных платформах (по умолчанию).

Запуск: python scripts/infra/check-environment.py [--report путь.json] [--strict]
        [--profile build|lab|modeling|auto] [--deep]
--strict: отсутствующие рекомендуемые компоненты тоже дают код возврата 1.
--deep: дополнительно выполняет gradlew --version (может скачивать дистрибутив Gradle).
Код возврата: 0 — обязательные проверки готовы; 1 — есть FAIL (или MISSING при --strict).
"""

import argparse
import importlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IS_WINDOWS = platform.system() == "Windows"
NDK_VERSION = "28.2.13676358"
MODELING_LIBS = ("numpy", "scipy", "pandas", "matplotlib", "sympy", "pytest", "statsmodels")


def run(command, timeout=60):
    """Контрольный запуск. Возвращает rc/out/error; error отличает отказ запуска от кода."""
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                timeout=timeout, errors="replace")
    except FileNotFoundError:
        return {"rc": None, "out": "", "error": "not_found"}
    except subprocess.TimeoutExpired:
        return {"rc": None, "out": "", "error": "timeout"}
    except OSError as error:
        return {"rc": None, "out": "", "error": f"launch_error: {error}"}
    return {"rc": result.returncode, "out": (result.stdout or "") + (result.stderr or ""),
            "error": None}


def find_tool(name, extra_dirs=()):
    found = shutil.which(name)
    if found:
        return found
    for directory in extra_dirs:
        for suffix in ((".exe", ".bat", ".cmd") if IS_WINDOWS else ("",)):
            candidate = Path(directory) / (name + suffix)
            if candidate.is_file():
                return str(candidate)
    return None


def first_version(text, pattern):
    if not text:
        return None
    match = re.search(pattern, text)
    return match.group(1) if match else None


def version_major(version):
    if not version:
        return None
    parts = version.split(".")
    try:
        major = int(parts[0])
        if major == 1 and len(parts) > 1:
            return int(parts[1])
        return major
    except (ValueError, IndexError):
        return None


def tool_check(name, args, pattern, required=True, extra_dirs=(), min_major=None):
    """Наличие + контрольный запуск + версия + совместимость."""
    path = find_tool(name, extra_dirs)
    if not path:
        return {"status": "FAIL" if required else "MISSING", "path": None,
                "version": None, "reason": "исполняемый файл не найден"}
    result = run([path, *args])
    if result["error"] == "timeout":
        return {"status": "FAIL", "path": path, "version": None,
                "reason": f"контрольный запуск превысил тайм-аут"}
    if result["error"]:
        return {"status": "FAIL", "path": path, "version": None,
                "reason": f"ошибка запуска: {result['error']}"}
    if result["rc"] != 0:
        return {"status": "FAIL", "path": path, "version": None,
                "reason": f"контрольный запуск завершился с кодом {result['rc']}"}
    version = first_version(result["out"], pattern)
    if version is None:
        return {"status": "FAIL", "path": path, "version": None,
                "reason": "версия не определена по выводу контрольного запуска"}
    if min_major is not None:
        major = version_major(version)
        if major is None or major < min_major:
            return {"status": "FAIL", "path": path, "version": version,
                    "reason": f"несовместимая версия (требуется >= {min_major})"}
    return {"status": "PASS", "path": path, "version": version}


def gradle_installations_paths():
    """Пути JDK из org.gradle.java.installations.paths (пользовательский и проектный)."""
    paths = []
    homes = []
    if os.environ.get("GRADLE_USER_HOME"):
        homes.append(Path(os.environ["GRADLE_USER_HOME"]))
    homes.append(Path.home() / ".gradle")
    homes.append(ROOT)
    for home in homes:
        props = home / "gradle.properties"
        if not props.is_file():
            continue
        try:
            text = props.read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            if line.strip().startswith("org.gradle.java.installations.paths="):
                value = line.split("=", 1)[1].strip()
                paths.extend(p.strip() for p in value.split(",") if p.strip())
    return paths


def java_candidates():
    candidates = []
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(str(Path(java_home) / "bin" / ("java.exe" if IS_WINDOWS else "java")))
    on_path = find_tool("java")
    if on_path:
        candidates.append(on_path)
    for installation in gradle_installations_paths():
        candidates.append(str(Path(installation) / "bin" / ("java.exe" if IS_WINDOWS else "java")))
    seen, unique = set(), []
    for candidate in candidates:
        key = os.path.normcase(os.path.normpath(candidate))
        if key not in seen:
            seen.add(key)
            unique.append(candidate)
    return unique


def check_java():
    """Gradle запускается на JAVA_HOME/PATH java (>=17); компиляции нужен JDK 17 toolchain."""
    candidates = java_candidates()
    examined = []
    toolchain17 = None
    saw_jre17 = False
    for candidate in candidates:
        if not Path(candidate).is_file():
            continue
        result = run([candidate, "-version"])
        version = first_version(result["out"], r'version "([\d.]+)') if result["rc"] == 0 else None
        major = version_major(version)
        examined.append({"path": candidate, "version": version, "rc": result["rc"],
                         "error": result["error"]})
        if major == 17 and toolchain17 is None:
            javac = Path(candidate).parent / ("javac.exe" if IS_WINDOWS else "javac")
            jres = (run([str(javac), "-version"]) if javac.is_file()
                    else {"rc": None, "out": "", "error": "not_found"})
            jver = first_version(jres["out"], r"javac ([\d.]+)") if jres["rc"] == 0 else None
            javac_ok = jres["rc"] == 0 and version_major(jver) == 17
            # JRE 17 без javac не блокирует поиск: продолжаем до полноценного JDK 17
            if javac_ok:
                toolchain17 = {"path": candidate, "version": version, "javac": str(javac),
                               "javac_version": jver, "javac_ok": True}
            else:
                saw_jre17 = True
    java_home = os.environ.get("JAVA_HOME")
    daemon_path = (str(Path(java_home) / "bin" / ("java.exe" if IS_WINDOWS else "java"))
                   if java_home else find_tool("java"))
    daemon = next((e for e in examined
                   if daemon_path and os.path.normcase(os.path.normpath(e["path"])) ==
                   os.path.normcase(os.path.normpath(daemon_path))), None)
    requirement = "Gradle daemon JDK >=17 и JDK 17 toolchain для компиляции"
    if daemon is None or daemon["rc"] != 0 or daemon["version"] is None:
        return {"status": "FAIL", "requirement": requirement, "daemon": daemon,
                "toolchain17": toolchain17, "examined": examined,
                "reason": "JAVA_HOME/PATH java отсутствует или не запускается"}
    if version_major(daemon["version"]) < 17:
        return {"status": "FAIL", "requirement": requirement, "daemon": daemon,
                "toolchain17": toolchain17, "examined": examined,
                "reason": "JAVA_HOME/PATH java старше 17 (AGP требует >=17)"}
    if toolchain17 is None:
        reason = ("JDK 17 toolchain неполный: javac 17 отсутствует или не запускается"
                  if saw_jre17 else
                  "JDK 17 toolchain не найден (JAVA_HOME, PATH, installations.paths)")
        return {"status": "FAIL", "requirement": requirement, "daemon": daemon,
                "toolchain17": None, "examined": examined, "reason": reason}
    if not toolchain17.get("javac_ok"):
        return {"status": "FAIL", "requirement": requirement, "daemon": daemon,
                "toolchain17": toolchain17, "examined": examined,
                "reason": "JDK 17 toolchain неполный: javac 17 отсутствует или не запускается"}
    return {"status": "PASS", "requirement": requirement, "daemon": daemon,
            "toolchain17": toolchain17, "examined": examined}


def check_git():
    return tool_check("git", ["--version"], r"git version ([\d.]+)")


def check_python():
    version = platform.python_version()
    major = version_major(version)
    ok = major is not None and (major, int(version.split(".")[1])) >= (3, 10)
    return {"status": "PASS" if ok else "FAIL", "path": sys.executable, "version": version,
            "requirement": "Python 3.10+",
            "reason": None if ok else "версия Python ниже 3.10"}


def sdk_root():
    for variable in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        value = os.environ.get(variable)
        if value and Path(value).is_dir():
            return Path(value)
    local = ROOT / "local.properties"
    if local.is_file():
        for line in local.read_text(encoding="utf-8").splitlines():
            if line.startswith("sdk.dir="):
                path = Path(line.split("=", 1)[1].replace("\\:", ":").replace("\\\\", "\\"))
                if path.is_dir():
                    return path
    default = (Path.home() / "AppData/Local/Android/Sdk" if IS_WINDOWS
               else Path.home() / "Android/Sdk")
    return default if default.is_dir() else None


def ndk_root(sdk):
    local = ROOT / "local.properties"
    if local.is_file():
        for line in local.read_text(encoding="utf-8").splitlines():
            if line.startswith("ndk.dir="):
                path = Path(line.split("=", 1)[1].replace("\\:", ":").replace("\\\\", "\\"))
                if path.is_dir():
                    return path, "ndk.dir"
    if sdk:
        path = sdk / "ndk" / NDK_VERSION
        if path.is_dir():
            return path, "sdk/ndk"
    return None, None


def check_sdk():
    root = sdk_root()
    if not root:
        return {"status": "FAIL", "root": None,
                "reason": "SDK не найден (ANDROID_HOME, local.properties, стандартный путь)"}
    details = {"root": str(root)}
    problems = []

    jar = root / "platforms" / "android-36" / "android.jar"
    details["platform36_jar"] = str(jar)
    if not jar.is_file():
        problems.append("platforms/android-36/android.jar отсутствует")
    else:
        try:
            with zipfile.ZipFile(jar) as zf:
                names = zf.namelist()
                bad = zf.testzip()
            if bad is not None or "AndroidManifest.xml" not in names:
                problems.append("android.jar повреждён или не содержит AndroidManifest.xml")
        except zipfile.BadZipFile:
            problems.append("android.jar не является корректным ZIP")

    bt = root / "build-tools" / "35.0.0"
    exe = ".exe" if IS_WINDOWS else ""
    aapt2 = bt / ("aapt2" + exe)
    dexdump = bt / ("dexdump" + exe)
    details["build_tools"] = str(bt)
    if not aapt2.is_file() or not dexdump.is_file():
        problems.append("build-tools/35.0.0: aapt2 или dexdump отсутствует")
    else:
        result = run([str(aapt2), "version"])
        if result["rc"] != 0:
            problems.append(f"aapt2 не запускается (rc={result['rc']}, {result['error']})")
        dres = run([str(dexdump), "-h"])
        # dexdump штатно возвращает 2 при выводе справки без файла; это подтверждает запуск
        if dres["error"] is not None or dres["rc"] not in (0, 2):
            problems.append(f"dexdump не запускается (rc={dres['rc']}, {dres['error']})")

    ndk, ndk_source = ndk_root(root)
    details["ndk"] = str(ndk) if ndk else None
    details["ndk_source"] = ndk_source
    if not ndk:
        problems.append(f"NDK {NDK_VERSION} не найден")
    else:
        props = ndk / "source.properties"
        revision_ok = False
        if props.is_file():
            revision_ok = any(
                re.match(r"\s*Pkg\.Revision\s*=\s*" + re.escape(NDK_VERSION) + r"\s*$", line)
                for line in props.read_text(encoding="utf-8", errors="replace").splitlines())
        if not revision_ok:
            problems.append("NDK source.properties отсутствует или ревизия не 28.2.13676358")
        clang = ndk / "toolchains/llvm/prebuilt"
        clang_bin = None
        if clang.is_dir():
            for prebuilt in clang.iterdir():
                candidate = prebuilt / "bin" / ("clang.exe" if IS_WINDOWS else "clang")
                if candidate.is_file():
                    clang_bin = candidate
                    break
        strip_bin = None
        if clang_bin:
            strip_bin = clang_bin.parent / ("llvm-strip.exe" if IS_WINDOWS else "llvm-strip")
        if not clang_bin or not strip_bin or not strip_bin.is_file():
            problems.append("NDK: clang или llvm-strip отсутствует")
        else:
            result = run([str(clang_bin), "--version"])
            if result["rc"] != 0:
                problems.append(f"NDK clang не запускается (rc={result['rc']})")
            details["ndk_clang_version"] = first_version(result["out"], r"clang version ([\d.]+)")
            sres = run([str(strip_bin), "--version"])
            if sres["rc"] != 0:
                problems.append(f"NDK llvm-strip не запускается (rc={sres['rc']})")

    adb = find_tool("adb", [str(root / "platform-tools")])
    details["adb"] = adb
    if not adb:
        problems.append("adb не найден")
    else:
        result = run([adb, "version"])
        version = first_version(result["out"], r"Version ([\d.]+-[\d]+)") if result["rc"] == 0 else None
        details["adb_version"] = version
        if result["rc"] != 0 or version is None:
            problems.append(f"adb не запускается или версия не определена (rc={result['rc']})")

    if problems:
        return {"status": "FAIL", **details, "reason": "; ".join(problems)}
    return {"status": "PASS", **details,
            "requirement": "platforms;android-36, build-tools;35.0.0, ndk;28.2.13676358, adb"}


def check_gradle_wrapper(deep=False):
    wrapper = ROOT / ("gradlew.bat" if IS_WINDOWS else "gradlew")
    jar = ROOT / "gradle" / "wrapper" / "gradle-wrapper.jar"
    props = ROOT / "gradle" / "wrapper" / "gradle-wrapper.properties"
    problems = []
    version = None
    if not wrapper.is_file():
        problems.append("gradlew отсутствует")
    if not jar.is_file():
        problems.append("gradle-wrapper.jar отсутствует")
    else:
        try:
            with zipfile.ZipFile(jar) as zf:
                names = zf.namelist()
                bad = zf.testzip()
            if bad is not None or "org/gradle/wrapper/GradleWrapperMain.class" not in names:
                problems.append("gradle-wrapper.jar повреждён или не содержит GradleWrapperMain")
        except zipfile.BadZipFile:
            problems.append("gradle-wrapper.jar не является корректным ZIP")
    if not props.is_file():
        problems.append("gradle-wrapper.properties отсутствует")
    else:
        text = props.read_text(encoding="utf-8")
        match = re.search(r"gradle-([\d.]+)-", text)
        version = match.group(1) if match else None
        if "distributionUrl=" not in text:
            problems.append("distributionUrl не задан")
    if deep and not problems:
        result = run([str(wrapper), "--version"], timeout=600)
        if result["rc"] != 0:
            problems.append(f"gradlew --version завершился с кодом {result['rc']} ({result['error']})")
        else:
            version = first_version(result["out"], r"Gradle ([\d.]+)") or version
    if problems:
        return {"status": "FAIL", "path": str(wrapper), "version": version,
                "structural": "fail", "functional": "not_run",
                "reason": "; ".join(problems)}
    return {"status": "PASS" if deep else "STRUCTURAL_ONLY", "path": str(wrapper),
            "version": version, "structural": "pass",
            "functional": "pass" if deep else "not_run", "deep_run": deep}


def check_modeling():
    libraries = {}
    problems = []
    for name in MODELING_LIBS:
        try:
            module = importlib.import_module(name)
            libraries[name] = getattr(module, "__version__", "unknown")
        except Exception as error:
            libraries[name] = None
            problems.append(f"{name}: {error}")
    jupyter = None
    try:
        jupyter = getattr(importlib.import_module("jupyter"), "__version__", "unknown")
    except Exception:
        pass
    status = "FAIL" if problems else "PASS"
    return {"status": status, "libraries": libraries, "jupyter": jupyter,
            "reason": "; ".join(problems) if problems else None}


def check_openssl():
    extra = ["C:\\Program Files\\Git\\usr\\bin"] if IS_WINDOWS else []
    return tool_check("openssl", ["version"], r"OpenSSL ([\d.]+\w*)", required=False,
                      extra_dirs=extra)


def build_report(profile="auto", strict=False, deep=False):
    if profile == "auto":
        profile = "build" if IS_WINDOWS else "lab"
    checks = {}
    if profile == "build":
        checks["java"] = check_java()
        checks["git"] = check_git()
        checks["python"] = check_python()
        checks["android_sdk"] = check_sdk()
        checks["gradle_wrapper"] = check_gradle_wrapper(deep)
        checks["openssl"] = check_openssl()
        checks["gh"] = tool_check("gh", ["--version"], r"gh version ([\d.]+)", required=False)
    elif profile == "lab":
        checks["cc"] = tool_check("cc", ["--version"], r"([\d.]+)")
        checks["make"] = tool_check("make", ["--version"], r"([\d.]+)")
        checks["tcpdump"] = tool_check("tcpdump", ["--version"], r"([\d.]+)")
        checks["tshark"] = tool_check("tshark", ["--version"], r"([\d.]+)")
        checks["iperf3"] = tool_check("iperf3", ["--version"], r"([\d.]+)")
        checks["tc"] = tool_check("tc", ["-Version"], r"iproute2-([\d.]+)")
        checks["python"] = check_python()
        checks["openssl"] = tool_check("openssl", ["version"], r"OpenSSL ([\d.]+\w*)")
        checks["git"] = check_git()
        checks["cmake"] = tool_check("cmake", ["--version"], r"([\d.]+)", required=False)
        checks["ninja"] = tool_check("ninja", ["--version"], r"([\d.]+)", required=False)
        checks["pkg-config"] = tool_check("pkg-config", ["--version"], r"([\d.]+)", required=False)
        checks["nft"] = tool_check("nft", ["--version"], r"([\d.]+)", required=False)
        checks["dig"] = tool_check("dig", ["-v"], r"([\d.]+)", required=False)
    elif profile == "modeling":
        checks["python"] = check_python()
        checks["modeling_libs"] = check_modeling()
    else:
        raise SystemExit(f"Неизвестный профиль: {profile}")

    failed = [name for name, check in checks.items() if check["status"] == "FAIL"]
    missing_recommended = [name for name, check in checks.items() if check["status"] == "MISSING"]
    functional_not_verified = [name for name, check in checks.items()
                               if check["status"] == "STRUCTURAL_ONLY"]
    required_ready = not failed
    exit_code = 1 if failed or (strict and (missing_recommended or functional_not_verified)) else 0
    return {
        "schema": 2,
        "profile": profile,
        "strict": strict,
        "host_platform": platform.system(),
        "project_root": str(ROOT),
        "checks": checks,
        "failed": failed,
        "missing_recommended": missing_recommended,
        "functional_not_verified": functional_not_verified,
        "required_ready": required_ready,
        "exit_code": exit_code,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="путь JSON-отчёта")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--profile", default="auto",
                        choices=["auto", "build", "lab", "modeling"])
    parser.add_argument("--deep", action="store_true",
                        help="выполнить gradlew --version (возможно скачивание дистрибутива)")
    args = parser.parse_args(argv)
    report = build_report(args.profile, args.strict, args.deep)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
    for name, check in report["checks"].items():
        version = check.get("version") or ""
        print(f"{check['status']:7} {name:16} {version}")
        if check["status"] == "FAIL" and check.get("reason"):
            print(f"        причина: {check['reason']}")
    print("Профиль:", report["profile"], "| обязательные готовы:",
          "да" if report["required_ready"] else "нет")
    if report["missing_recommended"]:
        print("Рекомендуемые отсутствуют:", ", ".join(report["missing_recommended"]))
    if report["functional_not_verified"]:
        print("Только структурная проверка (функциональная не выполнялась):",
              ", ".join(report["functional_not_verified"]), "| используйте --deep")
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
