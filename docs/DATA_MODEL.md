# Целевая модель (не перечень готовых таблиц)

Реализованные расширения `172cf1cb554c` и `df76ae9ed385`: `documents` имеет ключ `(message, part)` с нумерацией от нуля по именованным MIME-частям, SHA-256 исходных байтов, версию извлечения и текст. `memory` ссылается на письмо и опционально на `(message, part)`; при удалении срабатывает каскад. `quote` неизменна, `note`, `kind` (fact/mine/theirs), `due` (ISO-дата без времени) и `state` обновляются с проверкой `revision`. Владелец определяется через письмо и ящик, не передаётся клиентом.

* User → LoginSession, одноразовые Challenge с назначением, TTL, лимитом попыток и временем погашения. Organization через Membership не даёт прав чтения.
* User 1:N MailAccount (режим, TLS host, encrypted credential, глубина, статус, поколение). MailFolder уникальна по account + wire name. SyncState на папку: UIDVALIDITY, max UID, last complete scan, lease, retry_at.
* EmailMessage UNIQUE(account, folder, UIDVALIDITY, UID); Message-ID и References — неуникальные подсказки для EmailThread внутри ящика. Contact — нормализованный адрес в рамках владельца. Attachment — part id, hash, размер, MIME, состояние карантина.
* EmailClassification, EmailSummary, ExtractedTask, Commitment, Draft → SourceReference (message, part, диапазон, цитата, hash). Версия результата = ревизия источника + алгоритм/модель + версия инструкции. Правки пользователя приоритетнее переанализа.
* ExtractedTask: предложено → принято/отклонено → выполнено/отменено. Commitment хранит сторону и отдельное подтверждение. Memory только из подтверждённого источника с редактированием и удалением.
* AgentSession → AgentAction → AuditEvent (метаданные). ApprovalRequest в будущем привязан к hash всех получателей, темы, тела и файлов; одноразовый, новая версия аннулирует старую.
* AutomationRule → Job (unique rule, interval, input version) → Notification. Бюджет резервируется до вызова. Сводка с несколькими источниками инвалидируется при удалении любого из них.
* Граница доступа — владелец, затем аккаунт, затем ресурс. Для зависимых записей — внешние ключи с каскадом; для объектов вне SQL — журнал очистки и повтор. Экспорт без секретов, токенов, кодов и служебных хешей.
