"""Тесты проверки среды scripts/infra/check-environment.py (INFRA-002).

Не зависят от фактического набора инструментов компьютера: временные каталоги,
подставные исполняемые файлы и подмена внешних процессов. ZIP-фикстуры — корректные
архивы; негативные сценарии используют повреждённые архивы с префиксом PK.
Запуск: python -m pytest scripts/infra/test_check_environment.py -q
"""

import importlib.util
import os
import sys
import zipfile
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "check_environment", Path(__file__).with_name("check-environment.py"))
ce = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ce)


def make_exe(directory, name, exit_code=0, output="tool version 1.2.3"):
    directory.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        path = directory / (name + ".bat")
        path.write_text(f"@echo off\r\necho {output}\r\nexit /b {exit_code}\r\n",
                        encoding="utf-8")
    else:
        path = directory / name
        path.write_text(f"#!/bin/sh\necho '{output}'\nexit {exit_code}\n", encoding="utf-8")
        path.chmod(0o755)
    return path


def make_zip(path, names):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        for name in names:
            zf.writestr(name, b"stub")
    return path


def fake_run(by_path):
    def _run(command, timeout=60):
        key = os.path.normcase(str(command[0]))
        if key in by_path:
            return by_path[key]
        return {"rc": 0, "out": "", "error": None}
    return _run


def ok(out):
    return {"rc": 0, "out": out, "error": None}


def test_broken_executable_must_fail(tmp_path, monkeypatch):
    """Сценарий INFRA-002: файл существует, контрольный запуск завершается ошибкой."""
    make_exe(tmp_path, "brokentool", exit_code=1)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    result = ce.tool_check("brokentool", ["--version"], r"([\d.]+)")
    assert result["status"] == "FAIL"
    assert "кодом 1" in result["reason"]


def test_missing_required_is_fail(monkeypatch):
    monkeypatch.setattr(ce, "find_tool", lambda *a, **k: None)
    assert ce.tool_check("absent", ["--version"], r"([\d.]+)")["status"] == "FAIL"


def test_missing_optional_is_missing(monkeypatch):
    monkeypatch.setattr(ce, "find_tool", lambda *a, **k: None)
    assert ce.tool_check("absent", ["--version"], r"([\d.]+)", required=False)["status"] == "MISSING"


def test_nonzero_rc_is_fail(monkeypatch):
    monkeypatch.setattr(ce, "find_tool", lambda *a, **k: "/fake/tool")
    monkeypatch.setattr(ce, "run", lambda *a, **k: {"rc": 3, "out": "", "error": None})
    result = ce.tool_check("tool", ["--version"], r"([\d.]+)")
    assert result["status"] == "FAIL" and "кодом 3" in result["reason"]


def test_timeout_is_fail(monkeypatch):
    monkeypatch.setattr(ce, "find_tool", lambda *a, **k: "/fake/tool")
    monkeypatch.setattr(ce, "run", lambda *a, **k: {"rc": None, "out": "", "error": "timeout"})
    result = ce.tool_check("tool", ["--version"], r"([\d.]+)")
    assert result["status"] == "FAIL" and "тайм-аут" in result["reason"]


def test_launch_error_is_fail(monkeypatch):
    monkeypatch.setattr(ce, "find_tool", lambda *a, **k: "/fake/tool")
    monkeypatch.setattr(ce, "run", lambda *a, **k: {"rc": None, "out": "", "error": "not_found"})
    assert ce.tool_check("tool", ["--version"], r"([\d.]+)")["status"] == "FAIL"


def test_unparseable_version_is_fail(monkeypatch):
    monkeypatch.setattr(ce, "find_tool", lambda *a, **k: "/fake/tool")
    monkeypatch.setattr(ce, "run", lambda *a, **k: ok("совершенно другой вывод"))
    result = ce.tool_check("tool", ["--version"], r"version ([\d.]+)")
    assert result["status"] == "FAIL" and "версия не определена" in result["reason"]


