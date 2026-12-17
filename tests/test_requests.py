from backend.intelligence import analyze


def test_multiple_verbatim_requests():
    body = (
        "Проверьте макеты. Прошу не присылайте отчёт. Please confirm the date.\n"
        "> Пришлите архив.\nПроверьте макеты.\nOn Monday Alex wrote:\nPlease send details."
    )
    result = analyze("", body)
    assert result["requests"] == ["Проверьте макеты.", "Please confirm the date."]
    assert result["task"] == result["requests"][0]
