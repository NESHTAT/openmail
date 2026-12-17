**Первый открытый выпуск OpenMail от НЕШТАТ.** Соберите письма из разных ящиков, проверьте, кто ждёт ответа, и сохраните договорённости вместе с цитатами.

[Попробовать без установки](https://neshtat.github.io/openmail/) · [Подключить почту](https://github.com/NESHTAT/openmail/blob/v0.1.0-alpha.1/docs/GUIDE.md#подключение-почты)

![Демонстрационная переписка в OpenMail](https://raw.githubusercontent.com/NESHTAT/openmail/v0.1.0-alpha.1/docs/folders.png)

### Скачать

| Система | Архив |
|---|---|
| macOS · Apple Silicon | [Скачать для Mac](https://github.com/NESHTAT/openmail/releases/download/v0.1.0-alpha.1/OpenMail-macOS-arm64.zip) |
| Windows · x64 | [Скачать для Windows](https://github.com/NESHTAT/openmail/releases/download/v0.1.0-alpha.1/OpenMail-Windows-x86_64.zip) |
| Linux · x64 | [Скачать для Linux](https://github.com/NESHTAT/openmail/releases/download/v0.1.0-alpha.1/OpenMail-Linux-x86_64.zip) |

Распакуйте ZIP и запустите `OpenMail` или `OpenMail.exe`. В браузере создайте локальный аккаунт и выберите **«Открыть демонстрацию»**. Для демонстрации ключи и доступ к почте не нужны.

### Что попробовать

Откройте демоящик, включите пример в «Отправленных» и спросите Пикселя: «Кто мне не ответил?». Сводка и поиск обещаний работают локально. Письма на сервере не изменяются.

### Перед установкой

Сверьте SHA-256 с файлом `.sha256` рядом с архивом.

**Данные.** Это первый предварительный выпуск. Если использовали раннюю локальную сборку, перед обновлением остановите её и сохраните каталог данных целиком вместе с ключом. Миграции выполняются при запуске.

**Ограничения.** Проверены демоданные и тестовый IMAP. Подключение реальных провайдеров требует дополнительной проверки. Клиент не отправляет письма. OCR доступен в серверной версии. macOS-сборка без нотариализации Apple. Сборка для платформы не заменяет проверку запуска на ней.

[Инструкция и исходники](https://github.com/NESHTAT/openmail/tree/v0.1.0-alpha.1) · [Результаты проверок](https://github.com/NESHTAT/openmail/blob/v0.1.0-alpha.1/docs/QUALIFICATION.md)
