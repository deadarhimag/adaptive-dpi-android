# Среда разработки и исследований

Универсальная среда для сборки, независимых исследований, математического моделирования и испытаний проекта. Не зависит от окончательного выбора транспортов: специализированные стенды проектируются отдельно по [TESTING.md](TESTING.md) после утверждения архитектуры. Правила работы — [AGENTS.md](../AGENTS.md), порядок приёмки — [QUALITY_GATES.md](QUALITY_GATES.md).

Проверенная конфигурация и результаты зафиксированы 28 ноября 2026 года на домашнем компьютере агента Qwen. Базовое дерево `main` — SHA `1f2613742aab2abab850d4e297485d2f0397923e`. Этап 1 — развёртывание среды (ветка `qwen/infrastructure-bootstrap`, PR №27). Этап 2 — устранение замечаний независимого ревью INFRA-001…004 и снятие инфраструктурных ограничений; включает согласованное пользователем однострочное исправление конфигурации сборки `app/build.gradle.kts` (`ndkVersion`). Первичные машиночитаемые результаты — в [docs/evidence/infrastructure-bootstrap/](evidence/infrastructure-bootstrap/).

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
| Android SDK platforms | android-34, 35, 36, 37.0 | compileSdk 36; 34 — для AVD |
| Android SDK build-tools | 34.0.0, 35.0.0, 36.0.0 | 35.0.0 — валидаторы APK/DEX |
| Android SDK cmdline-tools | 16111833 (sdkmanager 1.1) | управление пакетами SDK |
| Android NDK | 28.2.13676358 | нативная сборка HEV (ndkBuild); размещён в существующем SDK штатным механизмом |
| Android SDK system-images | android-34;default;x86_64 | локальный AVD (образ CI) |
| Android Emulator | 37.1.11 | локальный AVD с ускорением WHPX |
| Windows Hypervisor Platform | 10.0.19045 | аппаратное ускорение эмулятора; включён с согласия пользователя |
| Wireshark / Npcap | 4.6.10 / 1.90 | захват и анализ трафика на Windows-хосте (Npcap — официальный установщик, подпись проверена) |
| Python | 3.14.3 + изолированный venv | скрипты проекта, моделирование |
| OpenSSL (в составе Git) | 3.5.5 | сертификаты фикстур |
| Perfetto trace_processor | v59.1 | анализ трассировок с устройства |
| Poppler, 7-Zip | 26.09, 25.01 | документы и архивы (проверены на предыдущем этапе настройки) |

Научные библиотеки venv (зафиксированы в [scripts/infra/requirements-modeling.txt](../scripts/infra/requirements-modeling.txt)): numpy 2.5.5, scipy 1.18.1, pandas 3.1.1, matplotlib 3.11.2, sympy 1.14.0, pytest 9.2.0, jupyter 1.1.1, statsmodels 0.15.0.

### Linux-среда (VirtualBox VM, Ubuntu 24.04)

Изолированная VM для сетевых исследований и Linux-проверок проекта; соответствует среде CI `ubuntu-24.04`. Ядро 6.8.0-147-generic, 4 vCPU, 8 ГБ RAM, диск 40 ГБ (thin). Сеть NAT с пробросом SSH; эксперименты — только loopback и изолированные netns. После включения WHPX на хосте VM работает поверх гипервизора Windows (паравиртуализация VirtualBox); работоспособность подтверждена повторным запуском.

| Компонент | Версия |
| --- | --- |
| gcc / make / cmake / ninja / pkg-config | 13.3.0 / 4.3 / 3.28.3 / 1.11.1 / 1.8.1 |
| tcpdump / tshark (Wireshark) | 4.99.4 / 4.2.2 |
| iperf3 / iproute2 (tc, netem) | 3.16 / 6.1.0 |
| nftables / dig / OpenSSL | 1.0.9 / 9.18.39 / 3.0.13 |
| Python / pytest | 3.12.3 / системный python3-pytest |
| libnetfilter-queue-dev + NetfilterQueue (pip) | 1.0.5; сборка, импорт и взаимодействие с очередью подтверждены (см. INFRA-003); компонент зарегистрирован для задачи 2.3 в [DEPENDENCIES_AND_LICENSES.md](DEPENDENCIES_AND_LICENSES.md) |