def test_incompatible_version_is_fail(monkeypatch):
    monkeypatch.setattr(ce, "find_tool", lambda *a, **k: "/fake/tool")
    monkeypatch.setattr(ce, "run", lambda *a, **k: ok('openjdk version "11.0.2"'))
    result = ce.tool_check("java", ["-version"], r'version "([\d.]+)', min_major=17)
    assert result["status"] == "FAIL" and "несовместимая" in result["reason"]


def test_version_major_parsing():
    assert ce.version_major("17.0.21.1") == 17
    assert ce.version_major("1.8.0_402") == 8
    assert ce.version_major("21.0.12.1") == 21
    assert ce.version_major(None) is None
    assert ce.version_major("мусор") is None


def java_env(tmp_path, monkeypatch, versions, javac_ok=True):
    """Подставляет кандидатов java/javac с заданными версиями; JAVA_HOME — первый JDK."""
    paths = []
    mapping = {}
    for index, version in enumerate(versions):
        bindir = tmp_path / f"jdk{index}" / "bin"
        bindir.mkdir(parents=True)
        java = bindir / ("java.exe" if sys.platform == "win32" else "java")
        java.write_text("", encoding="utf-8")
        paths.append(str(java))
        mapping[os.path.normcase(str(java))] = ok(f'openjdk version "{version}"')
        javac = bindir / ("javac.exe" if sys.platform == "win32" else "javac")
        ok_i = javac_ok[index] if isinstance(javac_ok, list) else javac_ok
        if ok_i:
            javac.write_text("", encoding="utf-8")
            mapping[os.path.normcase(str(javac))] = ok(f"javac {version}")
    monkeypatch.setattr(ce, "java_candidates", lambda: paths)
    monkeypatch.setattr(ce, "run", fake_run(mapping))
    monkeypatch.setenv("JAVA_HOME", str(tmp_path / "jdk0"))
    return paths


def test_java_multi_jdk_pass(tmp_path, monkeypatch):
    """Daemon JDK 21 + отдельный JDK 17 toolchain (с javac) — корректная конфигурация."""
    java_env(tmp_path, monkeypatch, ["21.0.12.1", "17.0.21.1"])
    result = ce.check_java()
    assert result["status"] == "PASS"
    assert result["toolchain17"]["version"] == "17.0.21.1"
    assert result["toolchain17"]["javac_ok"]


def test_java_without_17_is_fail(tmp_path, monkeypatch):
    java_env(tmp_path, monkeypatch, ["21.0.12.1"])
    result = ce.check_java()
    assert result["status"] == "FAIL" and "toolchain" in result["reason"]


def test_java_missing_javac_is_fail(tmp_path, monkeypatch):
    """JRE 17 без javac не является полноценным JDK toolchain."""
    java_env(tmp_path, monkeypatch, ["21.0.12.1", "17.0.21.1"], javac_ok=False)
    result = ce.check_java()
    assert result["status"] == "FAIL" and "javac" in result["reason"]


def test_java_jre17_then_jdk17_pass(tmp_path, monkeypatch):
    """INFRA-002.1: JRE 17 первым кандидатом не блокирует поиск полноценного JDK 17."""
    java_env(tmp_path, monkeypatch, ["17.0.21.1", "17.0.21.1"], javac_ok=[False, True])
    result = ce.check_java()
    assert result["status"] == "PASS", result
    assert result["toolchain17"]["javac_ok"]
    assert Path(result["toolchain17"]["path"]).parent.parent.name == "jdk1"


def test_java_broken_daemon_is_fail(tmp_path, monkeypatch):
    paths = java_env(tmp_path, monkeypatch, ["21.0.12.1", "17.0.21.1"])
    mapping = {os.path.normcase(paths[0]): {"rc": 1, "out": "", "error": None},
               os.path.normcase(paths[1]): ok('openjdk version "17.0.21.1"')}
    monkeypatch.setattr(ce, "run", fake_run(mapping))
    result = ce.check_java()
    assert result["status"] == "FAIL"


