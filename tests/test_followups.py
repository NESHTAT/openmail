import json
from datetime import UTC, datetime, timedelta

import pytest

from backend.db import accounts, engine, messages
from backend.followups import annotate_batches, inferred_cards, outgoing
from backend.intelligence import analyze
from backend.worker import record


@pytest.mark.parametrize(
    "body,task,promise",
    [
        ("Пример: «Текст\nПришлите счёт.\nПришлю чек.\nКонец».", "", ""),
        ('Example: "Hello\r\nPlease send details.\r\nI will reply.\r\nThanks"', "", ""),
        ("Справка: «Проверьте «Маяк». Пришлю ответ.»", "", ""),
        ("Example: “Please send “Plan”. I will check it.”", "", ""),
        ("Образец: «План\nОтвет не нужен.\nКонец».\nПришлю акт.", "", "Пришлю акт."),
        ("Проверьте акт.\n«Текст\nОтвет не нужен.\nКонец»", "Проверьте акт.", ""),
        ("«Начало\nFrom: Demo\nКонец»\nПроверьте итог.", "Проверьте итог.", ""),
        ("«Фраза\nПришлю чек.» Пришлите акт.", "Пришлите акт.", ""),
        ("Пример: «обрыв\nПришлите план.", "Пришлите план.", ""),
        ("Пришлю «План» завтра.", "", "Пришлю «План» завтра."),
        ("> «Цитата\nПроверьте акт.\n> Конец»", "Проверьте акт.", ""),
        ("Проверьте акт.\nFrom: Demo\nПришлю чек.", "Проверьте акт.", ""),
    ],
)
def test_quoted_blocks(body, task, promise):
    result = analyze("", body)
    assert result["requests"] == ([task] if task else [])
    assert result["reply"] == bool(task)
    assert outgoing(body) == ([promise] if promise else [], task)


def test_ambiguous_marks_and_wrapped_titles():
    assert outgoing('Монитор 24"\nПришлю договор завтра.\nМонитор 27"') == (
        ["Пришлю договор завтра."],
        "",
    )
    assert outgoing('Пример: «Название "Маяк\nПришлю договор.\nКонец»') == ([], "")
    promise = "Пришлю «План\nпроекта» завтра."
    request = "Проверьте «План\r\nпроекта» сегодня."
    assert outgoing(promise + "\n" + request) == ([promise], request)
    assert analyze("", request)["requests"] == [request]


@pytest.mark.parametrize(
    "body,expected",
    [
        ("Пришлю договор.", ["Пришлю договор."]),
        ("Надеюсь, что пришлю договор.", []),
        ("Скорее всего, отправлю договор.", []),
        ("Вероятно, проверю проект.", []),
        ("Думаю, что подготовлю отчёт.", []),
        ("Обещаю попробовать отправить отчёт.", []),
        ("I hope I will send the draft.", []),
        ("Perhaps I'll send the draft.", []),
        ("I will send the draft.", ["I will send the draft."]),
        ("Пришлю договор. Договор уже отправил.", []),
        ("Пришлю договор. Уже отправила договор.", []),
        ("Отправлю договор. Отправку договора отменяю.", []),
        ("Пришлю договор. Договор отправлять больше не нужно.", []),
        ("I will send the report. I already sent the report.", []),
        ("Пришлю договор. Счёт уже отправил.", ["Пришлю договор."]),
        ("Проверю договор. Договор уже отправил.", ["Проверю договор."]),
        ("Пришлю договор. > Договор уже отправил.", ["Пришлю договор."]),
        ("Пришлю договор.\n«Договор уже отправил.»", ["Пришлю договор."]),
        ("Пришлю договор. Пришлю счёт. Договор уже отправил.", ["Пришлю счёт."]),
        ("Договор уже отправил. Пришлю договор.", ["Пришлю договор."]),
        ("Пришлю договор. Договор уже отправил?", ["Пришлю договор."]),
        ("Пришлю договор. Коллега уже отправил договор.", ["Пришлю договор."]),
        ("Пришлю договор. Договор ещё не отправил.", ["Пришлю договор."]),
        ("Пришлю договор. Договор уже отправил. Пришлю договор.", ["Пришлю договор."]),
    ],
)
def test_promise_status(body, expected):
    assert outgoing(body)[0] == expected


@pytest.mark.parametrize(
    "body,expected",
    [
        ("Возможно, пришлю макет завтра.", []),
        ("Maybe I will send the draft tomorrow.", []),
        ("Пришлю макет завтра. Уже прислал макет.", []),
        ("I will send the draft tomorrow. I have already sent the draft.", []),
        ("Отправлю отчёт завтра. Передумал, не отправлю отчёт.", []),
        ("I will send the draft tomorrow. I will not send the draft after all.", []),
        (
            "Пришлю макет завтра. Уже прислал отчёт. Уже проверил макет.",
            ["Пришлю макет завтра."],
        ),
        (
            "I will send the draft tomorrow. Alex has already sent the draft. Have I sent the draft?",
            ["I will send the draft tomorrow."],
        ),
    ],
)
def test_promise_status_with_deadline(body, expected):
    assert outgoing(body)[0] == expected


