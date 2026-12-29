// Reads pictures of pages with PP-OCRv5 mobile and ncnn, the program of experiment J.
//   read_pages MODELS IMAGE.ppm...   writes IMAGE.ppm.lines (input of layout_main.cpp) and IMAGE.ppm.txt
// See docs/adr/0014-ncnn-for-scanned-pages.md. The app does not contain it yet.
#include <net.h>
#include <cpu.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <string>
#include <vector>
#include "layout.h"
using namespace std;
using layout::Line;
static double now() { return chrono::duration<double>(chrono::steady_clock::now().time_since_epoch()).count(); }
struct Reader { ncnn::Net net; vector<string> chars; };
// The own pool of the engine keeps the memory of every size of picture it has seen, 425 MB after 12 pages. Ours are emptied
// after the search for lines and after each page, which needs 200 MB and is as fast.
static ncnn::PoolAllocator blobs, work;
static void empty_pools() { blobs.clear(); work.clear(); }
// Older processors cannot calculate in half precision. There bf16 made a page 1.7 times as fast and saved 120 MB (Moto G Play 2021), and
// eight cores saved another 5%. Faster phones get too hot with more than four.
static const bool old_cpu = !ncnn::cpu_support_arm_asimdhp();
static const int cores = old_cpu ? min(8, ncnn::get_cpu_count()) : 4;
static void load(ncnn::Net& n, const string& p) {
    n.opt.num_threads = cores; n.opt.use_bf16_storage = old_cpu; n.opt.blob_allocator = &blobs; n.opt.workspace_allocator = &work;
    if (n.load_param((p + ".ncnn.param").c_str()) || n.load_model((p + ".ncnn.bin").c_str())) { printf("cannot load %s\n", p.c_str()); exit(1); }
}
static vector<Line> lines(ncnn::Net& det, const unsigned char* img, int w, int h) {
    float r = 960.f / max(w, h); int W = max(32, (int)lround(w * r / 32) * 32), H = max(32, (int)lround(h * r / 32) * 32);
    ncnn::Mat in = ncnn::Mat::from_pixels_resize(img, ncnn::Mat::PIXEL_RGB2BGR, w, h, W, H);
    const float mean[] = {.485f * 255, .456f * 255, .406f * 255}, norm[] = {1 / .229f / 255, 1 / .224f / 255, 1 / .225f / 255};
    in.substract_mean_normalize(mean, norm);
    ncnn::Extractor ex = det.create_extractor(); ex.input("in0", in); ncnn::Mat out; ex.extract("out0", out);
    const float* p = out; vector<char> seen(W * H); vector<Line> found; vector<int> stack;
    for (int s = 0; s < W * H; s++) {
        if (seen[s] || p[s] <= .3f) continue;
        vector<pair<float, float>> px; double sum = 0; stack = {s}; seen[s] = 1;
        while (!stack.empty()) {
            int i = stack.back(); stack.pop_back(); int x = i % W, y = i / W; px.push_back({x, y}); sum += p[i];
            for (int dy = -1; dy <= 1; dy++) for (int dx = -1; dx <= 1; dx++) {
                int a = x + dx, b = y + dy; if (a < 0 || b < 0 || a >= W || b >= H) continue;
                int j = b * W + a; if (!seen[j] && p[j] > .3f) seen[j] = 1, stack.push_back(j);
            }
        }
        if (px.size() < 12 || sum / px.size() < .6) continue;
        float best = 1e30f, angle = 0; Line box{};
        auto fit = [&](float d) {
            float c = cosf(d * M_PI / 180), n = sinf(d * M_PI / 180), a0 = 1e9, a1 = -1e9, b0 = 1e9, b1 = -1e9;
            for (auto [x, y] : px) { float a = x * c + y * n, b = -x * n + y * c; a0 = min(a0, a); a1 = max(a1, a); b0 = min(b0, b); b1 = max(b1, b); }
            float bw = a1 - a0 + 1, bh = b1 - b0 + 1;
            if (bw * bh < best) { best = bw * bh; angle = d; float a = (a0 + a1) / 2, b = (b0 + b1) / 2; box = {a * c - b * n, a * n + b * c, c, n, bw, bh, ""}; }
        };
        for (int d = -44; d <= 45; d++) fit(d);
        for (float d = angle - .75f, end = angle + .8f; d < end; d += .25f) fit(d);
        if (min(box.w, box.h) < 3) continue;
        float grow = box.w * box.h * 1.5f / (2 * (box.w + box.h)); box.w += 2 * grow; box.h += 2 * grow;
        float sx = (float)w / W; box.cx = (box.cx + .5f) * sx; box.cy = (box.cy + .5f) * h / H; box.w *= sx; box.h *= sx; found.push_back(box);
    }
    out.release(); in.release(); ex.clear(); empty_pools();
    return found;
}
struct Text { string s; float sure; int n; int reader = 0; };  // sure: mean over the letters
static Text read(Reader& r, const unsigned char* img, int w, int h, const Line& b) {
    int W = max(48, (int)lround(b.w * 48 / b.h)); ncnn::Mat in(W, 48, 3); float k = b.h / 48;
    for (int y = 0; y < 48; y++) for (int x = 0; x < W; x++) {
        float u = (x + .5f - W / 2.f) * k, v = (y + .5f - 24) * k;
        float px = min(max(b.cx + u * b.ux - v * b.uy - .5f, 0.f), w - 1.01f), py = min(max(b.cy + u * b.uy + v * b.ux - .5f, 0.f), h - 1.01f);
        int X = px, Y = py; float fx = px - X, fy = py - Y; const unsigned char* q = img + (Y * w + X) * 3;
        for (int c = 0; c < 3; c++) {
            float t = (q[c] * (1 - fx) + q[c + 3] * fx) * (1 - fy) + (q[c + w * 3] * (1 - fx) + q[c + 3 + w * 3] * fx) * fy;
            in.channel(2 - c).row(y)[x] = t / 127.5f - 1;
        }
    }
    ncnn::Extractor ex = r.net.create_extractor(); ex.input("in0", in); ncnn::Mat out; ex.extract("out0", out);
    string s; float sure = 0; int n = 0, last = 0;
    for (int t = 0; t < out.h; t++) {
        const float* p = out.row(t); int i = max_element(p, p + out.w) - p;
        if (i && i != last) { s += i <= (int)r.chars.size() ? r.chars[i - 1] : " "; sure += p[i]; n++; }
        last = i;
    }
    return {s, n ? sure / n : 0, n};
}