def test_java_old_daemon_is_fail(tmp_path, monkeypatch):
    java_env(tmp_path, monkeypatch, ["11.0.2", "17.0.21.1"])
    result = ce.check_java()
    assert result["status"] == "FAIL" and "старше 17" in result["reason"]


def fake_sdk(tmp_path, monkeypatch, revision="28.2.13676358", with_jar=True,
             with_tools=True, with_ndk=True, jar_corrupt=False, dexdump_rc=2, strip_rc=0):
    root = tmp_path / "sdk"
    (root / "platforms" / "android-36").mkdir(parents=True)
    jar = root / "platforms" / "android-36" / "android.jar"
    if with_jar:
        if jar_corrupt:
            jar.write_bytes(b"PK\x03\x04garbage-not-a-zip")
        else:
            make_zip(jar, ["AndroidManifest.xml", "android/app/Activity.class"])
    bt = root / "build-tools" / "35.0.0"
    bt.mkdir(parents=True)
    exe = ".exe" if sys.platform == "win32" else ""
    if with_tools:
        (bt / ("aapt2" + exe)).write_text("", encoding="utf-8")
        (bt / ("dexdump" + exe)).write_text("", encoding="utf-8")
    ndk = root / "ndk" / "28.2.13676358"
    if with_ndk:
        prebuilt = ndk / "toolchains" / "llvm" / "prebuilt" / "host-x86_64" / "bin"
        prebuilt.mkdir(parents=True)
        (ndk / "source.properties").write_text(f"Pkg.Revision = {revision}\n", encoding="utf-8")
        (prebuilt / ("clang" + exe)).write_text("", encoding="utf-8")
        (prebuilt / ("llvm-strip" + exe)).write_text("", encoding="utf-8")
    adb = tmp_path / "adb"
    adb.write_text("", encoding="utf-8")
    monkeypatch.setattr(ce, "sdk_root", lambda: root)
    monkeypatch.setattr(ce, "ndk_root", lambda sdk: (ndk if with_ndk else None, "sdk/ndk"))
    monkeypatch.setattr(ce, "find_tool",
                        lambda name, extra_dirs=(): str(adb) if name == "adb" else None)
    clang = ndk / "toolchains" / "llvm" / "prebuilt" / "host-x86_64" / "bin" / ("clang" + exe)
    strip = ndk / "toolchains" / "llvm" / "prebuilt" / "host-x86_64" / "bin" / ("llvm-strip" + exe)
    monkeypatch.setattr(ce, "run", fake_run({
        os.path.normcase(str(bt / ("aapt2" + exe))): ok("Android Asset Packaging Tool (aapt) 2.19"),
        os.path.normcase(str(bt / ("dexdump" + exe))): {"rc": dexdump_rc, "out": "usage", "error": None},
        os.path.normcase(str(clang)): ok("clang version 19.0.1"),
        os.path.normcase(str(strip)): {"rc": strip_rc, "out": "llvm-strip", "error": None},
        os.path.normcase(str(adb)): ok("Android Debug Bridge version 1.0.41\nVersion 37.0.1-123"),
    }))
    return root


def test_sdk_complete_pass(tmp_path, monkeypatch):
    fake_sdk(tmp_path, monkeypatch)
    result = ce.check_sdk()
    assert result["status"] == "PASS", result


def test_sdk_dirs_without_contents_fail(tmp_path, monkeypatch):
    fake_sdk(tmp_path, monkeypatch, with_jar=False, with_tools=False, with_ndk=False)
    result = ce.check_sdk()
    assert result["status"] == "FAIL"
    assert "android.jar" in result["reason"]


def test_sdk_corrupt_android_jar_fail(tmp_path, monkeypatch):
    """Повреждённый android.jar с префиксом PK не должен приниматься за исправный."""
    fake_sdk(tmp_path, monkeypatch, jar_corrupt=True)
    result = ce.check_sdk()
    assert result["status"] == "FAIL" and "android.jar" in result["reason"]