def test_promise_status_ambiguous_delivery_and_author():
    assert outgoing("Может, пришлю договор завтра.")[0] == []
    assert outgoing("Пришлю договор. Договор я уже отправил.")[0] == []
    assert outgoing("Пришлю отчёт. Пришлю отчёт завтра. Отчёт уже отправил.")[0] == [
        "Пришлю отчёт.",
        "Пришлю отчёт завтра.",
    ]


def test_promise_status_does_not_guess_which_document():
    for promise, update in [
        ("Пришлю договор №12.", "Договор №13 уже отправил."),
        ("Пришлю договор «Маяк».", "Договор «Парус» уже отправил."),
        ("Пришлю договор.", "Черновик договора уже отправил."),
        ("Пришлю договор.", "Если договор уже отправил, напомни."),
        ("Пришлю договор.", "Коллега написал: «Договор уже отправил»."),
        ("Пришлю договор.", "Договор уже отправил вчера другой отдел."),
        ("I will send the report.", "I already sent the report to another team."),
        ("I will send the report.", "I already sent the report?"),
        ("I will send the report.", "We already sent the report."),
        ("I will send the report.", "I already sent a report."),
        ("Мы отправим договор.", "Я уже отправил договор."),
    ]:
        assert outgoing(promise + "\n" + update)[0] == [promise]


