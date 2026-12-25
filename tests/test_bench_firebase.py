import json

from scripts.bench_firebase import import_results, make_plan

CONFIG = {
    "models": {"a": {"file": "a.gguf"}, "b": {"file": "b.gguf"}},
    "cases": [
        {"name": "short", "ctx": 512, "prompt": 448, "gen": 32},
        {"name": "long", "ctx": 2048, "repack": False},
    ],
    "threads": [4],
    "runs": 3,
}


def test_every_model_gets_its_first_case_before_any_second_case():
    plan = make_plan(CONFIG, None, None, [4], 60)
    assert [c["id"] for c in plan["cases"]] == ["a__short__t4", "b__short__t4", "a__long__t4", "b__long__t4"]
    assert plan["cases"][2]["extras"] == {
        "mode": "generate",
        "model": "/data/local/tmp/cortex/a.gguf",
        "threads": 4,
        "runs": 3,
        "ctx": 2048,
        "repack": False,
    }


def test_results_are_saved_like_the_usb_benchmark(tmp_path, capsys):
    pulled = tmp_path / "pulled"
    pulled.mkdir()
    (pulled / "getprop.txt").write_text(
        "[ro.product.manufacturer]: [samsung]\n[ro.product.model]: [SM-A065F]\n[ro.build.version.sdk]: [35]\n"
        "[ro.product.cpu.abilist]: [arm64-v8a,armeabi-v7a]\n[ro.board.platform]: [mt6768]\n"
    )
    (pulled / "meminfo.txt").write_text("MemTotal:        3800000 kB\n")
    (pulled / "cpuinfo.txt").write_text("Features\t: fp asimd\n")
    (pulled / "skipped.json").write_text('["b__long__t4"]')
    (pulled / "a__short__t4.json").write_text(json.dumps({"failure": "out of memory"}))

    folder = import_results(pulled, tmp_path / "out", 3)

    assert folder.name == "samsung-sm-a065f"
    saved = json.loads((folder / "a__short__t4.json").read_text())
    assert (saved["name"], saved["case"], saved["threads"]) == ("a", "short", 4)
    assert json.loads((folder / "phone.json").read_text())["ram_total_mb"] == 3710
    assert "out of memory" in (folder / "summary.md").read_text()
    assert "b__long__t4" in capsys.readouterr().out
