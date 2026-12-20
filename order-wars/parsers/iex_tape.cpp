// iex_tape.cpp - IEX DEEP 1.0 capture (IEX-TP v1, pcap or pcapng) -> five-level book once a second (tape.hpp).
// Three threads (pipeline.hpp): reader -> parser (book by price) -> writer. No thread both reads and writes.
//
// Run : gzip -dc data_feeds_..._DEEP1.0.pcap.gz | ./iex_tape --symbols QQQ,TQQQ --out out.csv [--start SEC --end SEC]
//       ./iex_tape --symbols QQQ --out out.csv -- file.pcap file.pcap.zst
// Needs DEEP (price levels); TOPS has only the best bid and ask. IEX does not publish how many orders stand at a level, so
// bo / ao are 0. tbq / tsq = all displayed size on IEX within 1% of the best price. Volume is IEX's own trades.
#include <algorithm>
#include <cmath>
#include <map>
#include <unordered_map>

#include "tape.hpp"

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
typedef int64_t i64;

static inline u16 be16(const u8 *p) { return (u16)(p[0] << 8 | p[1]); }
static inline u16 le16(const u8 *p) { return (u16)(p[0] | p[1] << 8); }
static inline u32 le32(const u8 *p) { return (u32)p[0] | (u32)p[1] << 8 | (u32)p[2] << 16 | (u32)p[3] << 24; }
static inline u64 le64(const u8 *p) { return (u64)le32(p) | (u64)le32(p + 4) << 32; }

struct Book {
    tape::Sym s;
    std::map<i64, i64> bid, ask;
    tape::Snap view() const {
        tape::Snap k;
        auto take = [](auto it, auto end, tape::Lvl *out, int &n, double &total) {
            if (it == end) return;
            double best = (double)it->first;
            for (; it != end; ++it) {
                if (std::abs((double)it->first - best) > 0.01 * best) break;
                if (n < tape::LEVELS) out[n++] = {it->first / 10000.0, it->second, 0};
                total += (double)it->second;
            }
        };
        take(bid.rbegin(), bid.rend(), k.b, k.nb, k.tbq);
        take(ask.begin(), ask.end(), k.a, k.na, k.tsq);
        return k;
    }
};

struct Parser {
    std::vector<Book> books;
    std::unordered_map<u64, int> by8;
    tape::Out out;
    u64 n_msgs = 0, levels = 0, trades = 0, last_sec = 0;
    u64 first_seq = 0, next_seq = 0, lost = 0;          // IEX-TP numbers every message: what never arrived can be counted

    void message(const u8 *m, size_t n) {
        n_msgs++;
        if (n < 18) return;
        u8 t = m[0];
        if (t != '8' && t != '5' && t != 'T') return;      // buy level, sell level, trade report
        u64 ts = le64(m + 2), k;
        last_sec = ts / 1000000000ull;
        memcpy(&k, m + 10, 8);
        auto it = by8.find(k);
        if (it == by8.end() || n < 30) return;
        Book &b = books[it->second];
        u32 size = le32(m + 18);
        i64 px = (i64)le64(m + 22);
        out.tick(b.s, ts, [&] { return b.view(); });
        if (t == 'T') { b.s.ltp = px / 10000.0; b.s.vol += size; trades++; return; }
        auto &side = t == '8' ? b.bid : b.ask;
        if (size) side[px] = size; else side.erase(px);
        levels++;
    }
    void packet(const u8 *p, size_t n) {
        if (n < 40 || p[0] != 1) return;                    // IEX-TP version 1 header
        size_t end = std::min<size_t>(n, 40 + (size_t)le16(p + 12)), off = 40;
        u64 count = le16(p + 14), seq = le64(p + 24);
        if (count && seq) {
            if (!first_seq) first_seq = next_seq = seq;
            if (seq > next_seq) lost += seq - next_seq;
            next_seq = std::max(next_seq, seq + count);
        }
        while (off + 2 <= end) {
            size_t ml = le16(p + off);
            off += 2;
            if (off + ml > end) break;
            message(p + off, ml);
            off += ml;
        }
    }
    void frame(u32 link, const u8 *d, size_t n) {
        size_t off;
        if (link == 1) {
            if (n < 14) return;
            u16 et = be16(d + 12);
            off = 14;
            while ((et == 0x8100 || et == 0x88A8) && n >= off + 4) { et = be16(d + off + 2); off += 4; }
            if (et != 0x0800) return;
        } else if (link == 101) off = 0;
        else if (link == 113) off = 16;
        else return;
        if (n < off + 28 || d[off] >> 4 != 4 || d[off + 9] != 17) return;
        size_t udp = off + (d[off] & 15) * 4;
        if (n >= udp + 8) packet(d + udp + 8, n - udp - 8);
    }
};