def test_promise_status_preserves_confirmed_memory_and_other_messages(register, monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("Promise reports must remain local")

    monkeypatch.setattr("backend.main.converse", unexpected)
    client = register[0]()
    box = client.post("/api/accounts", json={"demo": True}).json()
    promise = "Пришлю договор."
    rows = []
    for uid, body in enumerate(
        [promise, f"{promise} Договор уже отправил. Пришлите адрес."], start=1
    ):
        item = dict(
            sender="demo@example.org",
            recipients="editor@example.org",
            thread="contract",
            body=body,
            subject="Договор",
            received=int(datetime.now(UTC).timestamp()) + uid - 3,
            files=[],
        )
        rows.append(record(box, "status", uid, True, item, "SENT"))
    with engine.begin() as db:
        db.execute(messages.insert(), rows)

    def sources(question):
        response = client.post(
            "/api/agent/" + box,
            json=dict(
                question=question,
                ai=dict(consent=True, base="https://fixture.invalid", model="test"),
            ),
        )
        assert response.is_success and response.json()["localReport"]
        return response.json()["sources"]

    assert [s["id"] for s in sources("Что я обещал?")] == [rows[0]["id"]]
    assert [s["id"] for s in sources("Кто мне не ответил?")] == [rows[1]["id"]]
    result = client.post(
        "/api/memory/confirm/" + rows[1]["id"],
        json=dict(confirmed=True, kind="mine", note="Проверить отправку", quote=promise),
    )
    assert result.is_success
    memory = "/api/memory/" + box
    before = client.get(memory).json()
    assert before[0]["state"] == "active"
    assert result.json() in [s["key"] for s in sources("Что я обещал?")]
    assert client.get(memory).json() == before


@pytest.mark.parametrize(
    "first,revision",
    [
        ("Пришлю договор в среду.", "Пришлю договор не в среду, а в пятницу."),
        ("Пришлю договор в среду.", "Пришлю договор в пятницу вместо среды."),
        ("Мы отправим акт во вторник.", "Мы отправим акт в четверг вместо вторника."),
        (
            "I will send the draft on Wednesday.",
            "I'll send the draft on Friday instead of Wednesday.",
        ),
    ],
)
def test_explicit_reschedule_keeps_only_the_verbatim_revision(first, revision):
    assert outgoing(first + "\n" + revision) == ([revision], "")
    rows = [sent_row(2, revision), sent_row(1, first)]
    list(annotate_batches([rows[:1], rows[1:]], []))
    assert [r["analysis"]["promises"] for r in rows] == [[revision], []]


@pytest.mark.parametrize(
    "update",
    [
        "Пришлю договор в пятницу вместо четверга.",
        "Пришлю акт в пятницу вместо среды.",
        "Пришлю договор в пятницу.",
        "Пришлю договор в пятницу вместо среды?",
        "Возможно, пришлю договор в пятницу вместо среды.",
        "«Пришлю договор в пятницу вместо среды.»",
        "Мы отправим договор в пятницу вместо среды.",
        "Пришлю договор в среду вместо среды.",
    ],
)
def test_unclear_reschedule_preserves_original(update):
    first = "Пришлю договор в среду."
    rows = [sent_row(2, update), sent_row(1, first)]
    next(annotate_batches([rows], []))
    assert rows[-1]["analysis"]["promises"] == [first]
    assert first in outgoing(first + "\n" + update)[0]


def test_reschedule_chain_and_later_delivery():
    first = "Пришлю договор в среду."
    second = "Пришлю договор в пятницу вместо среды."
    third = "Пришлю договор не в пятницу, а в субботу."
    for done in [False, True]:
        phrases = [first, second, third] + (["Договор уже отправил."] if done else [])
        rows = [sent_row(i, s) for i, s in enumerate(phrases, 1)][::-1]
        list(annotate_batches([[row] for row in rows], []))
        expected = [] if done else [third]
        assert [p for row in rows for p in row["analysis"]["promises"]] == expected
        assert outgoing("\n".join(phrases))[0] == expected


def test_reschedule_selects_only_the_named_day():
    first = "Пришлю договор в среду."
    second = "Пришлю договор в четверг."
    update = "Пришлю договор в пятницу вместо четверга."
    assert outgoing(" ".join([first, second, update]))[0] == [first, update]
    rows = [sent_row(2, update), sent_row(1, first + " " + second)]
    next(annotate_batches([rows], []))
    assert rows[1]["analysis"]["promises"] == [first]


def test_hidden_or_tentative_reschedule_cannot_replace_visible_promise():
    first = "Пришлю договор в среду."
    revision = "Пришлю договор в пятницу вместо среды."
    other = [f"Пришлю документ {n}." for n in range(8)]
    rows = [sent_row(2, " ".join(other + [revision])), sent_row(1, first)]
    next(annotate_batches([rows], []))
    assert rows[0]["analysis"]["promises"] == other
    assert rows[1]["analysis"]["promises"] == [first]
    assert outgoing(f"{first} При удаче пришлю договор в пятницу вместо среды.")[0] == [first]


@pytest.mark.parametrize("reverse", [True, False])
def test_conflicting_reschedules_do_not_replace_original(reverse):
    pair = [
        sent_row(2, "Пришлю договор в пятницу вместо среды."),
        sent_row(2, "Пришлю договор в субботу вместо среды.", id="conflict"),
    ]
    if reverse:
        pair.reverse()
    rows = pair + [sent_row(1, "Пришлю договор в среду.")]
    list(annotate_batches([[row] for row in rows], []))
    assert all(r["analysis"]["promises"] == [r["body"]] for r in rows)


def test_reschedule_does_not_move_confirmed_deadline(register):
    c = register[0]()
    box = c.post("/api/accounts", json={"demo": True}).json()
    first = "Пришлю договор в среду."
    revision = "Пришлю договор не в среду, а в пятницу."
    now = int(datetime.now(UTC).timestamp())

    def save(uid, text):
        row = sent_row(now - 3 + uid, text)
        for key in ("analysis", "folder", "id"):
            del row[key]
        item = record(box, "reschedule", uid, True, dict(**row, files=[]), "SENT")
        with engine.begin() as db:
            db.execute(messages.insert().values(**item))
        return item["id"]

    def sources():
        return c.post("/api/agent/" + box, json={"question": "Что я обещал?"}).json()["sources"]

    mid = save(1, first)
    assert first in sources()[0]["text"]
    ref = c.post(
        "/api/memory/confirm/" + mid,
        json=dict(confirmed=True, kind="mine", note="Договор", quote=first, due="2026-12-23"),
    )
    assert ref.is_success
    before = c.get("/api/memory/" + box).json()
    revised = save(2, revision)
    cards = sources()
    assert len(cards) == 2 and ref.json() in [s["key"] for s in cards]
    assert any(s["id"] == revised and revision in s["text"] for s in cards)
    assert c.get("/api/memory/" + box).json() == before


def sent_row(when, body, **changes):
    return {
        "id": str(when),
        "folder": "SENT",
        "sender": "demo@example.org",
        "recipients": "editor@example.org",
        "thread": "contract",
        "received": when,
        "subject": "Re: Документы",
        "analysis": {},
        "body": body,
        **changes,
    }


@pytest.mark.parametrize("reverse", [True, False])
def test_equal_timestamp_status_does_not_skip_a_promise(reverse):
    promise = "Пришлю договор."
    pair = [sent_row(2, promise), sent_row(2, "Договор уже отправил.", id="status")]
    if reverse:
        pair.reverse()
    old = sent_row(1, promise)
    list(annotate_batches([pair[:1], pair[1:] + [old]], []))
    assert old["analysis"]["promises"] == [promise]
    assert next(r for r in pair if r["id"] == "2")["analysis"]["promises"] == [promise]


@pytest.mark.parametrize("reverse", [True, False])
def test_two_promises_at_same_time_are_ambiguous(reverse):
    pair = [sent_row(2, "Пришлю договор сегодня."), sent_row(2, "Пришлю договор завтра.", id="b")]
    if reverse:
        pair.reverse()
    list(annotate_batches([[sent_row(3, "Отправил договор."), pair[0]], [pair[1]]], []))
    for row in pair:
        assert row["analysis"]["promises"] == [row["body"]]


def test_ambiguous_send_prevents_skipping_to_an_older_promise():
    rows = [
        sent_row(3, "Отправил договор."),
        sent_row(2, "Пришлю договор до конца месяца."),
        sent_row(1, "Пришлю договор."),
    ]
    next(annotate_batches([rows], []))
    for row in rows[1:]:
        assert row["analysis"]["promises"] == [row["body"]]


@pytest.mark.parametrize(
    "recent", ["Пришлю договор сегодня.", "Завтра пришлю договор.", "Пришлю договор в пятницу."]
)
def test_status_matches_nearest_dated_promise(recent):
    rows = [
        sent_row(3, "Договор уже выслал.", sender="Demo <demo@example.org>"),
        sent_row(2, recent),
        sent_row(1, "Пришлю договор."),
    ]
    next(annotate_batches([rows], []))
    assert rows[1]["analysis"]["promises"] == []
    assert rows[2]["analysis"]["promises"] == ["Пришлю договор."]


@pytest.mark.parametrize(
    "promise,status",
    [
        ("Пришлю договор.", "Договор уже отправил."),
        ("Отправлю договор завтра.", "Отправку договора отменяю."),
        ("I will send the draft.", "I already sent the draft."),
        ("I will send the draft.", "I will not send the draft after all."),
    ],
)
def test_thread_status_consumed_only_once(promise, status):
    rows = [
        sent_row(4, promise),
        sent_row(3, status, recipients="Editor <EDITOR@example.org>"),
        sent_row(2, promise),
        sent_row(1, promise),
    ]
    batches = list(annotate_batches([rows[:2], rows[2:]], []))
    assert [r["analysis"]["promises"] for batch in batches for r in batch] == [
        [promise],
        [],
        [],
        [promise],
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"folder": "INBOX"},
        {"folder": "ARCHIVE"},
        {"subject": "Automatic reply: Документы"},
        {"recipients": "other@example.org"},
        {"recipients": "editor@example.org, other@example.org"},
        {"recipients": ""},
        {"sender": "other@example.org"},
        {"thread": "other"},
        {"thread": ""},
        {"received": 1},
        {"received": 0},
        {"body": "Счёт уже отправил."},
        {"body": "Договор уже отправил?"},
        {"body": "Договор ещё не отправил."},
        {"body": "«Цитата\nДоговор уже отправил.\nКонец»"},
        {"body": "Пришлю договор. Договор уже отправил."},
    ],
)
def test_unrelated_status_cannot_hide_promise(changes):
    promise = "Пришлю договор."
    rows = [sent_row(2, "Договор уже отправил.") | changes, sent_row(1, promise)]
    assert next(annotate_batches([rows], []))[-1]["analysis"]["promises"] == [promise]


