from pathlib import Path

import pytest

from l9_ci.repository.manifest import (
    _declared_exclusions,
    build_repository_manifest,
    write_repository_manifest,
)


def test_manifest_is_sorted_and_excludes_itself(tmp_path: Path) -> None:
    (tmp_path / "z.txt").write_text("z", encoding="utf-8")
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / "MANIFEST.md").write_text("stale", encoding="utf-8")

    manifest = build_repository_manifest(tmp_path)

    assert manifest.files == ("a.txt", "z.txt")
    assert manifest.file_count == 2


def test_write_is_idempotent(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")

    first, first_changed = write_repository_manifest(tmp_path)
    second, second_changed = write_repository_manifest(tmp_path)

    assert first == second
    assert first_changed is True
    assert second_changed is False
    assert (tmp_path / "MANIFEST.md").read_text(encoding="utf-8") == (
        "# Consolidated Manifest\n\nFiles: 1\n\n## Contents\n\n- `a.txt`\n"
    )


def test_excludes_explicit_paths_and_directories(tmp_path: Path) -> None:
    (tmp_path / "keep.py").write_text("", encoding="utf-8")
    (tmp_path / "ignore.txt").write_text("", encoding="utf-8")
    generated = tmp_path / "generated"
    generated.mkdir()
    (generated / "artifact.json").write_text("{}", encoding="utf-8")

    manifest = build_repository_manifest(
        tmp_path,
        excluded_paths=("ignore.txt",),
        excluded_directories=("generated",),
    )

    assert manifest.files == ("keep.py",)


def test_render_declares_caller_exclusions_sorted(tmp_path: Path) -> None:
    """A manifest built with exclusions says so, so it describes its own scope."""
    (tmp_path / "keep.py").write_text("", encoding="utf-8")
    manifest = build_repository_manifest(
        tmp_path,
        excluded_paths=("z.txt", "a.txt"),
        excluded_directories=("memory-bank", "generated", "memory-bank"),
    )
    assert manifest.render_markdown() == (
        "# Consolidated Manifest\n\nFiles: 1\n"
        "Excluded directories: `generated`, `memory-bank`\n"
        "Excluded paths: `a.txt`, `z.txt`\n"
        "\n## Contents\n\n- `keep.py`\n"
    )


def test_no_exclusions_render_exactly_as_before(tmp_path: Path) -> None:
    """Backward compatibility: no exclusions, no declaration line, same bytes."""
    (tmp_path / "a.txt").write_text("a\n", encoding="utf-8")
    rendered = build_repository_manifest(tmp_path).render_markdown()
    assert rendered == (
        "# Consolidated Manifest\n\nFiles: 1\n\n## Contents\n\n- `a.txt`\n"
    )
    assert _declared_exclusions(rendered) == ((), ())


def test_declared_exclusions_round_trip(tmp_path: Path) -> None:
    (tmp_path / "keep.py").write_text("", encoding="utf-8")
    rendered = build_repository_manifest(
        tmp_path,
        excluded_paths=("docs/x.md",),
        excluded_directories=("memory-bank",),
    ).render_markdown()
    assert _declared_exclusions(rendered) == (("docs/x.md",), ("memory-bank",))


@pytest.mark.parametrize(
    "line",
    [
        "Excluded directories: memory-bank",  # not backquoted
        "Excluded directories: `a`,`b`",  # not the rendered separator
        "Excluded directories: `a/b`",  # a directory name, not a path
        "Excluded directories: `..`",
        "Excluded paths: `../escape`",
        "Excluded paths: `/abs`",
        "Excluded directories: ``",
    ],
)
def test_malformed_declarations_are_refused(line: str) -> None:
    text = f"# Consolidated Manifest\n\nFiles: 0\n{line}\n\n## Contents\n\n"
    with pytest.raises(ValueError):
        _declared_exclusions(text)


def test_a_declaration_line_inside_contents_is_not_read() -> None:
    text = (
        "# Consolidated Manifest\n\nFiles: 1\n\n## Contents\n\n"
        "- `x`\nExcluded directories: `src`\n"
    )
    assert _declared_exclusions(text) == ((), ())