Допустимая альтернатива VM — WSL2 с тем же набором пакетов; выбор среды не меняет команды проверок. WSL2 и Docker не устанавливались: существующая VM полностью покрывает потребности Linux-исследований, дублирующие среды не нужны. Существующие VM другого назначения не переиспользуются для сетевых экспериментов.

## Воспроизведение среды

1. Клонировать репозиторий; установить JDK 17 и Android SDK-компоненты:
   `sdkmanager "platforms;android-36" "build-tools;35.0.0" "ndk;28.2.13676358"`; принять лицензии (`sdkmanager --licenses`). NDK размещается в каталоге SDK штатным механизмом (`ndk.dir` не используется — устаревший механизм, вызывает предупреждения CXX5106/CXX1104).
2. Указать `JAVA_HOME` на JDK 17 и `ANDROID_HOME` на SDK (или `sdk.dir` в `local.properties`). Объёмные кэши Gradle можно вынести на отдельный накопитель через `GRADLE_USER_HOME`; путь к дополнительному JDK — через `org.gradle.java.installations.paths` в `gradle.properties` этого каталога. При смене расположения NDK очистить устаревший кэш нативной сборки `vpn/build/.cxx` (иначе Gradle ссылается на прежний путь).
3. `python scripts/prepare-hev.py` — зафиксированные исходники HEV.
4. Сборка и тесты: `gradlew testDebugUnitTest :engine:test :app:assembleDebug :app:lintDebug :app:lintRelease :app:assembleDebugAndroidTest :app:assembleRelease` (на Linux/macOS — `./gradlew`, предварительно `chmod +x ./gradlew`).
5. Python-окружение моделирования: `python -m venv <каталог>` и `pip install -r scripts/infra/requirements-modeling.txt`.
6. Linux-среда (VM или WSL2): `apt-get install build-essential cmake ninja-build pkg-config tcpdump tshark iperf3 iproute2 dnsutils nftables libnetfilter-queue-dev python3 python3-venv python3-pytest git curl openssl`.
7. Проверки готовности:
   - `python scripts/infra/check-environment.py --profile build|lab|modeling|auto --report env-check.json` — контрольные запуски инструментов, JSON-отчёт; профиль `build` требует JDK 17 toolchain (через `JAVA_HOME`, PATH или `org.gradle.java.installations.paths`); `lab` не требует Android SDK; `--strict` делает рекомендуемые компоненты обязательными; `--deep` дополнительно выполняет `gradlew --version`;
   - `python -m pytest scripts/infra/test_check_environment.py -q` — 25 тестов проверки среды (нормальные, граничные, ошибочные сценарии; не зависят от набора инструментов компьютера);
   - `python scripts/infra/modeling-selfcheck.py --outdir <каталог>` — синтетические расчёты (численные, аналитические, статистические, данные, графики), JSON/CSV/PNG;
   - `python -m pytest scripts/infra/test_modeling_selfcheck.py -q` — тесты расчётов;
   - `python -B scripts/transport-host-lab.py --certificate cert.pem --key key.pem --report report.json` — стенд целостности localhost (сертификат краткоживущий, для localhost; ключ удалить после прогона);
   - `sudo python3 scripts/kernel-ops-pcap.py --report table.txt` — Linux-проверка операций над своим сокетом с захватом сегментов (требует Linux, `cc`, CAP_NET_RAW);
   - `python3 .github/scripts/test-vpn-process-recovery-host.py` — 17 хост-проверок сценария восстановления VPN (требует POSIX-окружение: запускается в Linux-среде, не на Windows).