def test_thread_status_in_reports_and_incremental_mail(register):
    c = register[0]()
    box = c.post("/api/accounts", json={"demo": True}).json()
    path = "/api/mail/" + box
    promise = "Пришлю договор."
    now = int(datetime.now(UTC).timestamp())

    def item(uid, body):
        row = sent_row(now - 10 + uid, body)
        fields = {
            k: row[k] for k in ("body", "thread", "sender", "recipients", "subject", "received")
        }
        return record(box, "cross", uid, True, dict(**fields, files=[]), "SENT")

    def sources():
        response = c.post("/api/agent/" + box, json={"question": "Что я обещал?"})
        assert response.is_success
        return response.json()["sources"]

    original = item(1, promise + " Пришлю счёт. Подтвердите адрес?")
    later = item(2, "Договор уже отправил.")
    original["received"] = now - 400
    filler = [
        item(i, "Спасибо.") | {"thread": "other", "received": now - 8 - i} for i in range(3, 260)
    ]
    with engine.begin() as db:
        db.execute(messages.insert().values(**original))
        db.execute(messages.insert(), filler)
    assert len(sources()) == 2
    headers = {"Accept": "application/x-ndjson"}
    headers["X-Mail-Cursor"] = c.get(path, headers=headers).headers["X-Mail-Cursor"]
    with engine.begin() as db:
        db.execute(messages.insert().values(**later))
    delta = c.get(path, headers=headers)
    _, changed, end = map(json.loads, delta.content.splitlines())
    assert end is None
    old = next(r for r in changed if r["id"] == original["id"])
    assert old["analysis"]["promises"] == ["Пришлю счёт."]
    assert old["analysis"]["waiting"] == "Подтвердите адрес?"
    cards = sources()
    assert len(cards) == 1 and "Пришлю счёт." in cards[0]["text"]
    stream = c.get(path, headers={"Accept": "application/x-ndjson"})
    first, second, end = map(json.loads, stream.content.splitlines())
    assert later["id"] in {r["id"] for r in first}
    old = next(r for r in second if r["id"] == original["id"])
    assert old["analysis"]["promises"] == ["Пришлю счёт."]
    headers["X-Mail-Cursor"] = stream.headers["X-Mail-Cursor"]
    with engine.begin() as db:
        db.execute(messages.delete().where(messages.c.id == later["id"]))
    removed, changed, end = map(json.loads, c.get(path, headers=headers).content.splitlines())
    assert removed == {"replace": [later["id"]]} and end is None
    assert changed[0]["id"] == original["id"]
    assert changed[0]["analysis"]["promises"] == [promise, "Пришлю счёт."]
    assert len(sources()) == 2
    with engine.begin() as db:
        db.execute(messages.insert().values(**later))
    ref = c.post(
        "/api/memory/confirm/" + original["id"],
        json=dict(confirmed=True, kind="mine", note="Проверить договор", quote=promise),
    )
    assert ref.is_success
    assert ref.json() in [s["key"] for s in sources()]
    assert c.get("/api/memory/" + box).json()[0]["state"] == "active"


