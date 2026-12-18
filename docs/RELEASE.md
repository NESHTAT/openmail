**Exchange через EWS.** В «Exchange — свой сервер» выберите «EWS · HTTPS». Можно указать имя или полный адрес `https://mail.example.org/EWS/Exchange.asmx`. Экспериментальный режим чтения требует Basic через HTTPS и публичного адреса. NTLM, Kerberos и ActiveSync не поддерживаются.

[Попробовать без установки](https://openmail.neshtat.ru/) · [Подключение почты](https://github.com/NESHTAT/openmail/blob/v0.1.0-alpha.14/docs/GUIDE.md#подключение-почты)

**Свой SMTP.** В «Настройки → Почта» укажите адрес отправителя и отдельные данные SMTP. Поддерживаются TLS 465 и обязательный STARTTLS 587. Проверка входа не отправляет письмо.

### Скачать

| Система | Архив |
|---|---|
| macOS 13+ · Apple Silicon | [Скачать DMG](https://github.com/NESHTAT/openmail/releases/download/v0.1.0-alpha.14/OpenMail-macOS-arm64.dmg) |
| Windows · x64 | [Скачать ZIP](https://github.com/NESHTAT/openmail/releases/download/v0.1.0-alpha.14/OpenMail-Windows-x86_64.zip) |
| Ubuntu 24.04 · x64 | [Скачать DEB](https://github.com/NESHTAT/openmail/releases/download/v0.1.0-alpha.14/OpenMail-Linux-x86_64.deb) |

На Windows распакуйте ZIP целиком в новую папку и запустите `OpenMail.exe`. В Ubuntu установите DEB и откройте OpenMail из меню приложений. Linux ZIP — экспериментальная сборка для систем с доступными пользовательскими пространствами имён. На Mac перенесите `OpenMail.app` из DMG в «Программы». Сборка без Developer ID и нотариализации, macOS может заблокировать запуск.

### Что попробовать

- Откройте в демоящике письмо про макеты «Орбиты».
- Нажмите «Ответить», введите текст и выберите «Проверить отправку».
- Нажмите «Проверить без отправки» и откройте «Исходящие». Демо не подключается к SMTP.

### Перед установкой

Сверьте SHA-256 с файлом `.sha256` рядом с архивом.

**Обновление с предыдущей альфа-версии.** Остановите приложение и сохраните копию каталога данных целиком вместе с ключом. Миграции выполняются при запуске.

**Ограничения.** Проверены демоданные и тестовые SMTP, IMAP и EWS. Реальные провайдеры и доставка писем во внешние ящики не проверены. OCR доступен в серверной версии. macOS-сборка без нотариализации Apple.

[Инструкция и исходники](https://github.com/NESHTAT/openmail/tree/v0.1.0-alpha.14) · [Результаты проверок](https://github.com/NESHTAT/openmail/blob/v0.1.0-alpha.14/docs/QUALIFICATION.md)
