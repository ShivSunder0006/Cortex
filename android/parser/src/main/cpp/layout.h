// Puts the text lines of a scanned page into reading order: down each column, but across the rows of a table.
// No engine and no Android in here, so that tests/test_layout.py can compile it alone.
// Built with our own development pages only, never with the test pages of experiment J.
#pragma once
#include <algorithm>
#include <cmath>
#include <string>
#include <vector>

namespace layout {

// Centre, direction of the text (ux, uy), length and height, in pixels of the picture.
struct Line {
    float cx, cy, ux, uy, w, h;
    std::string text;
};

struct Settings {
    float wide = 6;       // a column has lines of at least this many line heights (the middle one counts), a table has short cells
    float tight = 2.4f;   // and its lines follow each other within this many line heights, table rows are further apart
    int least = 3;        // lines on each side of a gap between columns
    float cross = .5f;    // a line crosses a gap if it reaches this many line heights over it on both sides
    float title = 1.4f;   // a title over one of the columns has at least this many times the usual step below it
    float same_row = .5f; // lines of a row are at most this many line heights apart
};

using Ids = std::vector<int>;
struct Flat { float x0, x1, y, h; };  // a line after the page was turned straight

inline float middle(std::vector<float> v) {
    if (v.empty()) return 0;
    std::nth_element(v.begin(), v.begin() + v.size() / 2, v.end());
    return v[v.size() / 2];
}

inline std::vector<Flat> straight(const std::vector<Line>& lines) {
    // Long lines know the angle best, so each line votes with the square of its length.
    std::vector<std::pair<float, float>> votes;
    float all = 0, sum = 0, angle = 0;
    for (auto& l : lines) if (l.w > l.h) { votes.push_back({std::atan2(l.uy, l.ux), l.w * l.w}); all += l.w * l.w; }
    std::sort(votes.begin(), votes.end());
    for (auto& [a, w] : votes) if ((sum += w) >= all / 2) { angle = a; break; }
    float c = std::cos(angle), s = std::sin(angle);
    std::vector<Flat> flat;
    for (auto& l : lines) {
        float x = l.cx * c + l.cy * s, y = -l.cx * s + l.cy * c;
        flat.push_back({x - l.w / 2, x + l.w / 2, y, l.h});
    }
    return flat;
}

inline std::vector<Ids> rows(const std::vector<Flat>& f, Ids ids, const Settings& set) {
    std::sort(ids.begin(), ids.end(), [&](int a, int b) { return f[a].y < f[b].y; });
    std::vector<Ids> out;
    for (int i : ids) {
        if (!out.empty() && f[i].y - f[out.back().back()].y < set.same_row * std::min(f[i].h, f[out.back().back()].h)) out.back().push_back(i);
        else out.push_back({i});
    }
    for (auto& r : out) std::sort(r.begin(), r.end(), [&](int a, int b) { return f[a].x0 < f[b].x0; });
    return out;
}

// Does one side of a gap look like running text, and not like the cells of a table?
inline bool running(const std::vector<Flat>& f, const Ids& side, const Settings& set) {
    if ((int)side.size() < set.least) return false;
    std::vector<float> widths, heights, steps;
    for (int i : side) { widths.push_back(f[i].x1 - f[i].x0); heights.push_back(f[i].h); }
    float h = middle(heights);
    if (middle(widths) < set.wide * h) return false;
    auto r = rows(f, side, set);
    for (size_t i = 1; i < r.size(); i++) steps.push_back(f[r[i][0]].y - f[r[i - 1][0]].y);
    return middle(steps) <= set.tight * h;
}

// Lines of one side that begin above the other side and stand apart from the text below: a title over several columns.
inline Ids titles(const std::vector<Flat>& f, Ids& side, const Ids& other, const Settings& set) {
    auto r = rows(f, side, set);
    float top = 1e30f;
    for (int i : other) top = std::min(top, f[i].y - f[i].h / 2);
    std::vector<float> steps;
    for (size_t i = 1; i < r.size(); i++) steps.push_back(f[r[i][0]].y - f[r[i - 1][0]].y);
    size_t n = 0;
    for (size_t i = 1; i < r.size() && i <= 3 && f[r[i - 1][0]].y < top; i++) if (steps[i - 1] > set.title * middle(steps)) n = i;
    Ids found, rest;
    for (size_t i = 0; i < r.size(); i++) (i < n ? found : rest).insert((i < n ? found : rest).end(), r[i].begin(), r[i].end());
    side = rest;
    return found;
}

struct Part { Ids across, left, right; };  // either lines over the whole width, or two sides

inline std::vector<Part> cut(const std::vector<Flat>& f, const Ids& by_y, float x, const Settings& set, int& good) {
    std::vector<Part> parts;
    Ids band;
    good = 0;
    auto close = [&] {
        if (band.empty()) return;
        Part p;
        for (int i : band) (f[i].x0 + f[i].x1 < 2 * x ? p.left : p.right).push_back(i);
        if (running(f, p.left, set) && running(f, p.right, set)) {
            good += band.size();
            for (auto [side, other] : {std::pair{&p.left, &p.right}, std::pair{&p.right, &p.left}}) {
                Ids t = titles(f, *side, *other, set);
                if (!t.empty()) parts.push_back({t, {}, {}});
            }
            parts.push_back(p);
        }
        else if (!parts.empty() && parts.back().left.empty()) parts.back().across.insert(parts.back().across.end(), band.begin(), band.end());
        else parts.push_back({band, {}, {}});
        band.clear();
    };
    for (int i : by_y) {
        float over = set.cross * f[i].h;
        if (f[i].x0 < x - over && f[i].x1 > x + over) {
            close();
            if (!parts.empty() && parts.back().left.empty()) parts.back().across.push_back(i);
            else parts.push_back({{i}, {}, {}});
        } else band.push_back(i);
    }
    close();
    return parts;
}

inline void order(const std::vector<Flat>& f, Ids ids, const Settings& set, std::vector<std::vector<Ids>>& blocks) {
    if (ids.empty()) return;
    std::sort(ids.begin(), ids.end(), [&](int a, int b) { return f[a].y < f[b].y; });
    std::vector<Part> best;
    int most = 0;
    // A gap ends where a line begins, so the left ends are the only places to try.
    for (int i : ids) {
        int good;
        auto parts = cut(f, ids, f[i].x0, set, good);
        if (good > most) { most = good; best = std::move(parts); }
    }
    if (!most) { blocks.push_back(rows(f, ids, set)); return; }
    for (auto& p : best) {
        // Lines over the whole width may hold smaller columns of their own. They are fewer than before, so this ends.
        order(f, p.across, set, blocks);
        order(f, p.left, set, blocks);
        order(f, p.right, set, blocks);
    }
}

// Blocks of rows of lines. Without columns there is one block.
inline std::vector<std::vector<Ids>> reading_order(const std::vector<Line>& lines, const Settings& set = {}) {
    Ids ids(lines.size());
    for (size_t i = 0; i < ids.size(); i++) ids[i] = i;
    std::vector<std::vector<Ids>> blocks;
    order(straight(lines), ids, set, blocks);
    return blocks;
}

inline std::string text(const std::vector<Line>& lines, const std::vector<std::vector<Ids>>& blocks) {
    std::string out;
    for (auto& block : blocks) {
        if (!out.empty()) out += "\n";
        for (auto& row : block) {
            for (size_t i = 0; i < row.size(); i++) out += (i ? " " : "") + lines[row[i]].text;
            out += "\n";
        }
    }
    return out;
}

}  // namespace layout