8. Локальный AVD (Windows, WHPX): `sdkmanager "system-images;android-34;default;x86_64"`; `ANDROID_AVD_HOME` на отдельном накопителе; `avdmanager create avd --name <имя> --package "system-images;android-34;default;x86_64" --device pixel_7`; запуск `emulator -avd <имя> -no-window -no-audio -no-boot-anim -no-snapshot -wipe-data -gpu swiftshader_indirect`. Флаг `-wipe-data` обеспечивает чистое состояние как у свежего AVD в CI (без него состояние VPN между прогонами загрязняется и даёт каскадные отказы). Для инструментальных тестов задавать `ANDROID_SERIAL=emulator-<порт>`, чтобы Gradle не задействовал другие подключённые устройства. Переносимый безопасный запуск — `python scripts/infra/run-avd-tests.py --serial emulator-<порт> --connected …` (защита `avd_guard.py`: явный выбор эмулятора, подтверждение по `ro.kernel.qemu`/`ro.boot.qemu`, отказ при отсутствии однозначно выбранного эмулятора, запрет физических устройств; негативные тесты `test_avd_guard.py`). Базовый набор — `gradlew :app:connectedDebugAndroidTest` с фильтром `verify-android-test-results.py --filter` и аргументами `transportTarget`/`transportCertificate`/`requireTransportFixture`; расширенный набор с блокировкой SYN через iptables воспроизводится только на Linux-хосте (CI).

## Этап 2: замечания независимого ревью

### INFRA-001 — несовпадение версий NDK и нестрипнутые библиотеки (устранено)

- **Симптом**: `[CXX1104] NDK from ndk.dir … disagrees with android.ndkVersion [27.0.12077973]` и `Unable to strip … libadaptive-hev.so` в журнале Gradle.
- **Первопричина (подтверждена)**: модуль `:app` не задавал `ndkVersion`, поэтому использовал умолчание AGP `27.0.12077973`, тогда как нативный код собирается модулем `:vpn` с NDK `28.2.13676358`. Инструмент strip для версии 27.0 отсутствовал → `libadaptive-hev.so` упаковывался без strip в debug и release APK. Это дефект конфигурации сборки проекта, а не только локальной среды: CI main №98.1 (без `ndk.dir`) показывает те же `Unable to strip`. Предупреждения CXX1104/CXX5106 — локальная надстройка из-за устаревшего `ndk.dir`.
- **Исправление (согласовано пользователем)**: `ndkVersion = "28.2.13676358"` в `app/build.gradle.kts`; NDK размещён в существующем SDK штатным механизмом, `ndk.dir` удалён; очищен устаревший кэш `vpn/build/.cxx`.
- **Результат**: повторная сборка — предупреждений CXX1104/CXX5106/`Unable to strip` нет; strip выполняется. Размер release `libadaptive-hev.so`: arm64-v8a 1 577 888 → 339 688 Б, x86_64 1 484 520 → 343 888 Б; отладочные секции и `.symtab` отсутствуют. Функциональность не изменялась; 187 JVM-тестов прошли. Доказательства: [summary.json](evidence/infrastructure-bootstrap/summary.json), журналы сборки и `strip-info.log` в диагностическом архиве.

### INFRA-002 — недостаточная строгость проверки окружения (устранено)

- **Дефект (воспроизведён до исправления)**: `check_simple` возвращал PASS при наличии исполняемого файла, даже если контрольный запуск завершался ошибкой (файл существует, код возврата 1 → PASS).
- **Исправление**: `check-environment.py` переписан — каждая обязательная проверка выполняет контрольный запуск (код 0), определяет версию и проверяет совместимость; различаются отсутствие файла, ошибка запуска, тайм-аут, ненулевой код, неопределяемая/несовместимая версия. Проверка Java учитывает фактическую доступность JDK 17 toolchain (а не только наличие Java ≥17 в PATH) и не даёт ложных отказов для конфигурации с несколькими JDK. Проверка SDK проверяет содержимое (`android.jar`, `aapt2`/`dexdump`, `source.properties` NDK, `clang`/`llvm-strip`, рабочий `adb`), а не только каталоги. Введены профили `build`/`lab`/`modeling`/`auto` (отсутствие Android SDK в Linux-лаборатории не означает её неготовность).
- **Тесты**: `test_check_environment.py` — 25 сценариев (временные каталоги, подставные исполняемые файлы, подмена процессов), PASS на Windows и Linux VM. Доказательства: `infra002-red.txt` (воспроизведение дефекта), `infra002-green.txt` (25 passed) в диагностическом архиве.