def test_thread_status_isolated_between_mailboxes(register):
    c = register[0]()
    first = c.post("/api/accounts", json={"demo": True}).json()
    with engine.begin() as db:
        db.execute(accounts.update().where(accounts.c.id == first).values(login="First demo"))
    second = c.post("/api/accounts", json={"demo": True}).json()
    assert isinstance(second, str) and second != first
    promise = "Пришлю договор."

    def item(box, uid, body):
        row = sent_row(uid, body)
        for key in ("analysis", "folder", "id"):
            del row[key]
        return record(box, "boxes", uid, True, dict(**row, files=[]), "SENT")

    with engine.begin() as db:
        db.execute(messages.insert(), [item(box, 1, promise) for box in (first, second)])
    headers = {"Accept": "application/x-ndjson"}
    path = "/api/mail/" + second
    cursor = c.get(path, headers=headers).headers["X-Mail-Cursor"]
    with engine.begin() as db:
        db.execute(messages.insert().values(**item(first, 2, "Договор уже отправил.")))
    assert c.get(path, headers=headers | {"X-Mail-Cursor": cursor}).status_code == 204
    for box, count in [(first, 0), (second, 1)]:
        answer = c.post("/api/agent/" + box, json={"question": "Что я обещал?"})
        assert len(answer.json()["sources"]) == count
        rows = c.get("/api/mail/" + box).json()
        assert sum(len(r["analysis"].get("promises", [])) for r in rows) == count


@pytest.mark.parametrize(
    "phrase,expected",
    [
        ("сегодня", "30.12.2024"),
        ("завтра", "31.12.2024"),
        ("послезавтра", "01.01.2025"),
        ("через три дня", "02.01.2025"),
        ("через 1 день", "31.12.2024"),
        ("через 7 дней", "06.01.2025"),
        ("через 365 дней", "30.12.2025"),
        ("до конца недели", "05.01.2025"),
        ("к следующему понедельнику", "06.01.2025"),
        ("к 29.02.2028", "29.02.2028"),
        ("до 31.12.2024", "31.12.2024"),
        ("до 29.02.2025", None),
        ("от 31.12.2024", None),
        ("через 0 дней", None),
        ("через 01 день", None),
        ("через 366 дней", None),
        ("завтра или через три дня", None),
        ("до 31.12.2024 или 01.01.2025", None),
        ("«Завтра»", None),
        ("в пятницу вместо среды", None),
    ],
)
def test_inferred_promise_date(phrase, expected):
    quote = f"Пришлю договор {phrase}."
    row = sent_row(int(datetime(2024, 12, 30, tzinfo=UTC).timestamp()), quote)
    row["analysis"]["promises"] = [quote]
    card = inferred_cards([row])[0]
    assert card["text"].endswith(f"«{quote}»")
    if expected:
        assert expected in card["label"]
    else:
        assert card["label"] == "Возможное обещание · проверьте"


@pytest.mark.parametrize(
    "quote",
    [
        "Сегодня получил документы, пришлю договор на следующей неделе.",
        "Сегодня получил документы и пришлю договор в течение пяти дней.",
        "Пришлю договор № 31.12.2024.",
        "Пришлю договор со сроком действия до 31.12.2027.",
        "Пришлю договор действительный до 31.12.2027.",
        "Пришлю отчёт за период 01.01.2025.",
        "Пришлю договор через три дня с момента оплаты.",
        "Пришлю договор 01.01.2025.02.",
        "Пришлю договор через 3 день.",
        "Пришлю договор до 15 января, завтра согласуем.",
    ],
)
def test_promise_date_rejects_unrelated_terms(quote):
    row = sent_row(1735516800, quote)
    next(annotate_batches([[row]], []))
    assert inferred_cards([row])[0]["label"] == "Возможное обещание · проверьте"


@pytest.mark.parametrize(
    "quote",
    [
        "Пришлю договор через два дня.",
        "К следующему понедельнику пришлю договор.",
        "Пришлю договор до конца недели.",
        "Пришлю договор до 31.12.2024.",
        "Пришлю договор послезавтра.",
    ],
)
def test_promise_date_does_not_prevent_delivery_match(quote):
    status = "Уже отправил договор."
    rows = [sent_row(1735516801, status), sent_row(1735516800, quote)]
    assert outgoing(quote)[0] == [quote]
    assert outgoing(quote + " " + status)[0] == []
    list(annotate_batches([[r] for r in rows], []))
    assert inferred_cards(rows) == []


def test_promise_date_sunday_and_missing_timestamp():
    quote = "Пришлю договор до конца недели."
    row = sent_row(int(datetime(2025, 1, 5, tzinfo=UTC).timestamp()), quote)
    row["analysis"]["promises"] = [quote]
    assert "05.01.2025" in inferred_cards([row])[0]["label"]
    for stamp in (None, 0, -1, 10**30):
        row["received"] = stamp
        assert inferred_cards([row])[0]["label"] == "Возможное обещание · проверьте"


