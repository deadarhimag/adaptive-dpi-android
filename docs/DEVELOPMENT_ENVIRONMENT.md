# Среда разработки и исследований

Универсальная среда для сборки, независимых исследований, математического моделирования и испытаний проекта. Не зависит от окончательного выбора транспортов: специализированные стенды проектируются отдельно по [TESTING.md](TESTING.md) после утверждения архитектуры. Правила работы — [AGENTS.md](../AGENTS.md), порядок приёмки — [QUALITY_GATES.md](QUALITY_GATES.md).

Проверенная конфигурация и результаты ниже зафиксированы 28 ноября 2026 года на домашнем компьютере агента Qwen для дерева `main` на SHA `1f2613742aab2abab850d4e297485d2f0397923e`. Изменения этого подэтапа касаются только документации и скриптов `scripts/infra/`; код приложения не менялся. Первичные машиночитаемые результаты — в [docs/evidence/infrastructure-bootstrap/](evidence/infrastructure-bootstrap/).

## Требования проекта

Из [README](../README.md): JDK 17, Git, Python 3.10+, Android SDK с Platform 36 и Build Tools 35.0.0, NDK `28.2.13676358`, Gradle 8.13 через Wrapper (отдельная установка Gradle не нужна). Рабочая копия на Windows — в пути без кириллицы.

## Проверенный состав среды

### Хост Windows

| Компонент | Версия | Назначение |
| --- | --- | --- |
| Git + Git Credential Manager | 2.53.0.windows.2, GCM 2.7.3 | версионирование, безопасное хранение учётных данных |
| GitHub CLI (`gh`) | 2.106.0 | PR, Issues, статусы Actions, артефакты |
| JDK Temurin (toolchain сборки) | 17.0.21.1+2 | `jvmToolchain(17)`, требование README |
| JDK Microsoft (системный) | 21.0.12.1 | существующая установка, не изменялась |
| Android SDK platform-tools | 37.0.1 (adb 1.0.41) | устройство, эмулятор |
| Android SDK platforms | android-34, 35, 36, 37.0 | compileSdk 36; 34 — для AVD CI |
| Android SDK build-tools | 34.0.0, 35.0.0, 36.0.0 | 35.0.0 — валидаторы APK/DEX |
| Android SDK cmdline-tools | 16111833 (sdkmanager 1.1) | управление пакетами SDK |
| Android NDK | 28.2.13676358 | нативная сборка HEV (ndkBuild) |
| Android Emulator | 37.1.11 | установлен; локальный запуск AVD требует гипервизора (см. ограничения) |
| Python | 3.14.3 + изолированный venv | скрипты проекта, моделирование |
| OpenSSL (в составе Git) | 3.5.5 | сертификаты фикстур |
| Perfetto trace_processor | v59.1 | анализ трассировок с устройства |
| Poppler, 7-Zip | 26.09, 25.01 | документы и архивы (проверены на предыдущем этапе настройки) |

Научные библиотеки venv (зафиксированы в [scripts/infra/requirements-modeling.txt](../scripts/infra/requirements-modeling.txt)): numpy 2.5.5, scipy 1.18.1, pandas 3.1.1, matplotlib 3.11.2, sympy 1.14.0, pytest 9.2.0, jupyter 1.1.1, statsmodels 0.15.0.

### Linux-среда (VirtualBox VM, Ubuntu 24.04)

Изолированная VM для сетевых исследований и Linux-проверок проекта; соответствует среде CI `ubuntu-24.04`. Ядро 6.8.0-147-generic, 4 vCPU, 8 ГБ RAM, диск 40 ГБ (thin). Сеть NAT с пробросом SSH; эксперименты — только loopback и изолированные netns.

| Компонент | Версия |
| --- | --- |
| gcc / make / cmake / ninja / pkg-config | 13.3.0 / 4.3 / 3.28.3 / 1.11.1 / 1.8.1 |
| tcpdump / tshark (Wireshark) | 4.99.4 / 4.2.2 |
| iperf3 / iproute2 (tc, netem) | 3.16 / 6.1.0 |
| nftables / dig / OpenSSL | 1.0.9 / 9.18.39 / 3.0.13 |
| Python | 3.12.3 |
| libnetfilter-queue-dev + NetfilterQueue (pip) | сборка и импорт подтверждены; компонент уже зарегистрирован для задачи 2.3 в [DEPENDENCIES_AND_LICENSES.md](DEPENDENCIES_AND_LICENSES.md) |