### INFRA-003 — неполная фиксация результатов Linux (дополнено)

- **Исходный FAIL** `nftables-install (rc=100)` сохранён. Причина: пакет `python3-nfqueue` отсутствует в репозиториях Ubuntu 24.04 (`Unable to locate package`); сам `nftables` уже присутствовал в образе. Исправление: `libnetfilter-queue-dev` + `NetfilterQueue` (pip). Повторная установка `nftables` — rc=0.
- **Первичные доказательства NFQUEUE** ([nfqueue-check.txt](evidence/infrastructure-bootstrap/nfqueue-check.txt)): пакеты `nftables 1.0.9`, `libnetfilter-queue1/dev 1.0.5`; `modprobe nfnetlink_queue` OK; venv + импорт `NetfilterQueue` OK; в изолированном netns создано правило `nft … queue num 0`, синтетический UDP-пакет прошёл через очередь с verdict `accept`, `unbind` OK; netns удалён (очистка подтверждена). Первый неудачный прогон API сохранён отдельно. Подтверждённый объём: наличие компонентов, загрузка модуля, создание очереди, взаимодействие с очередью, очистка. Разработка DPI-стенда не начиналась.

### INFRA-004 — целостность материалов

Целостность диагностического архива подтверждена независимым ревью на этапе 1. Итоговый архив этапа 2 сформирован с полным манифестом (размеры, SHA-256, привязка к Git SHA, первичные журналы, перечень недостающих материалов); секреты и персональные данные не включены.

## Результаты проверок (2026-11-28)

Статусы: PASS — фактически выполнено успешно; FAIL — выполнено с ошибкой; BLOCKED — невозможно по подтверждённой причине; NOT RUN — не проводилось.

