from chata.chat import tools


def test_allowed_keeps_the_menu_order_and_drops_what_cannot_be_used():
    assert tools.allowed(["langsearch", "wikipedia"], "key") == ["wikipedia", "langsearch"]
    assert tools.allowed(["langsearch", "wikipedia"], "") == ["wikipedia"]  # no key, no LangSearch
    assert tools.allowed([], "key") == []
    assert tools.allowed(["unknown"], "key") == []


def test_chat_tools_survive_a_round_trip_and_drop_what_is_not_understood():
    chosen = tools.ChatTools(("wikipedia",), pages=True, folder="/docs", save=True, convert=True)
    assert tools.ChatTools.from_dict(chosen.to_dict()) == chosen
    assert tools.ChatTools.from_dict({"engines": ["brave", "wikipedia"], "download": "yes", "folder": 3}) == (
        tools.ChatTools(("wikipedia",)))
    assert tools.ChatTools.from_dict({}) == tools.ChatTools()
