<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/openmail-dark.svg">
  <img src="web/public/openmail.svg" width="240" alt="OpenMail">
</picture>

### Вся почта в одной ленте

**[Попробовать в браузере](https://openmail.neshtat.ru/)** · **[Скачать приложение](https://github.com/NESHTAT/openmail/releases)** · [Руководство](docs/GUIDE.md)

</div>

OpenMail объединяет несколько ящиков на вашем компьютере или сервере. **Пиксель** покажет, кому пора ответить, найдёт ваши обещания и поможет составить черновик.

![Письма проекта «Орбита» и сводка Пикселя с источниками](docs/projects.png)

## Первый запуск

1. [Скачайте OpenMail](https://openmail.neshtat.ru/#install). На Mac перенесите приложение из DMG в «Программы», на Windows распакуйте ZIP целиком и запустите `OpenMail.exe`, на Ubuntu установите пакет DEB. Почта откроется в отдельном окне.
2. Создайте локальный аккаунт и нажмите **«Открыть демонстрацию»**. Подключать почту или модель не нужно.
3. Спросите Пикселя **«Найди счета за последний месяц»**. Откройте письмо из ответа или найдите отправителя в «Контактах».

<details>
<summary><b>Нет архива? Запустить из исходников</b></summary>

Понадобятся [uv](https://docs.astral.sh/uv/) и [Node.js 22](https://nodejs.org/). В корне проекта выполните:

```sh
npm --prefix web ci
npm --prefix web run build
uv run --locked python -m scripts.local
```

Откройте [OpenMail](http://127.0.0.1:18080/app). Для остановки нажмите Ctrl+C.

</details>

**Версия 0.1 alpha.** Письма хранятся на вашем компьютере или сервере. OpenMail читает почту и сохраняет черновики. [Отправка через SMTP](docs/GUIDE.md#отправка-и-исходящие) доступна после подтверждения для поддерживаемых ящиков. Перед передачей письма облачной модели Пиксель спросит разрешение.

[Подключить почту](docs/GUIDE.md#подключение-почты) · [Планы](docs/ROADMAP.md) · [Безопасность](SECURITY.md) · [Разработка](CONTRIBUTING.md) · [Apache 2.0](LICENSE) · [НЕШТАТ](https://github.com/NESHTAT)
