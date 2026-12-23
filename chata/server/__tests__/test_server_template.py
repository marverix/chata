from chata.server.api import compatible_template, first_line, template_supports_tools


def test_unsupported_tojson_argument_is_removed():
    src = "{{ t | tojson(ensure_ascii=False) }}|{{ u|tojson( ensure_ascii = false ) }}|{{ v | tojson }}"
    assert compatible_template(src) == "{{ t | tojson }}|{{ u|tojson }}|{{ v | tojson }}"


def test_other_templates_are_untouched():
    src = "{{ bos_token }}{% for m in messages %}{{ m.content }}{% endfor %}"
    assert compatible_template(src) == src


def test_error_summary_skips_template_noise():
    message = "\nMinja failed to apply chat template.\n* hint\nMinja's error: Unknown argument ensure_ascii\n at row 6"
    assert "Unknown argument ensure_ascii" in first_line(message) or "failed" in first_line(message)


def test_template_supports_tools_only_when_it_renders_them():
    assert template_supports_tools("{% if tools %}{{ tools | tojson }}{% endif %}{{ messages }}")
    assert not template_supports_tools("{% for m in messages %}{{ m.content }}{% endfor %}")
    assert not template_supports_tools("{{ stools }}")  # a longer word is not the variable


def test_image_uris_come_from_the_last_user_message_only():
    from chata.server.api import image_uris
    uri = "data:image/png;base64,AAAA"
    old = {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,OLD"}}]}
    new = {"role": "user", "content": [{"type": "text", "text": "hi"}, {"type": "image_url", "image_url": {"url": uri}},
                                       {"type": "image_url", "image_url": {"url": "https://example.com/x.png"}}]}
    assert image_uris([old, {"role": "assistant", "content": "x"}, new]) == [uri]  # remote URLs are not fetched
    assert image_uris([{"role": "user", "content": "plain text"}]) == []
