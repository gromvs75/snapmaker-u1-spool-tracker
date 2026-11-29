# Где продолжать работу после beta.8

Изолированный checkout: `/Volumes/Projects/snapmaker-tracker/output/long-print-recovery-2026-11-27`, ветка `fix/long-print-recovery`. Основа — архив выданных исходников beta.7 поверх commit `3b02ec8ff36d95593a409809a299511c6f1a342b`. Основной рабочий каталог пользователя не синхронизировался и не перезаписывался.

Архив и результаты: `/Volumes/Projects/snapmaker-tracker/output/delivery-2.1.1-beta.8/`. Проверяемый бинарник извлечён из итогового ZIP в `validated/Snapmaker-Tracker-2.1-Candidate.app`.

Основной новый сценарий: `dev/labs/uid_candidate_bench/long_print.py`. Без `--exe` запускает исходники; с `--exe` проверяет бинарник. Все адреса тестовых устройств — localhost, профили отдельные, `TRACKER_BENCH_HEADLESS=1`; нативные окна/значки запрещены по просьбе пользователя. Исходные регрессии — `tests/test_long_print_recovery.py`. Проверка остановки/замены — `dev/labs/stop_error_runout/acceptance.py`.

Частная диагностика проблемной печати: `/Volumes/Projects/snapmaker-tracker/output/tail-print-audit-2026-11-27/`. `snapshot.sqlite` получен через read-only SQLite backup установленного профиля; анализ и изменения — исключительно в копиях. В установленный профиль не записывать, принтер не трогать. Не упаковывать эту базу/журналы в публичные исходники.

Следить за разделением результатов: стенд подтверждает исправление воспроизведённой цепочки; реальная печать после установки beta.8 ещё не проверена. Windows GUI остаётся непроверенным.

Пожелание о цветном кружке в списке катушек без UID реализовано в beta.9. Продолжение: [spool-color-beta9-2026-11-28.md](spool-color-beta9-2026-11-28.md).