def test_daily_priorities_and_local_horizon(register, monkeypatch):
    client = register[0]()
    box = client.post("/api/accounts", json={"demo": True}).json()
    path = "/api/agent/" + box
    stamp = datetime(2026, 12, 30, 21, 30, tzinfo=UTC)
    today = (stamp + timedelta(hours=3)).date()

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return stamp.astimezone(tz)

    monkeypatch.setattr("backend.followups.datetime", Clock)
    monkeypatch.setattr("backend.main.converse", lambda *a, **kw: pytest.fail("not local"))
    mail = client.get("/api/mail/" + box).json()
    quotes = [f"Проверить документ {i}." for i in range(13)]
    with engine.begin() as db:
        for i, row in enumerate(mail):
            db.execute(
                messages.update()
                .where(messages.c.id == row["id"])
                .values(
                    body=" ".join(quotes),
                    received=int(stamp.timestamp()) - i - 1,
                    analysis=row["analysis"] | {"important": i == 1, "reply": i < 2},
                )
            )
    refs = []
    for i, delta in enumerate([3, -1, 1, 0, 4, 2, 0, 0, 1, 1, 1, 1, None]):
        data = dict(
            confirmed=True,
            quote=quotes[i],
            note=quotes[i],
            due=(today + timedelta(days=delta)).isoformat() if delta is not None else None,
            state="done" if i == 6 else "active",
            kind="theirs" if i == 7 else "mine",
        )
        response = client.post("/api/memory/confirm/" + mail[0]["id"], json=data)
        assert response.is_success
        refs.append(response.json())
    before = client.get("/api/memory/" + box).json()

    def ask(question, offset=0, minutes=180):
        result = client.post(
            path,
            json=dict(
                question=question,
                offset=offset,
                timezone_minutes=minutes,
                ai=dict(consent=True, base="https://fixture.invalid", model="test"),
            ),
        ).json()
        assert result["localReport"]
        return result

    report = ask("Что мне нужно сделать сегодня?")
    assert "Срок сегодня — 1, просрочено — 1" in report["reply"]
    assert "ближайшие 3 дня — 7" in report["reply"]
    assert ask("Мои приоритеты на сегодня")["sources"] == report["sources"]
    cards = report["sources"] + ask("Сводка за сегодня", 10)["sources"]
    keys = [card.get("key") for card in cards]
    assert len(cards) == report["total"]
    assert keys[:3] == [refs[1], refs[3], "reply:" + mail[1]["id"]]
    assert keys[3:8] == sorted([refs[2], *refs[8:12]])
    assert keys[8:11] == [refs[5], refs[0], "reply:" + mail[0]["id"]]
    assert not set(keys).intersection([refs[4], refs[6], refs[7], refs[12]])
    promises = [s for offset in (0, 10) for s in ask("Что я обещал?", offset)["sources"]]
    assert refs[12] in {s["key"] for s in promises}
    assert cards[3]["label"].startswith("Срок завтра")
    utc = ask("Сводка за сегодня", minutes=0)
    assert "Срок сегодня — 1, просрочено — 0. На ближайшие 3 дня — 7" in utc["reply"]
    by_key = {s.get("key"): s for s in utc["sources"] + ask("Сводка за сегодня", 10, 0)["sources"]}
    assert refs[0] not in by_key
    assert not by_key[refs[1]]["late"]
    assert by_key[refs[3]]["label"].startswith("Срок завтра")
    assert client.get("/api/memory/" + box).json() == before


def test_promise_date_uses_mail_timestamp_and_requested_offset(register):
    client = register[0]()
    box = client.post("/api/accounts", json={"demo": True}).json()
    quote = "Пришлю договор через три дня."
    stamp = int(datetime(2024, 2, 26, 23, 30, tzinfo=UTC).timestamp())
    row = sent_row(stamp, quote)
    for key in ("analysis", "folder", "id"):
        del row[key]
    item = record(box, "dates", 1, True, dict(**row, files=[]), "SENT")
    with engine.begin() as db:
        db.execute(messages.insert().values(**item))
    for minutes, expected in [(0, "29.02.2024"), (180, "01.03.2024"), (-720, "29.02.2024")]:
        for question in ("Что я обещал?", "Сводка за сегодня"):
            result = client.post(
                "/api/agent/" + box, json=dict(question=question, timezone_minutes=minutes)
            ).json()
            card = next(s for s in result["sources"] if s["id"] == item["id"])
            assert expected in card["label"] and quote in card["text"]
            assert not card.get("late")
    assert client.get("/api/memory/" + box).json() == []


def test_promises_are_verbatim_and_not_quoted():
    body = """В пятницу пришлю расчёт. Не отправлю отчёт.
Если успею, проверю проект. Может быть, позвоню.
> Завтра отправлю ответ.
Подготовлю договор. Согласуете?
Вчера Пётр написал:
Пришлю документы завтра."""
    assert outgoing(body) == (["В пятницу пришлю расчёт.", "Подготовлю договор."], "Согласуете?")


def test_outgoing_uses_only_the_authors_words():
    promise = "Отправлю макеты «Орбиты» завтра."
    question = "Подготовьте список для проекта «Маяк»."
    body = (
        f"{promise}\n{question}\n"
        "В памятке написано: «Пришлю счёт. Подтвердите адрес?»\n"
        "Please find attached the agenda.\n"
        "Прошу прощения за задержку.\n"
        "> Отвечу в среду. Ответ не нужен.\n"
        "От: Редактор\nПришлю правки. Позвоните?"
    )
    assert outgoing(body) == ([promise], question)
    assert outgoing('I will send the "Draft" today. Please do not reply.') == (
        ['I will send the "Draft" today.'],
        "",
    )


def test_no_reply_applies_only_to_previous_requests():
    for ending in (
        "Ответ не нужен.",
        "Отвечать не нужно.",
        "No reply needed.",
        "Please do not reply to this email.",
    ):
        assert outgoing("Есть вопросы? " + ending) == ([], "")
    later = "До среды нужно согласовать график."
    assert outgoing("Есть вопросы? Ответ не нужен.\n" + later) == ([], later)
    assert outgoing("Please let me know by Friday.") == ([], "Please let me know by Friday.")


