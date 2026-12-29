import tarfile

from scripts.read_firebase import describe, pack


def test_the_archive_has_the_layout_the_phone_expects(tmp_path):
    models = tmp_path / "ncnn"
    models.mkdir()
    for path in (tmp_path / "program", models / "det.ncnn.bin", tmp_path / "a.ppm"):
        path.write_bytes(b"x")
    pack(tmp_path / "out.tar.gz", tmp_path / "program", models, [tmp_path / "a.ppm"])
    with tarfile.open(tmp_path / "out.tar.gz") as tar:
        assert tar.getnames() == ["read_pages", "m/det.ncnn.bin", "pages/a.ppm"]


def test_the_phone_is_described_with_its_heat(tmp_path):
    (tmp_path / "getprop.txt").write_text(
        "[ro.product.manufacturer]: [motorola]\n[ro.product.model]: [moto g play]\n[ro.soc.model]: []\n"
        "[ro.board.platform]: [bengal]\n",
        encoding="utf-8",
    )
    (tmp_path / "meminfo.txt").write_text("MemTotal:        2867200 kB\n", encoding="utf-8")
    (tmp_path / "battery1.txt").write_text("  level: 90\n  temperature: 251\n", encoding="utf-8")
    (tmp_path / "battery_end.txt").write_text("  temperature: 330\n", encoding="utf-8")
    assert describe(tmp_path) == "motorola moto g play, bengal, 2800 MB, battery [25.1, 33.0] °C"