struct Picture { vector<unsigned char> px; int w = 0, h = 0; };
static Picture turned(const Picture& p, int quarters) {  // clockwise
    Picture q; q.w = quarters % 2 ? p.h : p.w; q.h = quarters % 2 ? p.w : p.h; q.px.resize(p.px.size());
    for (int y = 0; y < p.h; y++) for (int x = 0; x < p.w; x++) {
        int X = quarters == 1 ? p.h - 1 - y : quarters == 2 ? p.w - 1 - x : y, Y = quarters == 1 ? x : quarters == 2 ? p.h - 1 - y : p.w - 1 - x;
        copy_n(&p.px[(y * p.w + x) * 3], 3, &q.px[(Y * q.w + X) * 3]);
    }
    return q;
}
// The English reader skips Hindi letters and is then very sure of the few digits that are left, so the number of letters counts too.
static Text surer(Reader* r, const Picture& p, const Line& b, const Text* first = nullptr) {  // first: what t.reader has read already
    auto ask = [&](int i) { return first && first->reader == i ? *first : read(r[i], p.px.data(), p.w, p.h, b); };
    auto e = ask(0), f = ask(1); bool en = e.sure * e.n > f.sure * f.n;
    Text t = en ? e : f; t.reader = en ? 0 : 1; return t;
}
// Once the page is known to use one script, the other reader is asked only if the first is unsure or finds few letters for the length of the line.
static string one(Reader* r, const Picture& p, const Line& b, int reader) {
    if (reader < 0) return surer(r, p, b).s;
    Text t = read(r[reader], p.px.data(), p.w, p.h, b); t.reader = reader;
    return t.sure >= .7f && t.n >= .8f * b.w / b.h ? t.s : surer(r, p, b, &t).s;
}
// Lines are small, so cores with a line each are faster than all cores on one line. The engine uses one thread inside.
template <class F> static void each_core(int n, F work) {
#pragma omp parallel for schedule(dynamic) num_threads(cores)
    for (int i = 0; i < n; i++) work(i);
}
// How well lines can be read as they are and upside down. More letters count, and surer ones. How sure alone is not enough, because the
// reader can be sure of nonsense. Both readers are asked here: with one of them, two test pages came out upside down.
// The most line-like boxes come first, because the widest ones are often several lines in one, or a fold. Two at a time are read until
// one way is clearly better: on crowded pages the first ones can all be unreadable.
// If 90% speaks for one reader, it is asked first for the rest of the page. Otherwise both are asked for every line: where the scripts are
// mixed within a line, the English reader leaves out the Hindi words and is still sure.
struct Look {
    float up = 0, down = 0; int reader = -1; vector<Text> up_text, down_text;
    // A lead counts more than a ratio: upside down English often reads as letters too. Chosen on 168 photos, 18 to 25 do equally well.
    bool clear() const { return abs(up - down) >= 25 && max(up, down) >= 1.5f * min(up, down); }
    float mean() const { return max(up, down) / max<size_t>(1, up_text.size()); }
};
static float weight(const Text& t) { return t.sure * t.sure * t.n; }
static Look look(Reader* r, const Picture& p, vector<Line>& b) {
    sort(b.begin(), b.end(), [](auto& x, auto& y) { return x.w * y.h > y.w * x.h; }); Look a;
    int all = min<size_t>(48, b.size());
    for (int from = 0; from < all && !a.clear(); from += 2) {
        int to = min(from + 2, all); a.up_text.resize(to); a.down_text.resize(to);
        each_core(2 * (to - from), [&](int k) {
            int i = from + k / 2; Line l = b[i]; if (k % 2) l.ux = -l.ux, l.uy = -l.uy;
            (k % 2 ? a.down_text : a.up_text)[i] = surer(r, p, l);
        });
        for (int i = from; i < to; i++) a.up += weight(a.up_text[i]), a.down += weight(a.down_text[i]);
    }
    float votes[2] = {}; for (auto& t : a.down > a.up ? a.down_text : a.up_text) votes[t.reader] += weight(t);
    int most = votes[1] > votes[0]; if (votes[most] > 0 && votes[most] >= .9f * (votes[0] + votes[1])) a.reader = most;
    return a;
}
// A page on its side has tall boxes, but folds and shadows make some too. So a page with many of them is also tried on its side,
// unless it is clear already: lines on their side are nonsense both ways up.
// The two can have read a different number of lines, so the mean of a line decides. The lines that were read here keep their text.
static int upright(ncnn::Net& det, Reader* r, Picture& p, vector<Line>& b, int& reader) {
    int flat = 0, tall = 0, quarters = 0; for (auto& l : b) if (l.h > 2 * l.w) tall++; else if (l.w > 2 * l.h) flat++;
    Look a = look(r, p, b);
    if (!a.clear() && 3 * tall > flat) {
        Picture q = turned(p, 1); auto c = lines(det, q.px.data(), q.w, q.h); Look s = look(r, q, c);
        if (s.clear() || s.mean() > a.mean()) { p = std::move(q); b = std::move(c); a = std::move(s); quarters = 1; }
    }
    bool over = a.down > a.up;
    if (over) { p = turned(p, 2); quarters += 2; for (auto& l : b) l.cx = p.w - l.cx, l.cy = p.h - l.cy; }
    auto& text = over ? a.down_text : a.up_text; for (size_t i = 0; i < text.size(); i++) b[i].text = text[i].s;
    reader = a.reader; return quarters;
}
int main(int argc, char** argv) {
    if (argc < 3) return 2;
    string dir = string(argv[1]) + "/"; double t = now(); ncnn::Net det; load(det, dir + "det"); Reader r[2]; const char* names[] = {"en", "hi"};
    for (int i = 0; i < 2; i++) { load(r[i].net, dir + names[i]); ifstream f(dir + names[i] + ".txt"); string l; while (getline(f, l)) r[i].chars.push_back(l); }
    printf("load %.2f s\n", now() - t);
    for (int a = 2; a < argc; a++) {
        Picture p; int c; FILE* g = fopen(argv[a], "rb"); if (!g || fscanf(g, "P6 %d %d %d", &p.w, &p.h, &c) != 3) { printf("cannot open %s\n", argv[a]); return 1; }
        if (fgetc(g) == EOF) return 1;
        p.px.resize((size_t)p.w * p.h * 3); size_t got = fread(p.px.data(), 1, p.px.size(), g); fclose(g); if (got != p.px.size()) { printf("%s is cut off\n", argv[a]); return 1; }
        t = now(); auto b = lines(det, p.px.data(), p.w, p.h); double t1 = now();
        int reader, quarters = upright(det, r, p, b, reader); double t2 = now();
        each_core(b.size(), [&](int i) { auto& l = b[i]; if (l.text.empty()) l.text = one(r, p, l, reader); });
        double t3 = now(); ofstream o(string(argv[a]) + ".lines");
        for (auto& l : b) o << l.cx << " " << l.cy << " " << l.ux << " " << l.uy << " " << l.w << " " << l.h << "\t" << l.text << "\n";
        ofstream(string(argv[a]) + ".txt") << layout::text(b, layout::reading_order(b));
        printf("%s: turned %d, %d lines, find %.2f, upright %.2f, read %.2f, order %.3f, total %.2f s\n", argv[a], quarters * 90, (int)b.size(), t1 - t, t2 - t1, t3 - t2, now() - t3, now() - t);
        fflush(stdout); empty_pools();
    }
    ifstream st("/proc/self/status"); string l; while (getline(st, l)) if (l.find("VmHWM") == 0) puts(l.c_str());
}
