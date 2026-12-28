from cortex_ml.export.golden import FOLDER, as_json, small_files, utf16


def test_the_files_for_kotlin_are_up_to_date():
    """If this fails, the reference changed. Run `python -m cortex_ml.export.golden` and change Kotlin too."""
    for name, content in small_files().items():
        if name == "characters":  # depends on the Unicode version of the Python in use
            continue
        assert (FOLDER / f"{name}.json").read_text(encoding="utf-8") == as_json(content), name


def test_positions_count_like_kotlin():
    assert utf16("a🔥b") == [0, 1, 3, 4]
