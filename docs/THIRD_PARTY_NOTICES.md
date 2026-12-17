# Предварительный аудит · 16.12.2026

Windows и Linux: [Electron 45.8.1](https://github.com/electron/electron/releases/tag/v45.8.1) (MIT), лицензии поставляются в `LICENSE` и `LICENSES.chromium.html`. Лицензия OpenMail — `LICENSE-OpenMail`. Для каждой платформы проверяется SHA-256 архива Electron.

macOS: [Sparkle 2.11.0](https://github.com/sparkle-project/Sparkle/releases/tag/2.11.0) (MIT). Текст лицензии включён в `OpenMail.app/Contents/Resources/Sparkle-LICENSE`. Сборка сверяет SHA-256 дистрибутива.

Начертание OpenMail: Manrope, SIL OFL 1.1, текст в `web/public/Manrope-LICENSE`.

OCR: Pillow (MIT-CMU), Tesseract (Apache-2.0), языковые пакеты rus/eng и утилита `pdftoppm` из Poppler (GPL). CLI-компоненты устанавливаются из Debian при сборке контейнера parser, их двоичные файлы не входят в ZIP исходников.

Для локального извлечения текста добавлены [pypdf 7.4.0](https://pypi.org/project/pypdf/7.4.0/) (BSD-3-Clause) и [defusedxml 0.7.1](https://pypi.org/project/defusedxml/0.7.1/) (PSFL), лицензии сверены по установленным метаданным. Inter: SIL OFL, текст в `web/public/Inter-LICENSE`.

Сверены публичные метаданные GitHub, PyPI (Requires-Python и прямые зависимости), лицензии и API. Дата в таблице — последний push по GitHub, не дата стабильного релиза. Ссылки — объекты исследования, не список поставки.

|Источник|Срез, лицензия|Совместимость и решение|
|---|---|---|
|[Roundcube](https://github.com/roundcube/roundcubemail)|15.12, GPL-3.0 с исключениями|PHP/Composer, ориентир интерфейса, без переноса кода|
|[Thunderbird](https://github.com/mozilla/releases-comm-central/blob/master/mail/moz.build)|[162.0](https://product-details.mozilla.org/1.0/thunderbird_versions.json), MPL-2.0 для проверенного файла|Gecko/C++/JS, ориентир цепочек, не библиотека для backend|
|[Mailpit](https://github.com/axllent/mailpit)|13.12, MIT|Go, отдельный тестовый SMTP, не IMAP|
|[Stalwart](https://github.com/stalwartlabs/stalwart)|[AGPL-3.0/коммерческая](https://github.com/stalwartlabs/stalwart/blob/main/README.md)|Rust, отдельный сервер; не встраивать, для теста достаточно узкого стенда|
|[imap-tools](https://pypi.org/project/imap-tools/)|1.17.2 Apache-2.0|Python ≥3.8, без обязательных зависимостей; альтернатива imaplib|
|[aiosmtplib](https://pypi.org/project/aiosmtplib/)|5.1.3 MIT|Python ≥3.10, без обязательных зависимостей; не нужен для синхронного OTP|
|[Graph SDK](https://pypi.org/project/msgraph-sdk/)|1.67.0 MIT|Python ≥3.10, azure-identity/Kiota; позже delegated Mail.Read|
|[Gmail API](https://www.googleapis.com/discovery/v1/apis/gmail/v1/rest)|[Python client](https://pypi.org/project/google-api-python-client/) 2.204.1 Apache-2.0|Python ≥3.10, google-auth/httplib2; сервис имеет отдельные условия, позже gmail.readonly|
|[Docling](https://pypi.org/project/docling/)|2.159.0 MIT|Python ≥3.10,<4, docling-slim[standard]; модели и парсеры требуют отдельного аудита|
|[Hermes Agent](https://github.com/NousResearch/hermes-agent/blob/main/LICENSE)|16.12, корневой MIT, GitHub NOASSERTION|Python, инструменты общего назначения избыточны; не импортировать|
|[Promptfoo](https://github.com/promptfoo/promptfoo)|16.12, MIT|Node.js, кандидат для offline eval на синтетике, не runtime|

Все проверенные диапазоны Python допускают 3.12. Это не проверка совместной установки. Перед распространением сформировать SBOM и notices из обоих lock-файлов, проверить транзитивные лицензии, образы, шрифты и веса моделей.