def test_no_reply_in_sent_mail_keeps_promise_in_local_report(register):
    c = register[0]()
    box = c.post("/api/accounts", json={"demo": True}).json()
    promise = "Подготовлю отчёт «План» завтра."
    item = record(
        box,
        "followup",
        1,
        True,
        dict(
            sender="demo@example.org",
            recipients="editor@example.org",
            thread="planning",
            subject="План",
            received=int(datetime.now(UTC).timestamp()),
            body=(
                f"{promise} Есть вопросы? Ответ не нужен.\n"
                "Фрагмент переписки: «Вчера\nПришлю старый договор.\nПришлите счёт?\nКонец»"
            ),
            files=[],
        ),
        "SENT",
    )
    with engine.begin() as db:
        db.execute(messages.insert().values(**item))

    def sources(question):
        response = c.post("/api/agent/" + box, json={"question": question})
        assert response.is_success
        return [s["text"] for s in response.json()["sources"] if s["id"] == item["id"]]

    assert not sources("Кто мне не ответил?")
    promises = sources("Что я обещал?")
    assert len(promises) == 1 and promise in promises[0]
    assert c.get("/api/memory/" + box).json() == []


def test_mail_tracks_replies_across_batches(register):
    c = register[0]()
    box = c.post("/api/accounts", json={"demo": True}).json()

    def item(i):
        return record(
            box,
            "bulk",
            i,
            True,
            dict(
                sender="test@example.org",
                recipients="test@example.org",
                thread="pair" if i in (0, 300) else str(i),
                subject="Тема",
                received=100 + i,
                body="Что выбрать?",
                files=[],
            ),
            "SENT" if i == 300 else "INBOX",
        )

    with engine.begin() as db:
        db.execute(messages.insert(), [item(i) for i in range(301)])
    rows = [r for r in c.get("/api/mail/" + box).json() if r["epoch"] == "bulk"]
    assert [r["uid"] for r in rows] == list(range(300, -1, -1))
    assert rows[-2]["analysis"]["reply"]
    assert not rows[-1]["analysis"]["reply"]
    stream = c.get("/api/mail/" + box, headers={"Accept": "application/x-ndjson"})
    first, second, end = map(json.loads, stream.content.split(b"\n")[:-1])
    assert len(first) == 256 and end is None
    assert [r["id"] for r in (first + second)[-301:]] == [r["id"] for r in rows]
    assert not second[-1]["analysis"]["reply"]
    assert all("body" not in row for row in first + second)
    headers = {"Accept": "application/x-ndjson", "X-Mail-Cursor": stream.headers["X-Mail-Cursor"]}
    assert c.get("/api/mail/" + box, headers=headers).status_code == 204
    with engine.begin() as db:
        db.execute(messages.delete().where(messages.c.id == rows[0]["id"]))
    delta = c.get("/api/mail/" + box, headers=headers)
    removed, changed, end = map(json.loads, delta.content.split(b"\n")[:-1])
    assert removed == {"replace": [rows[0]["id"]]} and end is None
    assert len(changed) == 1 and changed[0]["id"] == rows[-1]["id"]
    assert changed[0]["analysis"]["reply"]
    headers["X-Mail-Cursor"] = "0"
    assert c.get("/api/mail/" + box, headers=headers).content.startswith(b"[")


