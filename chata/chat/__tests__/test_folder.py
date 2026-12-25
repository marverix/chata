import os

import pytest

from chata.chat import folder


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "shared"
    (root / "sub").mkdir(parents=True)
    (root / "notes.txt").write_bytes(b"Project notes\nDeadline: 14 March\n")  # sizes are asserted
    (root / "sub" / "recipe.md").write_bytes(b"flour 250 g\n")
    (root / ".env").write_text("TOKEN=deadline")
    (tmp_path / "secret.txt").write_text("outside deadline")
    return root


def run(root, name, **args):
    return folder.run(root, name, folder.arguments(args))


def test_list(root):
    assert run(root, "list_files")[0] == "sub/\nnotes.txt (33 bytes)"
    assert run(root, "list_files", path="sub")[0] == "sub/recipe.md (12 bytes)"


@pytest.mark.parametrize("path", ["../secret.txt", "sub/../../secret.txt", ".env", "nothing.txt"])
def test_read_refuses(root, path):
    text, error = run(root, "read_file", path=path)
    assert error and "deadline" not in text


def test_leading_slash_means_inside_the_folder(root):
    assert "14 March" in run(root, "read_file", path="/notes.txt")[0]


@pytest.mark.skipif(os.name == "nt", reason="links need special rights on Windows")
def test_links_do_not_lead_out(root):
    (root / "link.txt").symlink_to(root.parent / "secret.txt")
    (root / "up").symlink_to(root.parent)
    assert "link" not in run(root, "list_files")[0] and "up" not in run(root, "list_files")[0]
    assert run(root, "read_file", path="link.txt")[1]
    assert run(root, "read_file", path="up/secret.txt")[1]
    assert "secret" not in run(root, "search_files", query="deadline")[0]


def test_search_names_and_content(root):
    assert run(root, "search_files", query="DEADLINE march")[0] == "notes.txt\n  part 1: Deadline: 14 March"
    assert run(root, "search_files", query="recipe")[0] == "sub/recipe.md"
    assert run(root, "search_files", query="token")[0] == "Nothing found."


def test_read_in_parts(root):
    (root / "long.txt").write_text("a" * folder.PART_CHARS + "needle")
    first, _ = run(root, "read_file", path="long.txt")
    assert "part 1 of 2" in first and "part=2" in first and "needle" not in first
    assert "needle" in run(root, "read_file", path="long.txt", part="2")[0]
    assert run(root, "read_file", path="long.txt", part=3)[1]
    assert run(root, "search_files", query="needle")[0].startswith("long.txt\n  part 2: ")


def test_gone_folder(root):
    assert run(root / "gone", "list_files")[1]
