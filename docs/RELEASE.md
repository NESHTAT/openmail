**Предпросмотр вложений.** Открывайте изображения JPEG и PNG, текст TXT и таблицы CSV прямо в письме. Файлы до 1 МБ. В серверной версии также доступен текст PDF, DOCX и XLSX без исходной вёрстки. Просмотр не сохраняет содержимое в поиске.

[Попробовать без установки](https://openmail.neshtat.ru/) · [Предпросмотр вложений](https://github.com/NESHTAT/openmail/blob/v0.1.0-alpha.16/docs/GUIDE.md#предпросмотр-вложений)

### Скачать

| Система | Архив |
|---|---|
| macOS 13+ · Apple Silicon | [Скачать DMG](https://github.com/NESHTAT/openmail/releases/download/v0.1.0-alpha.16/OpenMail-macOS-arm64.dmg) |
| Windows · x64 | [Скачать ZIP](https://github.com/NESHTAT/openmail/releases/download/v0.1.0-alpha.16/OpenMail-Windows-x86_64.zip) |
| Ubuntu 24.04 · x64 | [Скачать DEB](https://github.com/NESHTAT/openmail/releases/download/v0.1.0-alpha.16/OpenMail-Linux-x86_64.deb) |

На Windows распакуйте ZIP целиком в новую папку и запустите `OpenMail.exe`. В Ubuntu установите DEB и откройте OpenMail из меню приложений. Linux ZIP — экспериментальная сборка для систем с доступными пользовательскими пространствами имён. На Mac перенесите `OpenMail.app` из DMG в «Программы». Сборка без Developer ID и нотариализации, macOS может заблокировать запуск.

### Что попробовать

- В демоящике откройте письмо про макеты «Орбиты».
- Нажмите «Просмотр» у «План экранов.csv». Закройте таблицу клавишей Esc.
- Откройте «Скан заказа.jpg» и увеличьте изображение.

### Перед установкой

Сверьте SHA-256 с файлом `.sha256` рядом с архивом.

**Обновление с предыдущей альфа-версии.** Остановите приложение и сохраните копию каталога данных целиком вместе с ключом. Миграции выполняются при запуске.

**Ограничения.** Проверены демоданные и тестовые SMTP, IMAP и EWS. Реальные провайдеры и доставка писем во внешние ящики не проверены. OCR доступен в серверной версии. macOS-сборка без нотариализации Apple.

[Инструкция и исходники](https://github.com/NESHTAT/openmail/tree/v0.1.0-alpha.16) · [Результаты проверок](https://github.com/NESHTAT/openmail/blob/v0.1.0-alpha.16/docs/QUALIFICATION.md)
