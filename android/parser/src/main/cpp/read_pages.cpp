// Reads pictures of pages with PP-OCRv5 mobile and ncnn, the program of experiment J.
//   read_pages MODELS IMAGE.ppm...   writes IMAGE.ppm.lines (input of layout_main.cpp) and IMAGE.ppm.txt
// See docs/adr/0014-ncnn-for-scanned-pages.md. The app does not contain it yet.
#include <net.h>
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
static void load(ncnn::Net& n, const string& p) {
    n.opt.num_threads = 4;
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
    return found;
}
struct Text { string s; float sure; int n; };  // sure: mean over the letters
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
static Text surer(Reader* r, const Picture& p, const Line& b) {
    auto e = read(r[0], p.px.data(), p.w, p.h, b), f = read(r[1], p.px.data(), p.w, p.h, b); return e.sure * e.n > f.sure * f.n ? e : f;
}
// A page on its side has tall boxes. Upside down looks the same to the detector, so the longest lines are read both ways.
static int upright(ncnn::Net& det, Reader* r, Picture& p, vector<Line>& b) {
    float flat = 0, tall = 0; int quarters = 0; for (auto& l : b) (l.h > l.w ? tall : flat) += l.w * l.h;
    if (tall > flat) { p = turned(p, 1); b = lines(det, p.px.data(), p.w, p.h); quarters = 1; }
    sort(b.begin(), b.end(), [](auto& x, auto& y) { return x.w > y.w; });
    float up = 0, down = 0;
    for (size_t i = 0; i < min<size_t>(5, b.size()); i++) { Line l = b[i]; up += surer(r, p, l).sure; l.ux = -l.ux; l.uy = -l.uy; down += surer(r, p, l).sure; }
    if (down > up) { p = turned(p, 2); for (auto& l : b) l.cx = p.w - l.cx, l.cy = p.h - l.cy; quarters += 2; }
    return quarters;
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
        int quarters = upright(det, r, p, b); double t2 = now();
        for (auto& l : b) l.text = surer(r, p, l).s;
        double t3 = now(); ofstream o(string(argv[a]) + ".lines");
        for (auto& l : b) o << l.cx << " " << l.cy << " " << l.ux << " " << l.uy << " " << l.w << " " << l.h << "\t" << l.text << "\n";
        ofstream(string(argv[a]) + ".txt") << layout::text(b, layout::reading_order(b));
        printf("%s: turned %d, %d lines, find %.2f, upright %.2f, read %.2f, order %.3f, total %.2f s\n", argv[a], quarters * 90, (int)b.size(), t1 - t, t2 - t1, t3 - t2, now() - t3, now() - t);
        fflush(stdout);
    }
    ifstream st("/proc/self/status"); string l; while (getline(st, l)) if (l.find("VmHWM") == 0) puts(l.c_str());
}