Допустимая альтернатива VM — WSL2 с тем же набором пакетов; выбор среды не меняет команды проверок. Существующие VM другого назначения не переиспользуются для сетевых экспериментов.

## Воспроизведение среды

1. Клонировать репозиторий; установить JDK 17 и Android SDK-компоненты:
   `sdkmanager "platforms;android-36" "build-tools;35.0.0" "ndk;28.2.13676358"`; принять лицензии (`sdkmanager --licenses`).
2. Указать `JAVA_HOME` на JDK 17 и `ANDROID_HOME` на SDK (или `sdk.dir`/`ndk.dir` в `local.properties`). Объёмные кэши Gradle можно вынести на отдельный накопитель через `GRADLE_USER_HOME`; путь к дополнительному JDK — через `org.gradle.java.installations.paths` в `gradle.properties` этого каталога.
3. `python scripts/prepare-hev.py` — зафиксированные исходники HEV.
4. Сборка и тесты: `gradlew testDebugUnitTest :engine:test :app:assembleDebug :app:lintDebug :app:lintRelease :app:assembleDebugAndroidTest :app:assembleRelease` (на Linux/macOS — `./gradlew`, предварительно `chmod +x ./gradlew`).
5. Python-окружение моделирования: `python -m venv <каталог>` и `pip install -r scripts/infra/requirements-modeling.txt`.
6. Linux-среда (VM или WSL2): `apt-get install build-essential cmake ninja-build pkg-config tcpdump tshark iperf3 iproute2 dnsutils nftables libnetfilter-queue-dev python3 python3-venv git curl openssl`.
7. Проверки готовности:
   - `python scripts/infra/check-environment.py --report env-check.json` — обязательные и рекомендуемые инструменты, JSON-отчёт;
   - `python scripts/infra/modeling-selfcheck.py --outdir <каталог>` — синтетические расчёты (численные, аналитические, статистические, данные, графики), JSON/CSV/PNG;
   - `python -m pytest scripts/infra/test_modeling_selfcheck.py -q` — тесты расчётов;
   - `python -B scripts/transport-host-lab.py --certificate cert.pem --key key.pem --report report.json` — стенд целостности localhost (сертификат краткоживущий, для localhost; ключ удалить после прогона);
   - `sudo python3 scripts/kernel-ops-pcap.py --report table.txt` — Linux-проверка операций над своим сокетом с захватом сегментов (требует Linux, `cc`, CAP_NET_RAW);
   - `python3 .github/scripts/test-vpn-process-recovery-host.py` — 17 хост-проверок сценария восстановления VPN (требует POSIX-окружение: запускается в Linux-среде, не на Windows).

## Результаты проверок (2026-11-28)

Статусы: PASS — фактически выполнено успешно; FAIL — выполнено с ошибкой; BLOCKED — невозможно по подтверждённой причине; NOT RUN — не проводилось.

