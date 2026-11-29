# Продолжение после beta.10 — 28.11.2026

Checkout: `/Volumes/Projects/snapmaker-tracker/output/error-forecast-2026-11-28`, ветка `fix/error-forecast`. Основа — замороженный архив выданной beta.9 поверх commit `3b02ec8ff36d95593a409809a299511c6f1a342b`. Пользовательский основной checkout не синхронизировался.

Артефакты: `/Volumes/Projects/snapmaker-tracker/output/delivery-2.1.1-beta.10/`. Для следующих изменений брать source.tar.gz и source-manifest.json из этой папки. Commit сборки отмечен dirty: точное содержимое устанавливается по архиву и manifest, а не только по HEAD.

Исправлены четыре части пути прогноза: ProfileHistory обновляет наблюдение текущего задания и при error; ReadOnlyMoonraker запрашивает webhooks; MotionLifecycle сохраняет план при подтверждённой готовности MCU и той же истории; модель и dashboard допускают error. Ошибка не разрешает новый запуск guard, повторное чтение G-code или списание. Проверки свежести, привязки, quarantine и terminal status сохранены.

Итоговый ZIP распакован в validated и проверен по SHA256. Стенд `dev/labs/uid_candidate_bench/error_forecast.py` требует --exe, --expected-sha, --output; версия по умолчанию 2.1.1-beta.10. Контроль на старой beta.9 падает именно на исчезновении прогноза в error; beta.10 проходит остановку, paused/error с продолжением, однократное списание и одну строку истории после перезапуска/переподключения. 44 снимка DOM за 9 секунд в raw error сохраняют прогноз.

Дополнительно: отмена после error с подтверждением 298 мг; критическая остановка без автоматического списания и с предложением 298 мг; замена без UID делит расход 298/149 мг; медленный многоцветный G-code и цветной список катушек проходят. Общий pytest: 1583 passed, 3 skipped. После добавления проверки запроса webhooks отдельно прошли 23 теста error forecast (22 из них входили в общий прогон).

Все проверки без видимых окон: TRACKER_BENCH_HEADLESS=1, временные профили, loopback, headless Chromium. Реальный U1, установленный Tracker и пользовательские остатки не использовались. Нативное окно macOS и Windows GUI не проверены. Сборка не установлена и не опубликована.

Результаты, логи, контрольные суммы и ограничения: verification-report-RU.md, verification-summary.json, verification/ рядом с ZIP.

Lazyweb: https://www.lazyweb.com/report/lazyweb/4701f35e-c878-4518-ac4e-68b793e89eea/?source=create. Загружен только синтетический снимок стенда. Браузер не открывался по прямому запрету пользователя.
