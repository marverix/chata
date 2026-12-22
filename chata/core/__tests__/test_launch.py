import sys

from chata.core import launch


def test_children_run_as_python_modules_from_source(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert launch.command("chata.server", ["--port", "1"]) == (sys.executable, ["-m", "chata.server", "--port", "1"])
    assert launch.restart_command() == (sys.executable, ["-m", "chata"])


def test_children_run_through_the_app_itself_when_frozen(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert launch.command("chata.models.fetch", ["repo"]) == (sys.executable, ["--chata-module", "chata.models.fetch", "repo"])
    assert launch.restart_command() == (sys.executable, [])


def test_module_flag_runs_the_module_with_its_own_argv(tmp_path, monkeypatch):
    (tmp_path / "childmod.py").write_text(
        "import sys, pathlib\n"
        f"pathlib.Path({str(tmp_path / 'out.txt')!r}).write_text(__name__ + ' ' + ' '.join(sys.argv))\n")
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.setattr(sys, "argv", sys.argv)  # restored afterwards
    assert launch.run_module_if_requested(["chata", "--chata-module", "childmod", "--a", "b"]) is True
    name, _script, *args = (tmp_path / "out.txt").read_text().split()
    assert (name, args) == ("__main__", ["--a", "b"])


def test_normal_start_is_left_alone():
    assert launch.run_module_if_requested(["chata"]) is False
    assert launch.run_module_if_requested(["chata", "--version"]) is False