| Проверка | Среда | Статус | Доказательство |
| --- | --- | --- | --- |
| JVM-тесты `testDebugUnitTest :engine:test` | Windows, JDK 17 toolchain | PASS: 187 тестов, 0 ошибок, 0 пропусков | [summary.json](evidence/infrastructure-bootstrap/summary.json), первичные XML — в диагностическом архиве |
| lintDebug, lintRelease | Windows | PASS | журнал сборки в диагностическом архиве |
| assembleDebug / assembleDebugAndroidTest / assembleRelease | Windows, NDK 28.2 | PASS; `libadaptive-hev.so` для arm64-v8a и x86_64 в APK | SHA-256 APK — в [summary.json](evidence/infrastructure-bootstrap/summary.json) |
| DEX-валидатор трёх APK | Windows, dexdump 35.0.0 | PASS | журнал в диагностическом архиве |
| Стенд целостности localhost | Windows | PASS: TCP 8/16/32 точных echo, UDP 32, HTTPS 200 и контрольный 451 | [transport-host-windows.json](evidence/infrastructure-bootstrap/transport-host-windows.json) |
| Стенд целостности localhost | Linux VM | PASS | [transport-host-linux.json](evidence/infrastructure-bootstrap/transport-host-linux.json) |
| Linux/PCAP операции своего сокета | Linux VM, ядро 6.8 | PASS: разрез 100/200, MSS 300, окно 2048, TTL 5, URG, RST-контроль/фильтр, splice | [kernel-ops-pcap.txt](evidence/infrastructure-bootstrap/kernel-ops-pcap.txt) |
| Хост-валидатор восстановления VPN (17 проверок) | Linux VM | PASS: OK | [vpn-recovery-host.txt](evidence/infrastructure-bootstrap/vpn-recovery-host.txt) |
| Хост-валидатор восстановления VPN | Windows | BLOCKED: требуется POSIX (`bash`); ограничение среды, не дефект проекта | выполнено в Linux-среде |
| Компиляция с ASan/UBSan | Linux VM, gcc 13.3 | PASS | журнал в диагностическом архиве |
| Проверочные расчёты + pytest | Windows, venv 3.14 | PASS: 4/4 расчёта, 4 теста | [modeling-selfcheck.json](evidence/infrastructure-bootstrap/modeling-selfcheck.json) |
| iperf3 loopback TCP/UDP | Linux VM | PASS: TCP ≈22,3 Гбит/с; UDP 100 Мбит/с, потери 0%, jitter ≈0,014 мс | [iperf3-summary.json](evidence/infrastructure-bootstrap/iperf3-summary.json) |
| Захват синтетического PCAP + анализ tshark | Linux VM | PASS: TCP+UDP echo 2048 Б, 12 кадров | [synthetic-small.pcap](evidence/infrastructure-bootstrap/synthetic-small.pcap), [pcap-small-stat.txt](evidence/infrastructure-bootstrap/pcap-small-stat.txt) |
| netem delay 20 мс / loss 1% на lo | Linux VM | PASS: RTT 40,6 мс против 0,03 мс базового; qdisc удалён, условия восстановлены | [summary.json](evidence/infrastructure-bootstrap/summary.json) |
| netns + veth + nftables (предпосылки DPI-стенда) | Linux VM | PASS: связность 192.0.2.0/24 (TEST-NET-1), cleanup выполнен | журнал в диагностическом архиве |
| ADB: беспроводное подключение Pixel 7 | Windows ↔ Pixel 7 | PASS: Android 17 (API 37), ядро 6.1.162-android14, `/system/bin/perfetto` на устройстве | испытания не проводились (нет допуска) |
| Локальный AVD API 34 | Windows | BLOCKED: гипервизор не активен (WHPX/AEHD требуют административных операций, отклонены пользователем); AVD-наборы покрыты CI | [ROADMAP.md](ROADMAP.md), CI №96.1 |
| Wireshark/Npcap на Windows | Windows | NOT RUN: установка требует прав администратора (отклонены); захват и анализ выполняются в Linux-среде | — |
| Испытания на Pixel 7 (сценарии приложения) | — | NOT RUN: требуют допуска и отдельного разрешения по [QUALITY_GATES.md](QUALITY_GATES.md) | — |

## Ограничения и условия дальнейших работ

- **Локальный AVD.** Для запуска эмулятора нужен гипервизор (Windows Hypervisor Platform или AEHD; включение — административная операция, возможна перезагрузка). До этого Android-проверки уровня AVD выполняются в CI (`android-build.yml`, API 34). Образы system-images локально не скачивались.
- **Стенд Pixel 7.** `scripts/test-pixel7.ps1` использует порты TCP/UDP 39052 и UDP 39053; при первом запуске нужно разрешить Python входящие соединения в брандмауэре Windows для частной сети (действие пользователя). Физические запуски — только по допуску и разрешению.
- **Специализированный DPI-стенд** (TESTING.md, задача 2.3) не реализовывался: зависит от утверждения архитектуры транспортов (1C). Универсальные предпосылки проверены: netns, veth, nftables, netem, NFQUEUE (libnetfilter-queue + NetfilterQueue), tcpdump/tshark.
- **Параллельные работы.** Ветка `research/transport-stage1b` (Codex) меняет `scripts/kernel-ops-*` и добавляет сценарии 1B; инфраструктурные проверки этого подэтапа выполнялись на версии `main` и не пересекаются с ней.
- **Сетевые эксперименты** проводятся только в изолированной Linux-среде на loopback/netns с синтетическим трафиком; действующее подключение хоста не изменялось.

## Ежедневное использование

```powershell
# из корня рабочей копии (Windows, PowerShell)
$env:JAVA_HOME = '<путь к JDK 17>'
$env:ANDROID_HOME = '<путь к SDK>'
python scripts/infra/check-environment.py --report env-check.json
.\gradlew.bat testDebugUnitTest :engine:test :app:assembleDebug
```

Linux-среда: `ssh` в VM (или WSL), репозиторий клонируется отдельно; команды проверок — из раздела «Воспроизведение». Результаты и журналы сохраняются вне репозитория; в репозиторий публикуются только переносимые материалы и обезличенные сводки.
