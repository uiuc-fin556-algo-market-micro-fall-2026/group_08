// tape.hpp - one output format for every venue: a five-level book once a second, per symbol.
//
//   ts,symbol,ltp,volume,tbq,tsq,bp1,bq1,bo1,...,bp5,bq5,bo5,ap1,aq1,ao1,...,ap5,aq5,ao5
//
// ts      UTC epoch second the snapshot describes (the book as it stood at that instant)
// volume  traded since the start of the run; tbq / tsq  resting size near the price (see each parser)
// bo / ao orders at the level, 0 where the venue does not publish it
// A second with no update for a symbol gets no row: nothing changed.
#pragma once
#include <charconv>
#include "pipeline.hpp"

namespace tape {

constexpr int LEVELS = 5;
struct Lvl { double px; int64_t sz; int64_t ct; };
struct Snap { int nb = 0, na = 0; Lvl b[LEVELS], a[LEVELS]; double tbq = 0, tsq = 0; };
struct Sym { std::string name; double ltp = 0; uint64_t vol = 0, sec = 0; bool dirty = false; };

struct Out : hft::Out {
    uint64_t t0 = 0, t1 = ~0ull, bad = 0;   // only snapshots in [t0, t1) seconds are written
    void u(uint64_t v) { char t[24]; auto r = std::to_chars(t, t + 24, v); add(t, (size_t)(r.ptr - t)); }
    void d(double v) { char t[48]; int k = snprintf(t, sizeof t, "%.10g", v); add(t, (size_t)k); }

    void start(hft::Writer &w, const std::string &path) {
        std::string h = "ts,symbol,ltp,volume,tbq,tsq";
        for (const char *s : {"b", "a"})
            for (int i = 1; i <= LEVELS; i++) {
                char t[40];
                snprintf(t, sizeof t, ",%sp%d,%sq%d,%so%d", s, i, s, i, s, i);
                h += t;
            }
        open(w, path, h + "\n");
    }
    void side(const Lvl *l, int n) {
        for (int i = 0; i < LEVELS; i++) {
            push_back(',');
            if (i < n) d(l[i].px);
            push_back(','); u(i < n ? (uint64_t)l[i].sz : 0);
            push_back(','); u(i < n ? (uint64_t)l[i].ct : 0);
        }
    }
    void row(const Sym &s, const Snap &k) {
        uint64_t ts = s.sec + 1;
        if (ts < t0 || ts >= t1) return;
        // a book that is still being rebuilt can be crossed or out of order: say so in the counts, never write it
        bool ok = k.nb && k.na && k.b[0].px < k.a[0].px;
        for (int i = 1; i < k.nb; i++) ok = ok && k.b[i].px < k.b[i - 1].px;
        for (int i = 1; i < k.na; i++) ok = ok && k.a[i].px > k.a[i - 1].px;
        if (!ok) { bad++; return; }
        u(ts); push_back(','); add(s.name.data(), s.name.size()); push_back(',');
        if (s.ltp > 0) d(s.ltp);
        push_back(','); u(s.vol); push_back(','); u((uint64_t)k.tbq); push_back(','); u((uint64_t)k.tsq);
        side(k.b, k.nb); side(k.a, k.na); push_back('\n');
        rows++;
        check();
    }
    // call BEFORE a book or trade change: when a new second has begun, the state left by the last one is written
    template <class F> void tick(Sym &s, uint64_t ts_ns, F &&view) {
        uint64_t sec = ts_ns / 1000000000ull;
        if (s.dirty && sec > s.sec) { row(s, view()); s.dirty = false; }
        if (sec > s.sec) s.sec = sec;
        s.dirty = true;
    }
};

}  // namespace tape