def test_waiting_age_after_reply_matching_and_before_pagination(register, monkeypatch):
    from backend import followups

    now = datetime(2026, 12, 20, 23, 30, tzinfo=UTC)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(followups, "datetime", Clock)
    create, _ = register
    c, other = create(), create("another@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    path = "/api/agent/" + box

    def item(uid, days, folder, thread, body="Когда встреча?"):
        return record(
            box,
            "age",
            uid,
            True,
            dict(
                sender="reader@example.org",
                recipients="reader@example.org",
                thread=thread,
                subject=f"Вопрос {uid}",
                received=int((now - timedelta(days=days)).timestamp()),
                body=body,
                files=[],
            ),
            folder,
        )

    rows = [item(i, i, "INBOX" if i % 2 else "SENT", f"thread-{i}") for i in range(1, 16)]
    rows.extend(
        [
            item(16, 40, "SENT", "closed"),
            item(17, 1, "ARCHIVE", "closed", "Завтра."),
            item(18, 50, "INBOX", "answered"),
            item(19, 1, "SENT", "answered", "Завтра."),
            item(20, 0, "SENT", "unknown"),
        ]
    )
    rows[-1]["received"] = 0
    with engine.begin() as db:
        db.execute(messages.delete().where(messages.c.account == box))
        db.execute(messages.insert(), rows)

    def ask(question, offset=0):
        response = c.post(
            path,
            json=dict(
                question=question,
                offset=offset,
                timezone_minutes=180,
                ai=dict(consent=True, base="https://fixture.invalid", model="test"),
            ),
        )
        assert response.is_success and response.json()["localReport"]
        return response.json()

    query = "Письма без ответа дольше 3 дней"
    assert other.post(path, json={"question": query}).status_code == 404
    first = ask(query)
    assert first["total"] == 12
    cards = first["sources"] + ask(query, 10)["sources"]
    assert [r["id"] for r in cards] == [r["id"] for r in rows[3:15][::-1]]
    assert cards[0]["label"] == "Ждут вашего ответа · 15 сут. · 06.12.2026"
    assert cards[1]["label"].startswith("Жду ответа · 14 сут.")
    assert "draft" not in cards[0]
    assert cards[1]["reminder"] and not cards[1]["saved"]
    assert "Когда встреча?" in cards[1]["draft"]
    assert cards[-1]["reminder"] and "Когда встреча?" in cards[-1]["draft"]
    assert ask("Кто мне не ответил больше недели?")["total"] == 4
    assert ask("Кому я не ответил более 7 дней?")["total"] == 4
    assert ask("Покажи письма без ответа дольше 30 дней")["total"] == 0

    mid = cards[-1]["id"]
    # Generating a suggestion must leave the empty revision untouched.
    assert c.post(
        "/api/message/" + mid, json={"draft": "Мой текст", "previous_draft": ""}
    ).is_success
    again = ask(query, 10)["sources"][-1]
    assert again["id"] == mid and again["saved"] and again["draft"] == "Мой текст"
    assert other.post(path, json={"question": query, "offset": 10}).status_code == 404


def test_body_search_and_read_are_private(register):
    create, _ = register
    c, other = create(), create("other@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    mid = c.get("/api/mail/" + box).json()[0]["id"]
    with engine.begin() as db:
        db.execute(
            messages.update().where(messages.c.id == mid).values(body="Открыть отчёт за декабрь")
        )
    url = "/api/body-matches/" + box
    detail = "/api/message/" + mid
    assert c.post(url, json={"text": "ОТЧЕТ"}).json() == []
    assert c.post(url, json={"text": "ОТЧЕТ", "quick": True}).json() == [mid]
    assert c.get(detail).json() == {"body": "Открыть отчёт за декабрь"}
    assert (
        other.get(detail).status_code
        == other.post(url, json={"text": "декабрь"}).status_code
        == 404
    )
    assert (
        other.get("/api/mail/" + box, headers={"Accept": "application/x-ndjson"}).status_code == 404
    )


def test_followup_cycle(register, monkeypatch):
    create, _ = register
    c, other = create(), create("second@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    path = "/api/agent/" + box
    assert other.post(path, json={"question": "Сводка за сегодня"}).status_code == 404
    assert c.post("/api/folders/" + box, json={"folder": "SENT", "enabled": True}).is_success
    now = int(datetime.now(UTC).timestamp())
    with engine.begin() as db:
        db.execute(messages.update().where(messages.c.folder == "INBOX").values(received=now - 300))
        db.execute(messages.update().where(messages.c.folder == "SENT").values(received=now - 200))

    def ask(q):
        response = c.post(path, json={"question": q})
        assert response.is_success
        return response.json()

    assert len(ask("Кому я не ответил?")["sources"]) == 1
    assert {s["label"] for s in ask("Письма без ответа")["sources"]} == {
        "Ждут вашего ответа",
        "Жду ответа",
    }
    waiting = ask("Кто мне до сих пор не ответил?")["sources"]
    assert len(waiting) == 1 and "исходники" in waiting[0]["text"]
    mid = waiting[0]["id"]
    promise = ask("Что я обещал?")["sources"][0]
    assert promise["id"] == mid and "Возможное" in promise["label"]
    assert c.get("/api/memory/" + box).json() == []
    assert any(s["id"] == mid for s in ask("Разбор недели и черновики")["sources"])
    data = dict(
        confirmed=True,
        kind="mine",
        note="Комментарии",
        quote="Комментарии пришлю в четверг.",
        due=(datetime.now(UTC).date() - timedelta(days=2)).isoformat(),
    )
    ref = c.post("/api/memory/confirm/" + mid, json=data).json()
    assert [s["key"] for s in ask("Что я обещал?")["sources"]] == [ref]
    assert "просрочено — 1" in ask("Сводка за сегодня")["reply"]
    assert c.post(
        "/api/memory/edit/" + ref,
        json=dict(kind="mine", note="Комментарии", state="done", revision=1),
    ).is_success
    assert not ask("Что я обещал?")["sources"]

    def incoming(uid, sender, subject, thread="0", folder="INBOX"):
        item = dict(
            sender=sender,
            subject=subject,
            thread=thread,
            recipients="demo@example.org",
            body="Принято.",
            files=[],
            received=now - 100,
        )
        with engine.begin() as db:
            db.execute(messages.insert().values(**record(box, "1", uid, True, item, folder)))

    incoming(20, "Анна Мирова", "Автоответ")
    incoming(21, "Другой отправитель", "Re: Макеты")
    incoming(22, "Анна Мирова", "Re: Макеты", thread="other")
    incoming(23, "Анна Мирова", "Re: Макеты", folder="JUNK")
    assert ask("Кто мне не ответил?")["sources"] == waiting
    incoming(24, "Анна Мирова", "Re: Макеты", folder="ARCHIVE")
    assert not ask("Кто мне не ответил?")["sources"]

    def unexpected(*args, **kwargs):
        raise AssertionError("A local report must not contact a model")

    monkeypatch.setattr("backend.main.converse", unexpected)
    result = c.post(
        path,
        json=dict(
            question="Сводка за сегодня",
            timezone_minutes=180,
            ai=dict(consent=True, base="https://fixture.invalid", model="test"),
        ),
    ).json()
    assert result["localReport"] and "Сегодня" in result["reply"]
