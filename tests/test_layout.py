"""Reading order of scanned pages. Compiles android/parser/src/main/cpp/layout.h if there is a compiler."""

import math
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = Path(__file__).parent.parent / "android/parser/src/main/cpp/layout_main.cpp"
COMPILER = shutil.which("g++") or shutil.which("clang++")
pytestmark = pytest.mark.skipif(not COMPILER, reason="no C++ compiler")
H = 40


@pytest.fixture(scope="module")
def read(tmp_path_factory):
    folder = tmp_path_factory.mktemp("layout")
    program = folder / "order_lines"
    subprocess.run([COMPILER, "-std=c++17", "-Wall", "-Werror", SOURCE, "-o", program], check=True)

    def run(lines, angle=0.0):
        """Lines are (left, y, length, text). The page can be tilted by some degrees."""
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        rows = []
        for left, y, length, text in reversed(lines):
            x = left + length / 2
            rows.append(f"{x * c - y * s} {x * s + y * c} {c} {s} {length} {H}\t{text}")
        (folder / "page").write_text("\n".join(rows), encoding="utf-8")
        done = subprocess.run([program, folder / "page"], check=True, capture_output=True, encoding="utf-8")
        return done.stdout.split()

    return run


def column(name, left, top, count=6, length=600):
    return [(left, top + 50 * i, length, f"{name}{i}") for i in range(count)]


def names(*columns):
    return [line[3] for lines in columns for line in lines]


@pytest.mark.parametrize("angle", [-4, 0, 4])
def test_columns_are_read_down(read, angle):
    a, b, c = column("a", 0, 100), column("b", 650, 100), column("c", 1300, 100)
    assert read(a + b, angle) == names(a, b)
    assert read(a + b + c, angle) == names(a, b, c)


@pytest.mark.parametrize("angle", [-4, 0, 4])
def test_tables_are_read_across(read, angle):
    short = [(x, 100 + 80 * y, 100, f"{y}{x}") for y in range(6) for x in (0, 500, 900)]
    assert read(short, angle) == names(short)
    long_cells = [(x, 100 + 120 * y, 500, f"{y}{x}") for y in range(6) for x in (0, 600)]
    assert read(long_cells, angle) == names(long_cells)


def test_a_line_over_both_columns_splits_the_page(read):
    top, middle = [(0, 40, 1200, "title")], [(0, 500, 1200, "middle")]
    a, b = column("a", 0, 100), column("b", 650, 100)
    c, d = column("c", 0, 560), column("d", 650, 560)
    assert read(top + a + b + middle + c + d) == names(top, a, b, middle, c, d)


def test_a_centred_title_comes_before_all_columns(read):
    title = [(700, 0, 500, "title")]
    a, b, c = column("a", 0, 120), column("b", 650, 120), column("c", 1300, 120)
    assert read(title + a + b + c) == names(title, a, b, c)


def test_a_right_column_that_begins_higher_still_comes_second(read):
    a, b = column("a", 0, 300), column("b", 650, 100, count=10)
    assert read(a + b) == names(a, b)


def test_text_table_text(read):
    before, after = column("a", 0, 0, 4, 1200), column("z", 0, 700, 4, 1200)
    table = [(x, 260 + 80 * y, 150, f"{y}{x}") for y in range(5) for x in (0, 500, 900)]
    assert read(before + table + after) == names(before, table, after)


def test_columns_of_different_height(read):
    a, b = column("a", 0, 100, count=20), column("b", 650, 100, count=3)
    assert read(a + b) == names(a, b)


def test_small_pages(read):
    assert read([]) == []
    assert read([(0, 0, 100, "one")]) == ["one"]
    assert read([(600, 0, 500, "right"), (0, 3, 500, "left")]) == ["left", "right"]
