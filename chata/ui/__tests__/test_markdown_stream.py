from chata.ui.markdown import split_unfinished_line


def test_only_finished_lines_go_to_markdown():
    assert split_unfinished_line("| a | b |\n| c | d") == ("| a | b |\n", "| c | d")
    assert split_unfinished_line("- item\n") == ("- item\n", "")
    assert split_unfinished_line("- ite") == ("", "- ite")
    assert split_unfinished_line("") == ("", "")
