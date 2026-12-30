<div align="center">

**English** · [Русский](README.ru.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/openmail-dark.svg">
  <img src="web/public/openmail.svg" width="240" alt="OpenMail">
</picture>

### All your inboxes in one feed

**[Try the demo](https://openmail.neshtat.ru/en.html#example)** · **[Download alpha.39](https://github.com/NESHTAT/openmail/releases/tag/v0.1.0-alpha.39)** · [First run](#first-run) · [Guide in Russian](docs/GUIDE.md) · [Apache 2.0](LICENSE)

</div>

OpenMail combines several mailboxes on your computer or server. **Pixel** highlights messages that need a reply, finds commitments you made and helps draft responses.

**New in alpha.39:** switching messages in the unified inbox no longer sorts unchanged mailboxes again. In a local Chromium test with 100,000 synthetic messages, median time from click to subject change fell from 51.2 to 5.3 ms. This measures navigation after loading, not network speed.

On macOS, Windows and Linux you can search TXT and CSV files without a separate server. In the demo inbox, select **Прочитать локально** (Read locally) for `План экранов.csv` and ask Pixel `Во вложениях: каталог` (Search attachments for “catalog”).

On the website, mark a task and edit a reply to a fictional email. In the app, group correspondence by project and open the messages behind Pixel’s summary.

[![Orbit project messages and Pixel’s summary with sources](docs/projects.png)](docs/GUIDE.md#проекты)

## First run

1. [Choose a build](https://openmail.neshtat.ru/en.html#install) for macOS 13+ (Apple Silicon), Windows x64 or Ubuntu 24.04 x64. [Install and open the app](docs/GUIDE.md#первый-запуск). You don’t need Python, Node.js or Docker. Apple has not notarized the Mac build, so macOS may block it.
2. Create a local account and select **Открыть демонстрацию** (Open demo). You don’t need a mailbox or a model.
3. In the Orbit (Орбита) project email, type a reply under **Черновик** (Draft). Wait for **Сохранено** (Saved). Reopen the message to see your draft.

<details>
<summary><b>Run alpha.39 from source</b></summary>

Install Git, [uv](https://docs.astral.sh/uv/) and [Node.js 22](https://nodejs.org/). In an empty directory, run:

```sh
git clone --branch v0.1.0-alpha.39 --depth 1 https://github.com/NESHTAT/openmail.git
cd openmail
npm --prefix web ci
npm --prefix web run build
uv run --locked python -m scripts.local
```

Open [registration](http://127.0.0.1:18080/register) and follow steps 2–3. Press Ctrl+C to stop. The database and key remain in `secrets/local/`. For work on `main`, see [Contributing](CONTRIBUTING.md).

</details>

## Data and limitations

**This is a prerelease.** [Tests](docs/QUALIFICATION.md) used fictional messages. Compatibility with live email providers is still unverified.

- Messages and drafts stay on your computer or server. The database stores readable text, so use an encrypted disk. [Restoring a backup](docs/GUIDE.md#резервные-копии) requires the original key.
- OpenMail reads mail via IMAP and Exchange EWS. [Sending via SMTP](docs/GUIDE.md#отправка-и-исходящие) requires confirmation.
- Pixel runs locally by default. With your consent, [cloud chat](docs/GUIDE.md#чат-с-пикселем) sends your question and up to four previous question–answer pairs to the model. Attaching an email requires separate confirmation for each request.

[Connect email](docs/GUIDE.md#подключение-почты) · [Roadmap](docs/ROADMAP.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [NESHTAT](https://github.com/NESHTAT)

## Key terms

- **Draft** — a saved reply that has not been sent.
- **Checksum** — a value calculated from the file’s bytes to detect differences between versions.
- **IMAP / EWS** — interfaces for reading messages from a mail server or Microsoft Exchange.
- **SMTP** — the protocol used to send outgoing mail.
