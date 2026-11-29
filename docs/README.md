# Documentation

## Tracker 2.1.1 stable

- [Release notes and verification limits](releases/2.1.1.md)
- [English guide](guides/Tracker-2.1.1-Guide-EN.md) · [Русская инструкция](guides/Tracker-2.1.1-Guide-RU.md)
- [Physical U1 results on beta.12](development/beta12-printer-validation-2026-11-29.md)
- [Preparation and source provenance](development/stable-2.1.1-preparation-2026-11-29.md)

[Download Mac arm64 and Windows x64](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/tag/v2.1.1). Error/resume is simulator-only; Windows with a physical U1 remains unverified.

## Tracker 2.1.1 beta

- [Local beta.12: spool colors and observed usage in correction](releases/2.1.1-beta.12.md) · [Development handoff](development/history-form-beta12-2026-11-28.md)
- [Local beta.11: one consumption source and print-end reminder](releases/2.1.1-beta.11.md) · [Development handoff](development/cancel-authority-beta11-2026-11-28.md)
- [Local beta.10: forecast during recoverable errors](releases/2.1.1-beta.10.md)
- [Local beta.8: long G-code transfers and history recovery](releases/2.1.1-beta.8.md) · [Development handoff](development/long-print-beta8-2026-11-27.md)
- [English user guide](guides/Tracker-2.1-Beta-Guide-EN.md) · [Русская инструкция](guides/Tracker-2.1-Beta-Guide-RU.md)
- [Release notes](releases/2.1.1-beta.1.md)
- [Local beta.3: forecasts only from head assignments](development/forecast-heads-2026-11-27.md)
- [Local beta.4: immediate original-head forecasts and Orca overrides](development/forecast-initial-heads-2026-11-27.md)

## Tracker 2.1.0rc3 — dashboard and RFID candidate

- [Запуск Mac/Windows rc3](guides/start-2.1.0rc3-ru.md)
- [Изменения rc3](releases/2.1.0rc3-ru.md)
- [Ответ тестировщику rc3](releases/tester-reply-2.1.0rc3-ru.md)

## Tracker 2.1.0rc2

- [Новый дашборд после rc2: возможности и стендовая проверка](development/dashboard-bench-2026-11-19-ru.md)

- [RFID-модуль: отдельный архив, установка на стенде, OFF и откат](guides/rfid-module-0.8-rc2-ru.md)
- [Сравнение u1control и Tracker по исходникам](development/u1control-comparison-2026-11-19-ru.md)

- [Запуск Mac/Windows](guides/start-2.1.0rc2-ru.md)
- [Изменения](releases/2.1.0rc2-ru.md)
- [Ответ тестировщику](releases/tester-reply-2.1.0rc2-ru.md)
- [Общий ID катушки и две метки](guides/rfid-common-roll-id-ru.md)

## Previous 1.3.2 documentation

- [Spoolman integration (RU)](guides/spoolman-ru.md) · [English](guides/spoolman-en.md)
- [1.3.2 release notes](releases/1.3.2.md)
- [1.3.1: completed-print forecast fix](releases/1.3.1.md)
- [1.3.0 release notes](releases/1.3.0.md)

## General guides and previous 1.2.1 release

- [English user guide](guides/en.md)
- [Русская инструкция](guides/ru.md)
- [Release notes and validation](releases/1.2.1.md)
- [Development, tests and desktop builds](development.md)
- [Windows offline testing](../dev/windows_slice_check/README_RU.md) — **Windows GUI and real Snorca slicing remain untested**.

## Tracker 2.0 development