def test_sdk_broken_dexdump_fail(tmp_path, monkeypatch):
    fake_sdk(tmp_path, monkeypatch, dexdump_rc=1)
    result = ce.check_sdk()
    assert result["status"] == "FAIL" and "dexdump" in result["reason"]


def test_sdk_broken_strip_fail(tmp_path, monkeypatch):
    fake_sdk(tmp_path, monkeypatch, strip_rc=1)
    result = ce.check_sdk()
    assert result["status"] == "FAIL" and "llvm-strip" in result["reason"]


def test_sdk_wrong_ndk_revision_fail(tmp_path, monkeypatch):
    fake_sdk(tmp_path, monkeypatch, revision="27.0.12077973")
    result = ce.check_sdk()
    assert result["status"] == "FAIL" and "ревизия" in result["reason"]


def test_sdk_broken_adb_fail(tmp_path, monkeypatch):
    fake_sdk(tmp_path, monkeypatch)
    adb = tmp_path / "adb"
    monkeypatch.setattr(ce, "run", fake_run({
        os.path.normcase(str(adb)): {"rc": 1, "out": "", "error": None},
    }))
    result = ce.check_sdk()
    assert result["status"] == "FAIL" and "adb" in result["reason"]


def fake_wrapper(tmp_path, monkeypatch, with_jar=True, with_props=True, jar_corrupt=False):
    (tmp_path / "gradle" / "wrapper").mkdir(parents=True)
    (tmp_path / ("gradlew.bat" if sys.platform == "win32" else "gradlew")).write_text(
        "", encoding="utf-8")
    jar = tmp_path / "gradle" / "wrapper" / "gradle-wrapper.jar"
    if with_jar:
        if jar_corrupt:
            jar.write_bytes(b"PK\x03\x04garbage-not-a-zip")
        else:
            make_zip(jar, ["org/gradle/wrapper/GradleWrapperMain.class",
                           "org/gradle/wrapper/WrapperExecutor.class"])
    if with_props:
        (tmp_path / "gradle" / "wrapper" / "gradle-wrapper.properties").write_text(
            "distributionUrl=https\\://services.gradle.org/distributions/gradle-8.13-bin.zip\n"
            "distributionSha256Sum=abc\n", encoding="utf-8")
    monkeypatch.setattr(ce, "ROOT", tmp_path)


def test_wrapper_structural_only_without_deep(tmp_path, monkeypatch):
    fake_wrapper(tmp_path, monkeypatch)
    result = ce.check_gradle_wrapper()
    assert result["status"] == "STRUCTURAL_ONLY"
    assert result["functional"] == "not_run"


def test_wrapper_deep_pass(tmp_path, monkeypatch):
    fake_wrapper(tmp_path, monkeypatch)
    wrapper = tmp_path / ("gradlew.bat" if sys.platform == "win32" else "gradlew")
    monkeypatch.setattr(ce, "run", fake_run({
        os.path.normcase(str(wrapper)): ok("Gradle 8.13")}))
    result = ce.check_gradle_wrapper(deep=True)
    assert result["status"] == "PASS" and result["functional"] == "pass"


def test_wrapper_deep_broken_fail(tmp_path, monkeypatch):
    fake_wrapper(tmp_path, monkeypatch)
    wrapper = tmp_path / ("gradlew.bat" if sys.platform == "win32" else "gradlew")
    monkeypatch.setattr(ce, "run", fake_run({
        os.path.normcase(str(wrapper)): {"rc": 1, "out": "", "error": None}}))
    assert ce.check_gradle_wrapper(deep=True)["status"] == "FAIL"


def test_wrapper_missing_jar_fail(tmp_path, monkeypatch):
    fake_wrapper(tmp_path, monkeypatch, with_jar=False)
    result = ce.check_gradle_wrapper()
    assert result["status"] == "FAIL" and "jar" in result["reason"]