| Проверка | Среда | Статус | Доказательство |
| --- | --- | --- | --- |
| JVM-тесты `testDebugUnitTest :engine:test` | Windows, JDK 17 toolchain | PASS: 187 тестов, 0 ошибок, 0 пропусков | [summary.json](evidence/infrastructure-bootstrap/summary.json), первичные XML — в диагностическом архиве |
| lintDebug, lintRelease | Windows | PASS | журнал сборки в диагностическом архиве |
| assembleDebug / assembleDebugAndroidTest / assembleRelease | Windows, NDK 28.2 | PASS; strip выполняется; `libadaptive-hev.so` для arm64-v8a и x86_64 | SHA-256 APK — в [summary.json](evidence/infrastructure-bootstrap/summary.json) |
| DEX-валидатор трёх APK | Windows, dexdump 35.0.0 | PASS | журнал в диагностическом архиве |
| Проверка среды (25 тестов) | Windows и Linux VM | PASS | `infra002-green.txt` в диагностическом архиве |
| Стенд целостности localhost | Windows | PASS: TCP 8/16/32 точных echo, UDP 32, HTTPS 200 и контрольный 451 | [transport-host-windows.json](evidence/infrastructure-bootstrap/transport-host-windows.json) |
| Стенд целостности localhost | Linux VM | PASS | [transport-host-linux.json](evidence/infrastructure-bootstrap/transport-host-linux.json) |
| Linux/PCAP операции своего сокета | Linux VM, ядро 6.8 | PASS: разрез 100/200, MSS 300, окно 2048, TTL 5, URG, RST-контроль/фильтр, splice | [kernel-ops-pcap.txt](evidence/infrastructure-bootstrap/kernel-ops-pcap.txt) |
| Хост-валидатор восстановления VPN (17 проверок) | Linux VM | PASS: OK | [vpn-recovery-host.txt](evidence/infrastructure-bootstrap/vpn-recovery-host.txt) |
| Хост-валидатор восстановления VPN | Windows | BLOCKED: требуется POSIX (`bash`); ограничение среды, не дефект проекта | выполнено в Linux-среде |
| Компиляция с ASan/UBSan | Linux VM, gcc 13.3 | PASS | журнал в диагностическом архиве |
| NFQUEUE: очередь + verdict + очистка | Linux VM, netns | PASS | [nfqueue-check.txt](evidence/infrastructure-bootstrap/nfqueue-check.txt) |
| Проверочные расчёты + pytest | Windows, venv 3.14 | PASS: 4/4 расчёта, 4 теста | [modeling-selfcheck.json](evidence/infrastructure-bootstrap/modeling-selfcheck.json) |
| iperf3 loopback TCP/UDP | Linux VM | PASS: TCP ≈22,3 Гбит/с; UDP 100 Мбит/с, потери 0%, jitter ≈0,014 мс | [iperf3-summary.json](evidence/infrastructure-bootstrap/iperf3-summary.json) |
| Захват синтетического PCAP + анализ tshark | Linux VM | PASS: TCP+UDP echo 2048 Б, 12 кадров | [synthetic-small.pcap](evidence/infrastructure-bootstrap/synthetic-small.pcap), [pcap-small-stat.txt](evidence/infrastructure-bootstrap/pcap-small-stat.txt) |
| Захват синтетического PCAP на Windows (Npcap) | Windows, loopback | PASS: 11 кадров TCP echo 992 Б, фильтр tcp port 39098 | [windows-synthetic.pcap](evidence/infrastructure-bootstrap/windows-synthetic.pcap) |
| netem delay 20 мс / loss 1% на lo | Linux VM | PASS: RTT 40,6 мс против 0,03 мс базового; qdisc удалён | [summary.json](evidence/infrastructure-bootstrap/summary.json) |
| netns + veth + nftables | Linux VM | PASS: связность 192.0.2.0/24 (TEST-NET-1), cleanup | журнал в диагностическом архиве |
| Аппаратное ускорение эмулятора (WHPX) | Windows | PASS: `emulator -accel-check` — WHPX usable | [summary.json](evidence/infrastructure-bootstrap/summary.json) |
| Локальный AVD API 34: загрузка, SAF, согласие VPN | Windows, WHPX | PASS: загрузка, SAF 4/4, системное согласие VPN | журналы в диагностическом архиве |
| Локальный AVD: базовый набор | Windows, WHPX | **FAIL полного набора: 44/45**; отказ `tcpUdpAndDnsTraverseTunAcrossTwoSessions` (тайм-аут 8 с); в CI этот тест проходит; первопричина локального отказа не установлена | [avd-baseline-results.xml](evidence/infrastructure-bootstrap/avd-baseline-results.xml) |
| Локальный AVD: расширенный набор | Windows | BLOCKED: блокировка SYN через iptables недоступна на Windows; соответствующие проверки CI выполнялись, но завершались ошибками (см. находку) | — |
| ADB + диагностика Pixel 7 | Windows ↔ Pixel 7 | PASS: Android 17 (API 37), logcat/dumpsys cpuinfo/meminfo/batterystats, Perfetto v57.0; трасса 2 с → trace_processor (6794 sched_slice) | испытания приложения не проводились (нет допуска) |
| Wireshark/Npcap на Windows | Windows | PASS: установлены, захват синтетики подтверждён | [windows-synthetic.pcap](evidence/infrastructure-bootstrap/windows-synthetic.pcap) |
| Испытания на Pixel 7 (сценарии приложения) | — | NOT RUN: требуют допуска и отдельного разрешения по [QUALITY_GATES.md](QUALITY_GATES.md) | — |

## Ограничения и условия дальнейших работ

