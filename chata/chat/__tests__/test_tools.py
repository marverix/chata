from chata.chat import tools


def test_allowed_keeps_the_menu_order_and_drops_what_cannot_be_used():
    assert tools.allowed(["langsearch", "wikipedia"], "key") == ["wikipedia", "langsearch"]
    assert tools.allowed(["langsearch", "wikipedia"], "") == ["wikipedia"]  # no key, no LangSearch
    assert tools.allowed([], "key") == []
    assert tools.allowed(["unknown"], "key") == []
