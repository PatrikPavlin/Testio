"""CLI generation and reports must leave their source files intact."""

import json

import pytest

from testio.apps.cli.main import main


def _suite(folder):
    folder.mkdir(exist_ok=True)
    config = folder / "config.json"
    program = folder / "alice.py"
    program.write_text("print('ok')")
    config.write_text(
        json.dumps(
            {
                "command": "python3",
                "path": program.name,
                "tests": [{"input": "", "output": "ok"}],
            }
        )
    )
    return config, program


def test_generate_noninteractive_requires_force_and_protects_program(tmp_path):
    config, program = _suite(tmp_path)
    contents = config.read_bytes()
    assert main(["generate", str(config), "-n"]) == 1
    assert config.read_bytes() == contents
    assert main(["generate", str(config), "-n", "--force"]) == 0
    assert config.read_bytes() != contents
    source = program.read_bytes()
    assert main(["generate", str(program), "-n", "--force", "-p", program.name]) == 1
    assert program.read_bytes() == source


@pytest.mark.parametrize("command", ["run", "batch"])
@pytest.mark.parametrize("alias", ["config", "symlink", "hardlink"])
def test_report_cannot_replace_input(tmp_path, capsys, command, alias):
    config, program = _suite(tmp_path)
    inputs = [config.read_bytes(), program.read_bytes()]
    output = tmp_path / "report.json"
    if alias == "config":
        output = config
    elif alias == "symlink":
        output.symlink_to(program)
    else:
        output.hardlink_to(program)
    args = [command, str(config), "-o", str(output)]
    if command == "batch":
        args.append(str(program))
    assert main(args) == 1
    assert "overwrite input" in capsys.readouterr().err
    assert [config.read_bytes(), program.read_bytes()] == inputs


@pytest.mark.parametrize("command", ["run", "batch"])
@pytest.mark.parametrize("parent", ["missing", "file"])
def test_report_folder_is_checked_before_any_test_runs(
    tmp_path, capsys, command, parent
):
    config, program = _suite(tmp_path)
    marker = tmp_path / "ran"
    program.write_text(f"open({str(marker)!r}, 'w').close()\nprint('ok')")
    folder = tmp_path / "reports"
    if parent == "file":
        folder.write_text("")
    args = [command, str(config), "-f", "json", "-o", str(folder / "hw.json")]
    if command == "batch":
        args.append(str(program))
    assert main(args) == 1
    err = capsys.readouterr().err
    assert f"'{folder}' does not exist" in err
    assert len(err.splitlines()) == 1
    assert not marker.exists()
    assert not folder.is_dir()


@pytest.mark.parametrize("command", ["run", "batch"])
def test_report_accepts_a_bare_file_name(tmp_path, monkeypatch, command):
    config, program = _suite(tmp_path)
    monkeypatch.chdir(tmp_path)
    args = [command, str(config), "-f", "json", "-o", "report.json"]
    if command == "batch":
        args.append(str(program))
    assert main(args) == 0
    assert json.loads((tmp_path / "report.json").read_text())


def test_export_still_creates_its_folder(tmp_path):
    config, _ = _suite(tmp_path)
    folder = tmp_path / "new" / "folder"
    assert main(["export", str(config), "-o", str(folder)]) == 0
    assert any(folder.iterdir())


def test_export_detects_collisions_before_writing(tmp_path, capsys):
    first, _ = _suite(tmp_path / "first")
    second, _ = _suite(tmp_path / "second")
    output = tmp_path / "config.html"
    output.write_text("existing report")
    assert main(["export", str(first), str(second), "-o", str(tmp_path)]) == 1
    assert "Multiple outputs" in capsys.readouterr().err
    assert output.read_text() == "existing report"


def test_batch_counts_each_program_once_and_omits_configuration(tmp_path):
    config, program = _suite(tmp_path / "submissions")
    report = tmp_path / "grades.json"
    args = ["batch", str(config), str(program.parent), str(program), "-f", "json", "-q"]
    assert main([*args, "-o", str(report)]) == 0
    grades = json.loads(report.read_text())
    assert grades["summary"]["total_students"] == 1
    assert grades["results"][0]["student_name"] == "alice"
    assert grades["results"][0]["score"] == 100


def test_run_skips_its_own_suite_when_grading_a_directory(tmp_path):
    config, _ = _suite(tmp_path)
    suite = json.loads(config.read_text())
    suite["path"] = "."
    config.write_text(json.dumps(suite))
    (tmp_path / "alias.json").hardlink_to(config)
    assert main(["run", str(config), "-q"]) == 0
