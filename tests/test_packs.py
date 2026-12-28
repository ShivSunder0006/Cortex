import json
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
import zipfile

import pytest

from cortex_ml.packs import catalog, server

needs_openssl = pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl is not installed")


@pytest.fixture
def config(tmp_path):
    (tmp_path / "a.gguf").write_bytes(b"search" * 1000)
    (tmp_path / "b.gguf").write_bytes(b"answer" * 1000)
    files = [{"role": "search", "source": "a.gguf"}, {"role": "answer", "source": "b.gguf"}]
    return {"format": 1, "packs": [{"id": "core", "version": 2, "tier": "core", "files": files}]}


def test_describes_files_by_content(config, tmp_path):
    result, sources = catalog.describe(config, 3, tmp_path)
    assert result["sequence"] == 3
    entry = result["packs"][0]["files"][0]
    assert entry["bytes"] == 6000 and entry["path"] == entry["sha256"] and len(entry["sha256"]) == 64
    assert sources[entry["path"]] == tmp_path / "a.gguf"
    assert "source" not in entry  # Paths of this computer are nobody's business.


def test_refuses_a_pack_over_its_limit(config, tmp_path, monkeypatch):
    monkeypatch.setitem(catalog.LIMITS, "core", 11_999)
    with pytest.raises(SystemExit, match="limit"):
        catalog.describe(config, 1, tmp_path)


@needs_openssl
def test_signs_and_packs(config, tmp_path):
    key = tmp_path / "key.pem"
    catalog.new_key(key, passphrase=False)
    out = tmp_path / "out"
    catalog.build(config, 1, key, out, tmp_path)
    signed = (out / "catalog.txt").read_bytes()
    content = json.loads(catalog.verify(signed, key))
    with zipfile.ZipFile(out / "core-2.cortexpack") as archive:
        assert archive.namelist() == ["catalog.txt", *(f["path"] for f in content["packs"][0]["files"])]
        assert archive.read("catalog.txt") == signed
    with pytest.raises(subprocess.CalledProcessError):
        catalog.verify(signed.replace(b'"sequence": 1', b'"sequence": 2'), key)
    with pytest.raises(SystemExit, match="exists"):
        catalog.new_key(key, passphrase=False)


def test_a_real_key_does_not_belong_in_the_repository():
    with pytest.raises(SystemExit, match="outside"):
        catalog.new_key(catalog.ROOT / "key.pem")


def test_server_continues_and_stays_in_its_folder(tmp_path):
    folder = tmp_path / "packs"
    folder.mkdir()
    (folder / "file").write_bytes(bytes(range(200)))
    (tmp_path / "secret").write_bytes(b"x")
    web = server.serve(folder, 0)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{web.server_port}/"

    def get(name, start=None):
        headers = {} if start is None else {"Range": f"bytes={start}-"}
        with urllib.request.urlopen(urllib.request.Request(url + name, headers=headers)) as answer:
            return answer.status, answer.headers.get("Content-Range"), answer.read()

    try:
        assert get("file") == (200, None, bytes(range(200)))
        assert get("file", 150) == (206, "bytes 150-199/200", bytes(range(150, 200)))
        for name, start, status in [("file", 200, 416), ("../secret", None, 404), ("missing", None, 404)]:
            with pytest.raises(urllib.error.HTTPError) as error:
                get(name, start)
            assert error.value.code == status
    finally:
        web.shutdown()
        web.server_close()
