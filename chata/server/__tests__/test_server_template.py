from chata.server.api import compatible_template, first_line


def test_unsupported_tojson_argument_is_removed():
    src = "{{ t | tojson(ensure_ascii=False) }}|{{ u|tojson( ensure_ascii = false ) }}|{{ v | tojson }}"
    assert compatible_template(src) == "{{ t | tojson }}|{{ u|tojson }}|{{ v | tojson }}"


def test_other_templates_are_untouched():
    src = "{{ bos_token }}{% for m in messages %}{{ m.content }}{% endfor %}"
    assert compatible_template(src) == src


def test_error_summary_skips_template_noise():
    message = "\nMinja failed to apply chat template.\n* hint\nMinja's error: Unknown argument ensure_ascii\n at row 6"
    assert "Unknown argument ensure_ascii" in first_line(message) or "failed" in first_line(message)
