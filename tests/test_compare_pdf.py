from scripts.compare_pdf import compare


def test_moved_pages_are_noticed():
    pages = [" ".join(f"word{p}x{i}" for i in range(30)) for p in range(4)]
    assert compare(pages, pages) == (1.0, 4, 4)
    common, right, checked = compare(pages, [*pages[1:], pages[0]])
    assert (common, right, checked) == (0.0, 0, 4)
