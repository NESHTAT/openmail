import json
from pathlib import Path

from backend.intelligence import analyze


def test_no_reply_keeps_task_and_ignores_quoted_sentences():
    task = "Проверьте макеты."
    result = analyze("Макеты", f"{task} Ответ не нужен.\n> Спасибо. Пришлите счёт?")
    assert result["requests"] == [task]
    assert not result["reply"]
    assert analyze("", "Ответ не нужен. Когда встреча?")["reply"]
    assert not analyze("", "Прошу прощения за задержку.")["requests"]


def test_multiple_verbatim_requests():
    body = (
        "Проверьте макеты. Прошу не присылайте отчёт. Please confirm the date.\n"
        "> Пришлите архив.\nПроверьте макеты.\nOn Monday Alex wrote:\nPlease send details."
    )
    result = analyze("", body)
    assert result["requests"] == ["Проверьте макеты.", "Please confirm the date."]
    assert result["task"] == result["requests"][0]


def test_indirect_requests_and_quoted_history():
    body = (
        "Коллеги, необходимо к пятнице согласовать график.\n"
        "Требуется до 18:00 предоставить список.\n"
        "Нужно проверить адрес, если появится время.\n"
        "Нужно отправить отчёт?\n"
        "Мне нужно подписать заявление.\n"
        "Не нужно утверждать план.\n"
        "Прошу не отправлять документы.\n"
        "«Пришлите отчёт».\n"
        "Ирина написала:\nНужно подготовить презентацию."
    )
    result = analyze("График", body)
    assert result["requests"] == body.splitlines()[:2]
    assert result["category"] == "Работа"
    assert not analyze("Автоответ", body)["requests"]
    assert analyze("Договор", body)["category"] == "Юридическое"
    assert analyze("Пароль", body)["category"] == "Подозрительное"
    assert not analyze("Ответ", "Спасибо.\n> Пришлите файл?\nОт: Иван\nВы успеете?")["reply"]
    assert analyze("Вопрос", "Успеете к пятнице?")["reply"]
    deadline = "Прошу не позднее четверга прислать список."
    assert analyze("Срок", deadline)["requests"] == [deadline]


def test_deadlines_and_forwarding():
    body = (
        "К пятнице вам нужно будет подписать договор.\n"
        "Коллеги, до конца дня необходимо обновить график.\n"
        "Please forward the revised schedule.\n"
        "До пятницы мне нужно будет подготовить ответ.\n"
        "Завтра нужно будет проверить список?\n"
        "До обеда нужно проверить список, если он готов.\n"
        "Не нужно будет подписывать акт.\n"
        "Please do not forward this message.\n"
        "Could you please not forward the draft?\n"
        "> Please forward the original."
    )
    result = analyze("Ответ", body)
    assert result["requests"] == body.splitlines()[:3]
    assert result["category"] == "Юридическое"
    assert not analyze("Automatic reply", body)["requests"]


def test_local_rules_regression():
    for name in ("corpus.json", "corpus_extra.json"):
        examples = json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))
        for subject, body, category, expected in examples:
            result = analyze(subject, body)
            assert result["category"] == category, subject
            assert bool(result["requests"]) == expected, subject
            assert all(quote in body for quote in result["requests"]), subject


def test_quoted_examples_keep_the_surrounding_request():
    request = 'Проверьте подпись «Не нужно. Пришлите код» и кнопку "Войти".'
    assert analyze("", request)["requests"] == [request]
    assert not analyze("", "Вопрос из анкеты: «Пришлите код?»")["reply"]
    assert not analyze("", "Не могли бы вы не присылать рекламу?")["requests"]
    assert not analyze("", "Would you mind not sending it?")["requests"]


def test_all_requests_in_order():
    path = Path(__file__).with_name("corpus_threads.json")
    for subject, body, expected in json.loads(path.read_text(encoding="utf-8")):
        assert analyze(subject, body)["requests"] == expected, subject