def test_wrapper_corrupt_jar_fail(tmp_path, monkeypatch):
    fake_wrapper(tmp_path, monkeypatch)
    (tmp_path / "gradle" / "wrapper" / "gradle-wrapper.jar").write_bytes(b"NOTAZIP")
    assert ce.check_gradle_wrapper()["status"] == "FAIL"


def test_wrapper_pk_prefix_corrupt_jar_fail(tmp_path, monkeypatch):
    """JAR с префиксом PK, но повреждённый, не должен приниматься за исправный."""
    fake_wrapper(tmp_path, monkeypatch, jar_corrupt=True)
    assert ce.check_gradle_wrapper()["status"] == "FAIL"


def test_spaces_and_cyrillic_path(tmp_path, monkeypatch):
    directory = tmp_path / "каталог с пробелом"
    make_exe(directory, "pathtool", output="pathtool version 2.0.1")
    monkeypatch.setenv("PATH", str(directory) + os.pathsep + os.environ["PATH"])
    result = ce.tool_check("pathtool", ["--version"], r"version ([\d.]+)")
    assert result["status"] == "PASS" and result["version"] == "2.0.1"


def test_modeling_import_failure_is_fail(monkeypatch):
    def broken_import(name):
        raise ImportError(f"нет модуля {name}")
    monkeypatch.setattr(ce.importlib, "import_module", broken_import)
    result = ce.check_modeling()
    assert result["status"] == "FAIL" and "numpy" in result["reason"]


def test_lab_profile_does_not_require_sdk(monkeypatch):
    monkeypatch.setattr(ce, "tool_check",
                        lambda *a, **k: {"status": "PASS", "path": "/x", "version": "1.0"})
    monkeypatch.setattr(ce, "check_python", lambda: {"status": "PASS", "version": "3.12.3"})
    monkeypatch.setattr(ce, "check_git", lambda: {"status": "PASS", "version": "2.53.0"})
    report = ce.build_report("lab")
    assert "android_sdk" not in report["checks"]
    assert report["required_ready"] and report["exit_code"] == 0


def test_strict_missing_recommended_changes_exit_code(monkeypatch):
    def selective(name, *a, **k):
        if k.get("required", True) is False:
            return {"status": "MISSING", "path": None, "version": None}
        return {"status": "PASS", "path": "/x", "version": "1.0"}
    monkeypatch.setattr(ce, "tool_check", selective)
    monkeypatch.setattr(ce, "check_python", lambda: {"status": "PASS", "version": "3.12.3"})
    monkeypatch.setattr(ce, "check_git", lambda: {"status": "PASS", "version": "2.53.0"})
    assert ce.build_report("lab", strict=False)["exit_code"] == 0
    assert ce.build_report("lab", strict=True)["exit_code"] == 1


def test_strict_structural_only_changes_exit_code(monkeypatch):
    monkeypatch.setattr(ce, "check_python", lambda: {"status": "PASS", "version": "3.14.3"})
    monkeypatch.setattr(ce, "check_git", lambda: {"status": "PASS", "version": "2.53.0"})
    monkeypatch.setattr(ce, "check_java", lambda: {"status": "PASS"})
    monkeypatch.setattr(ce, "check_sdk", lambda: {"status": "PASS"})
    monkeypatch.setattr(ce, "check_gradle_wrapper", lambda deep=False: {
        "status": "STRUCTURAL_ONLY", "functional": "not_run"})
    monkeypatch.setattr(ce, "check_openssl", lambda: {"status": "PASS"})
    monkeypatch.setattr(ce, "tool_check", lambda *a, **k: {"status": "PASS"})
    assert ce.build_report("build", strict=False)["exit_code"] == 0
    assert ce.build_report("build", strict=True)["exit_code"] == 1


def test_required_fail_changes_exit_code(monkeypatch):
    monkeypatch.setattr(ce, "check_python", lambda: {"status": "PASS", "version": "3.14.3"})
    monkeypatch.setattr(ce, "check_modeling", lambda: {"status": "FAIL", "reason": "numpy"})
    report = ce.build_report("modeling")
    assert report["exit_code"] == 1 and not report["required_ready"]
