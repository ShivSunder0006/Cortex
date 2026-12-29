// The program of experiment J: reads pictures of pages with the code of the app.
//   read_pages MODELS IMAGE.ppm...   writes IMAGE.ppm.lines (input of layout_main.cpp) and IMAGE.ppm.txt
#include <fstream>
#include "reader.h"
int main(int argc, char** argv) {
    if (argc < 3) return 2;
    double t = now(); ncnn::Net det; Reader r[2]; vector<FILE*> files;
    auto open = [&](const char* name) { files.push_back(fopen((string(argv[1]) + "/" + name).c_str(), "rb")); return files.back(); };
    if (!load(det, open("det.ncnn.param"), open("det.ncnn.bin")) || !load(r[0], open("en.ncnn.param"), open("en.ncnn.bin"), open("en.txt")) ||
        !load(r[1], open("hi.ncnn.param"), open("hi.ncnn.bin"), open("hi.txt"))) { printf("cannot load the models in %s\n", argv[1]); return 1; }
    for (auto f : files) fclose(f);
    printf("load %.2f s\n", now() - t);
    for (int a = 2; a < argc; a++) {
        Picture p; int c; FILE* g = fopen(argv[a], "rb"); if (!g || fscanf(g, "P6 %d %d %d", &p.w, &p.h, &c) != 3) { printf("cannot open %s\n", argv[a]); return 1; }
        if (fgetc(g) == EOF) return 1;
        p.px.resize((size_t)p.w * p.h * 3); size_t got = fread(p.px.data(), 1, p.px.size(), g); fclose(g); if (got != p.px.size()) { printf("%s is cut off\n", argv[a]); return 1; }
        t = now(); Page page; read_page(det, r, p, page); auto& b = page.lines;
        ofstream o(string(argv[a]) + ".lines");
        for (auto& l : b) o << l.cx << " " << l.cy << " " << l.ux << " " << l.uy << " " << l.w << " " << l.h << "\t" << l.text << "\n";
        ofstream(string(argv[a]) + ".txt") << layout::text(b, page.order);
        printf("%s: turned %d, %d lines, find %.2f, upright %.2f, read %.2f, total %.2f s\n", argv[a], page.quarters * 90, (int)b.size(), page.find, page.upright, page.read, now() - t);
        fflush(stdout);
    }
    ifstream st("/proc/self/status"); string l; while (getline(st, l)) if (l.find("VmHWM") == 0) puts(l.c_str());
}
