// order_lines FILE...   Reads lines of "cx cy ux uy w h<TAB>text" and writes the text in reading order.
// With --rows the page is read straight across, as before there was a layout step. With several files it writes FILE.txt each.
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <sstream>
#include "layout.h"

int main(int argc, char** argv) {
    int first = 1;
    layout::Settings set;
    if (argc > 1 && !strcmp(argv[1], "--rows")) { set.least = 1 << 30; first = 2; }
    for (int a = first; a < argc; a++) {
        std::ifstream in(argv[a]);
        if (!in) { fprintf(stderr, "cannot open %s\n", argv[a]); return 1; }
        std::vector<layout::Line> lines;
        for (std::string s; std::getline(in, s);) {
            layout::Line l;
            std::istringstream numbers(s);
            size_t tab = s.find('\t');
            if (tab == std::string::npos || !(numbers >> l.cx >> l.cy >> l.ux >> l.uy >> l.w >> l.h)) { fprintf(stderr, "bad line in %s\n", argv[a]); return 1; }
            l.text = s.substr(tab + 1);
            lines.push_back(l);
        }
        std::string t = layout::text(lines, layout::reading_order(lines, set));
        if (argc - first == 1) std::cout << t;
        else std::ofstream(std::string(argv[a]) + ".txt") << t;
    }
}