int main(int argc, char **argv) {
    static Parser P;
    std::string symbols, out = "out.csv";
    std::vector<std::string> files;
    int pr = -1, pp = -1, pw = -1;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "--symbols" && i + 1 < argc) symbols = argv[++i];
        else if (a == "--out" && i + 1 < argc) out = argv[++i];
        else if (a == "--start" && i + 1 < argc) P.out.t0 = strtoull(argv[++i], nullptr, 10);
        else if (a == "--end" && i + 1 < argc) P.out.t1 = strtoull(argv[++i], nullptr, 10);
        else if (a == "--pin" && i + 1 < argc) hft::parse_pin(argv[++i], pr, pp, pw);
        else if (a == "--") { for (int j = i + 1; j < argc; j++) files.push_back(argv[j]); break; }
        else { fprintf(stderr, "usage: iex_tape --symbols A,B --out out.csv [--start SEC --end SEC] [--pin r,p,w] [-- files.pcap ...]\n"); return 1; }
    }
    for (size_t s = 0; s < symbols.size();) {
        size_t e = std::min(symbols.find(',', s), symbols.size());
        std::string sym = symbols.substr(s, e - s);
        for (auto &c : sym) c = (char)toupper(c);
        if (!sym.empty()) {
            char k8[8];
            memset(k8, ' ', 8);
            memcpy(k8, sym.data(), std::min<size_t>(8, sym.size()));
            u64 k;
            memcpy(&k, k8, 8);
            P.by8[k] = (int)P.books.size();
            P.books.push_back(Book());
            P.books.back().s.name = sym;
        }
        s = e + 1;
    }
    if (P.books.empty()) { fprintf(stderr, "need --symbols\n"); return 1; }

    hft::Writer wr(pw);
    P.out.start(wr, out);
    hft::Reader rd(files, pr);
    wr.start();
    rd.start();
    hft::pin_this_thread(pp);
    hft::Stream in(rd.ch);
    auto t0 = std::chrono::steady_clock::now();
    u64 npk = 0;
    bool ng = false, have = false, past_end = false;
    u32 link = 1;
    std::vector<u32> links;
    const u64 stop = P.out.t1 == ~0ull ? ~0ull : P.out.t1 + 1;
    while (!past_end) {
        const u8 *p = in.peek(4);
        if (!p) break;
        u32 magic = le32(p);
        if (magic == 0xA1B2C3D4u || magic == 0xA1B23C4Du) {         // classic pcap file header
            p = in.peek(24);
            if (!p) break;
            link = le32(p + 20) & 0x0FFFFFFF;
            in.consume(24);
            ng = false; have = true;
            continue;
        }
        if (magic == 0x0A0D0D0Au) { ng = have = true; links.clear(); }   // pcapng section header
        if (!have) { fprintf(stderr, "input is not a pcap or pcapng stream\n"); _exit(3); }
        if (ng) {
            p = in.peek(8);
            if (!p) break;
            u32 type = le32(p), len = le32(p + 4);
            if (len < 12 || len > (1u << 20)) { fprintf(stderr, "corrupt block length %u\n", len); _exit(4); }
            p = in.peek(len);
            if (!p) break;
            if (type == 1) links.push_back(le16(p + 8));
            else if (type == 6 && len >= 32) {
                u32 ifc = le32(p + 8), cap = std::min(le32(p + 20), len - 32);
                P.frame(ifc < links.size() ? links[ifc] : 1, p + 28, cap);
                npk++;
            } else if (type == 3 && len >= 16) { P.frame(links.empty() ? 1 : links[0], p + 12, len - 16); npk++; }
            in.consume(len);
        } else {
            p = in.peek(16);
            if (!p) break;
            u32 cap = le32(p + 8);
            if (cap > (1u << 20)) { fprintf(stderr, "corrupt record length %u\n", cap); _exit(4); }
            p = in.peek(16 + (size_t)cap);
            if (!p) break;
            P.frame(link, p + 16, cap);
            npk++;
            in.consume(16 + (size_t)cap);
        }
        past_end = P.last_sec > stop;
    }
    for (auto &b : P.books) if (b.s.dirty) P.out.row(b.s, b.view());
    P.out.close();
    wr.finish();
    double secs = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    fprintf(stderr, "iex_tape: %llu packets, %llu messages in %.1fs; for your symbols: %llu level updates, %llu trades\n", (unsigned long long)npk,
            (unsigned long long)P.n_msgs, secs, (unsigned long long)P.levels, (unsigned long long)P.trades);
    fprintf(stderr, "wrote %llu snapshots (%llu skipped: one-sided or crossed book) -> %s\n", (unsigned long long)P.out.rows, (unsigned long long)P.out.bad, out.c_str());
    fprintf(stderr, "CHECK lost=%llu before_first=%llu\n", (unsigned long long)P.lost, (unsigned long long)(P.first_seq ? P.first_seq - 1 : 0));
    if (past_end) _exit(0);   // the window is done: leave the rest of the input unread
    in.drain();
    rd.join();
    return 0;
}