- **Локальный AVD.** Работает с ускорением WHPX (включён с согласия пользователя, выполнена перезагрузка). Базовый набор локально — **FAIL полного набора (44/45)**: единственный отказ `tcpUdpAndDnsTraverseTunAcrossTwoSessions` (тайм-аут 8 с) проходит в CI; первопричина локального отказа не установлена, поэтому он не классифицируется как доказанное ограничение локальной среды. Расширенный набор с iptables-блокировкой SYN локально на Windows невоспроизводим (BLOCKED); соответствующие проверки CI выполнялись, но завершались ошибками. Локальный AVD не заменяет обязательные проверки CI. Безопасный запуск — `scripts/infra/run-avd-tests.py` (guard `avd_guard.py`): явный выбор эмулятора, подтверждение по `ro.kernel.qemu`/`ro.boot.qemu`, запрет при отсутствии однозначно выбранного эмулятора, `ANDROID_SERIAL` для всех команд; физические устройства не выбираются. Валидация режимов (ровно один), наличия всех APK и получение фильтра тестов выполняются ДО любых операций, изменяющих состояние устройства; итоговый результат определяется по XML-отчётам/выводу инструментации, а не только по коду процесса. Защита действует только для запусков через скрипт и не является системным запретом прямого запуска gradlew/adb вне его.
- **Нестабильность расширенного набора CI.** Расширенный шаг CI падал с `Connection reset` на ревизиях PR: `17be844` — `repeatedSessionsCarryTcpUdpAndDnsWithoutAccumulatingResources`; `19de002` (попытка 1) — `tcpUploadSurvivesSeventySecondsThroughTun`; `19de002` (попытка 2) — `repeatedSessions…`; CI №102 (`46185574638`, ревизия `e6fc22f`) — `tcpUploadSurvivesSeventySecondsThroughTun`. Транспортные исходники не изменялись, однако правка `ndkVersion` меняет конфигурацию сборки (strip/упаковка нативных библиотек), что учтено при анализе. Базовый набор и прочие шаги CI зелёные. Первичные журналы сохранены (`ci-failed-17be844.log`, `ci-failed-19de002.log`, `ci-failed-19de002-attempt2.log`, `ci-failed-102-e6fc22f.log`). Исследование нестабильности выделено в отдельное задание; транспортный код самостоятельно не исправляется. Многократные повторные CI ради случайного успеха не запускались.
- **Стенд Pixel 7.** Порты TCP/UDP 39052 и UDP 39053 разрешены в брандмауэре Windows для частной сети (локальная подсеть). Физические запуски — только по допуску и разрешению. Инцидент этапа 2: `connectedDebugAndroidTest` без `ANDROID_SERIAL` автоматически установил debug/androidTest APK на подключённый Pixel 7 (тесты на нём не выполнялись); пакеты удалены. Снимка состояния устройства до установки в журналах нет, поэтому подтвердить отсутствие приложения до инцидента и полное восстановление его данных невозможно; если приложение присутствовало ранее с пользовательскими данными, uninstall мог их удалить. Полное восстановление не заявляется. Защита от повторения — `scripts/infra/run-avd-tests.py` + `avd_guard.py` (негативные тесты `test_avd_guard.py`).
- **Специализированный DPI-стенд** (TESTING.md, задача 2.3) не реализовывался: зависит от утверждения архитектуры транспортов (1C). Универсальные предпосылки проверены: netns, veth, nftables, netem, NFQUEUE, tcpdump/tshark.
- **Параллельные работы.** Ветка `research/transport-stage1b` (Codex) меняет `scripts/kernel-ops-*` и добавляет сценарии 1B; инфраструктурные проверки не пересекаются с ней.
- **Сетевые эксперименты** проводятся только в изолированной Linux-среде и на loopback Windows с синтетическим трафиком; действующее подключение хоста не изменялось.

## Ежедневное использование

```powershell
# из корня рабочей копии (Windows, PowerShell)
$env:JAVA_HOME = '<путь к JDK 17>'
$env:ANDROID_HOME = '<путь к SDK>'
$env:GRADLE_USER_HOME = '<каталог кэшей Gradle>'
python scripts/infra/check-environment.py --profile build --report env-check.json
.\gradlew.bat testDebugUnitTest :engine:test :app:assembleDebug
```

Linux-среда: `ssh` в VM (или WSL), репозиторий клонируется отдельно; команды проверок — из раздела «Воспроизведение». Результаты и журналы сохраняются вне репозитория; в репозиторий публикуются только переносимые материалы и обезличенные сводки.