- [Установка и откат RFID-модуля: стендовый пакет (RU)](guides/rfid-module-install-ru.md) · [English](guides/rfid-module-install-en.md) · [Проверки](development/rfid-installation-2026-11-17.md)
- [Сверка RFID-драйвера U1 через SSH: только чтение (RU)](guides/u1-rfid-readonly-ssh-ru.md)
- [RFID: холодный старт, прерывания установки и откат на двух стендах](development/rfid-boot-lifecycle-2026-11-17.md)
- [RFID: чужие изменения системного слоя и независимый откат](development/rfid-overlay-recovery-2026-11-17.md)
- [RFID: условия остановки служб и read-only диагностика](development/rfid-service-preflight-2026-11-17.md)
- [RFID: выборочный загрузчик, стенд и нерешённая точка автозапуска U1](development/rfid-selective-loader-2026-11-17.md)
- [RFID: как запускается Bespok3d и почему без .debug теряется точка запуска](development/rfid-bespok-boot-anchor-2026-11-17.md)
- [RFID: выбранный вариант с .debug, проверка перед запуском и независимый откат](development/rfid-debug-loader-2026-11-17.md)
- [RFID: полученная диагностика U1 и защита запуска при потере модуля](development/rfid-audit-findings-optional-boot-2026-11-17.md)
- [U1: одна команда для диагностики overlay и процессов без установки](guides/u1-rfid-overlay-audit-ru.md)
- [Ручной режим без модуля и канал RFID (RU)](guides/manual-and-rfid-2.0-ru.md) · [English](guides/manual-and-rfid-2.0-en.md)
- [Номера столов Snorca: обязательная настройка для надёжного определения (RU)](guides/snorca-bed-identity-ru.md) · [English](guides/snorca-bed-identity-en.md)
- [Пользовательский кандидат 2.0: запуск и настройка](guides/user-candidate-2.0-ru.md)
- [Запуск отдельной стендовой сборки 2.0](guides/tracker-2.0-bench-ru.md)
- [История, ручная сверка и итоговая сборка](development/ready-build-2026-11-14.md)

- [Единый launcher, чтение UID и учёт на двух принтерах](development/unified-launcher-rfid-2026-11-13.md)

- [Настройки, восстановление, автодозаправка и macOS: результаты этапов](development/settings-recovery-native-2026-11-13.md)

- [Безопасная отправка Spoolman: реализация, тесты и ограничения](development/spoolman-delivery-2.0-2026-11-13.md)

## Spoolman test builds

- [Spoolman Preview: настройка и ограничения](guides/spoolman-preview-ru.md)

- [Preview 7 release notes](releases/spoolman-preview7.md)
- [Spoolman license and attribution](licenses/Spoolman-NOTICE.md)

- [План интеграции Spoolman](plans/spoolman-integration-ru.md)
- [Этап 1: контракт API и проверка сбоев](plans/spoolman-api-contract-ru.md)

## Previous versions

These documents describe earlier versions.

- **1.2 beta:** [Release notes](releases/1.2-beta.md) · [Published pre-release](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/tag/v1.2.0-beta)

- **1.1 beta:** [English](archive/1.1/guide-en.md) · [Русский](archive/1.1/guide-ru.md) · [Release notes](archive/1.1/release-notes.md)
- **1.0:** [English](archive/1.0/guide-en.md) · [Русский](archive/1.0/guide-ru.md) · [Reference](archive/1.0/reference.md) · [Step by step](archive/1.0/step-by-step.md) · [Russian overview](archive/1.0/overview-ru.md)

## Release preparation



The following are archived preparation texts for 1.2 beta; they are not instructions to publish again:

- [Review checklist](release-1.2-beta/REVIEW_RU.md)
- [GitHub release copy](release-1.2-beta/GITHUB_RELEASE_EN.md)

[Back to the project](../README.md)

- [Регистрация новой RFID-метки и привязка катушки: GUI и два процессных стенда](development/tag-registration-gui-2026-11-13.md)

- [Очередь регистрации RFID, сверка Spoolman и итоговые проверки 2.0](development/drawer-spoolman-unified-2026-11-13.md)

- [Tracker 2.1.1-beta.10: прогноз при возобновляемой ошибке](releases/2.1.1-beta.10.md)
- [Tracker 2.1.1-beta.9: цвет в списке катушек](releases/2.1.1-beta.9.md)
