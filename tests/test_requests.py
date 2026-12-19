from backend.intelligence import analyze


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
