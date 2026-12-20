// itch_tape.cpp - Nasdaq TotalView-ITCH 5.0 capture -> five-level book once a second (tape.hpp).
// Three threads (pipeline.hpp): reader (mmap + zstd) -> parser (order book) -> writer. No thread both reads and writes.
//
// Run : ./itch_tape --symbols QQQ,TQQQ --out out.csv [--start SEC --end SEC] [--pin r,p,w] -- file1.pcap.zst ...
//       (no files after --  ->  reads a decompressed pcap stream on stdin)
// The book is built from order messages, so start from the first capture of the day: orders entered before the
// first file are unknown. tbq / tsq = displayed size within 1% of the best price.
#include <algorithm>
#include <charconv>
#include <chrono>
#include <map>
#include <unordered_map>

#include "tape.hpp"

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
typedef int64_t i64;

static inline u16 be16(const u8 *p) { return (u16)(p[0] << 8 | p[1]); }
static inline u32 be32(const u8 *p) { return (u32)p[0] << 24 | (u32)p[1] << 16 | (u32)p[2] << 8 | p[3]; }
static inline u64 be64(const u8 *p) { return (u64)be32(p) << 32 | be32(p + 4); }

// ------------------------------------------------------------------ order book
struct Q { i64 sz = 0, ct = 0; };
struct Book {
    tape::Sym s;
    std::map<u32, Q> bid, ask;
    void add(bool is_bid, u32 px, i64 sz) { Q &q = (is_bid ? bid : ask)[px]; q.sz += sz; q.ct++; }
    void remove(bool is_bid, u32 px, i64 sz, bool gone) {
        auto &d = is_bid ? bid : ask;
        auto it = d.find(px);
        if (it == d.end()) return;
        it->second.sz -= sz;
        if (gone) it->second.ct--;
        if (it->second.sz <= 0) d.erase(it);
    }
    tape::Snap view() const {
        tape::Snap k;
        auto take = [](auto it, auto end, tape::Lvl *out, int &n, double &total) {
            if (it == end) return;
            double best = it->first;
            for (; it != end; ++it) {
                if (std::abs((double)it->first - best) > 0.01 * best) break;
                if (n < tape::LEVELS) out[n++] = {it->first / 10000.0, it->second.sz, it->second.ct};
                total += (double)it->second.sz;
            }
        };
        take(bid.rbegin(), bid.rend(), k.b, k.nb, k.tbq);
        take(ask.begin(), ask.end(), k.a, k.na, k.tsq);
        return k;
    }
};

struct Order { int book; bool is_bid; u32 px; i64 sh; };
struct Span { u32 off, len; };

struct Parser {
    std::vector<Book> books;
    std::unordered_map<u64, int> by8;
    std::unordered_map<u64, Order> orders;
    tape::Out out;
    u64 tc[256] = {0};
    u64 bad_msgs = 0, n_msgs = 0;
    u8 cls[65536];   // per stock-locate: 0 unknown, 1 tracked symbol, 2 other symbol
    int bidx[65536];
    Parser() { memset(cls, 0, sizeof cls); }
    int sym_of(u16 loc, const u8 *sym) {
        if (cls[loc] == 1) return bidx[loc];
        if (cls[loc] == 2) return -1;
        int bi = find_sym(sym);
        cls[loc] = bi < 0 ? 2 : 1;
        bidx[loc] = bi;
        return bi;
    }
    int find_sym(const u8 *p) {
        u64 k;
        memcpy(&k, p, 8);
        auto it = by8.find(k);
        return it == by8.end() ? -1 : it->second;
    }

    // before any change to a symbol: close the last second's snapshot if a new one has begun
    void tick(int bi, u64 ts) { Book &b = books[bi]; out.tick(b.s, ts, [&] { return b.view(); }); }
    void trade(int bi, u32 px, u64 sz) { tape::Sym &s = books[bi].s; s.ltp = px / 10000.0; s.vol += sz; }

    void feed(u64 ts_recv, const u8 *base, const Span *sp, size_t nsp, size_t skip) {
        for (size_t k = skip; k < nsp; k++) {
            const u8 *m = base + sp[k].off;
            u32 n = sp[k].len;
            if (n < 12) continue;
            u8 t = m[0];
            tc[t]++;
            n_msgs++;
            switch (t) {
            case 'A':
            case 'F': {
                if (n < 36) { bad_msgs++; break; }
                int bi = sym_of(be16(m + 1), m + 24);
                if (bi < 0) break;
                tick(bi, ts_recv);
                bool is_bid = m[19] == 'B';
                u32 px = be32(m + 32);
                i64 sh = be32(m + 20);
                orders[be64(m + 11)] = Order{bi, is_bid, px, sh};
                books[bi].add(is_bid, px, sh);
                break;
            }
            case 'D': {
                if (n < 19) { bad_msgs++; break; }
                if (cls[be16(m + 1)] != 1) break;
                auto it = orders.find(be64(m + 11));
                if (it == orders.end()) break;
                Order o = it->second;
                tick(o.book, ts_recv);
                orders.erase(it);
                books[o.book].remove(o.is_bid, o.px, o.sh, true);
                break;
            }
            case 'U': {
                if (n < 35) { bad_msgs++; break; }
                if (cls[be16(m + 1)] != 1) break;
                auto it = orders.find(be64(m + 11));
                if (it == orders.end()) break;
                Order o = it->second;
                tick(o.book, ts_recv);
                orders.erase(it);
                Book &b = books[o.book];
                b.remove(o.is_bid, o.px, o.sh, true);
                u32 px = be32(m + 31);
                i64 sh = be32(m + 27);
                orders[be64(m + 19)] = Order{o.book, o.is_bid, px, sh};
                b.add(o.is_bid, px, sh);
                break;
            }
            case 'X': {
                if (n < 23) { bad_msgs++; break; }
                if (cls[be16(m + 1)] != 1) break;
                auto it = orders.find(be64(m + 11));
                if (it == orders.end()) break;
                Order &o = it->second;
                tick(o.book, ts_recv);
                i64 sh = std::min<i64>(be32(m + 19), o.sh);
                books[o.book].remove(o.is_bid, o.px, sh, sh >= o.sh);
                o.sh -= sh;
                if (o.sh <= 0) orders.erase(it);
                break;
            }
            case 'E':
            case 'C': {
                if (n < (t == 'C' ? 36u : 31u)) { bad_msgs++; break; }
                if (cls[be16(m + 1)] != 1) break;
                auto it = orders.find(be64(m + 11));
                if (it == orders.end()) break;
                Order &o = it->second;
                tick(o.book, ts_recv);
                i64 sh = std::min<i64>(be32(m + 19), o.sh);
                Book &b = books[o.book];
                b.remove(o.is_bid, o.px, sh, sh >= o.sh);
                o.sh -= sh;
                bool printable = true;
                u32 px = o.px;
                if (t == 'C') { printable = m[31] == 'Y'; px = be32(m + 32); }
                if (printable) trade(o.book, px, (u64)sh);
                if (o.sh <= 0) orders.erase(it);
                break;
            }
            case 'P': {
                if (n < 44) { bad_msgs++; break; }
                int bi = sym_of(be16(m + 1), m + 24);
                if (bi < 0) break;
                tick(bi, ts_recv);
                trade(bi, be32(m + 32), be32(m + 20));
                break;
            }
            case 'Q': {
                if (n < 40) { bad_msgs++; break; }
                int bi = sym_of(be16(m + 1), m + 19);
                if (bi < 0) break;
                if (be64(m + 11)) {   // an opening, closing or halt cross
                    tick(bi, ts_recv);
                    trade(bi, be32(m + 27), be64(m + 11));
                }
                break;
            }
            case 'R':
                if (n >= 19) sym_of(be16(m + 1), m + 11);
                break;
            default: break;
            }
        }
    }
};

// ------------------------------------------------------------------ MoldUDP64 sequencing (A/B duplicates, re-order, gaps)
struct Pend { u64 count, ts; std::vector<u8> pl; std::vector<Span> sp; };
struct Sess { bool init = false; u64 next = 0; std::map<u64, Pend> pend; };

struct Sequencer {
    Parser &P;
    size_t window;
    std::unordered_map<std::string, Sess> sessions;
    u64 dup = 0, held = 0, gap = 0, overlap = 0;
    Sequencer(Parser &p, size_t w) : P(p), window(w) {}

    void emit(Sess &S, u64 seq, u64 count, u64 ts, const u8 *pl, const std::vector<Span> &sp) {
        if (seq + count <= S.next) { dup++; return; }
        size_t skip = 0;
        if (S.next > seq) { overlap += S.next - seq; skip = S.next - seq; }
        if (skip < sp.size()) P.feed(ts, pl, sp.data(), sp.size(), skip);
        S.next = seq + count;
    }
    void drain(Sess &S) {
        while (!S.pend.empty()) {
            auto it = S.pend.begin();
            if (it->first > S.next) break;
            u64 k = it->first;
            Pend p = std::move(it->second);
            S.pend.erase(it);
            emit(S, k, p.count, p.ts, p.pl.data(), p.sp);
        }
    }
    void push(const std::string &key, u64 seq, u64 count, u64 ts, const u8 *pl, size_t n, const std::vector<Span> &sp) {
        Sess &S = sessions[key];
        if (!S.init) { S.init = true; S.next = seq; }
        if (seq + count <= S.next) { dup++; return; }
        if (seq > S.next) {
            if (S.pend.count(seq)) { dup++; return; }
            Pend p;
            p.count = count; p.ts = ts; p.pl.assign(pl, pl + n); p.sp = sp;
            S.pend.emplace(seq, std::move(p));
            held++;
            if (S.pend.size() > window) {
                u64 k = S.pend.begin()->first;
                gap += k - S.next;
                S.next = k;
                drain(S);
            }
            return;
        }
        emit(S, seq, count, ts, pl, sp);
        drain(S);
    }
    void flush() {
        for (auto &kv : sessions) {
            Sess &S = kv.second;
            while (!S.pend.empty()) {
                auto it = S.pend.begin();
                u64 k = it->first;
                if (k > S.next) { gap += k - S.next; S.next = k; }
                Pend p = std::move(it->second);
                S.pend.erase(it);
                emit(S, k, p.count, p.ts, p.pl.data(), p.sp);
            }
        }
    }
};

// ------------------------------------------------------------------ main
static bool is_magic(const u8 *p, bool &le, bool &nano) {
    static const u8 M[4][4] = {{0xd4, 0xc3, 0xb2, 0xa1}, {0xa1, 0xb2, 0xc3, 0xd4}, {0x4d, 0x3c, 0xb2, 0xa1}, {0xa1, 0xb2, 0x3c, 0x4d}};
    for (int i = 0; i < 4; i++)
        if (!memcmp(p, M[i], 4)) { le = (i == 0 || i == 2); nano = (i >= 2); return true; }
    return false;
}

int main(int argc, char **argv) {
    static Parser P;   // ~1 MB of per-locate tables: keep off the stack
    std::string symbols = "QQQ,TQQQ,SQQQ", out = "out";
    size_t window = 2048;
    int pin_r = -1, pin_p = -1, pin_w = -1;
    std::vector<std::string> files;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "--symbols" && i + 1 < argc) symbols = argv[++i];
        else if (a == "--out" && i + 1 < argc) out = argv[++i];
        else if (a == "--reorder-window" && i + 1 < argc) window = strtoul(argv[++i], nullptr, 10);
        else if (a == "--start" && i + 1 < argc) P.out.t0 = strtoull(argv[++i], nullptr, 10);
        else if (a == "--end" && i + 1 < argc) P.out.t1 = strtoull(argv[++i], nullptr, 10);
        else if (a == "--pin" && i + 1 < argc) hft::parse_pin(argv[++i], pin_r, pin_p, pin_w);
        else if (a == "--") { for (int j = i + 1; j < argc; j++) files.push_back(argv[j]); break; }
        else { fprintf(stderr, "usage: itch_tape --symbols A,B,C --out out.csv [--start SEC --end SEC] [--pin r,p,w] [-- files.pcap.zst ...]\n"); return 1; }
    }
    {
        size_t s = 0;
        while (s <= symbols.size()) {
            size_t e = symbols.find(',', s);
            if (e == std::string::npos) e = symbols.size();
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
    }
    P.orders.reserve(1 << 20);

    hft::Writer wr(pin_w);
    P.out.start(wr, out);
    hft::Reader rd(files, pin_r);
    wr.start();
    rd.start();
    hft::pin_this_thread(pin_p);
    hft::Stream in(rd.ch);

    Sequencer Q(P, window);
    u64 first_sec = 0;
    bool le = true, nano = false, have_hdr = false, past_end = false;
    u32 network = 1;
    u64 npk = 0, non_udp = 0, short_udp = 0, hb = 0, trunc = 0, nfiles = 0, unsupported = 0;
    auto t0 = std::chrono::steady_clock::now(), tl = t0;
    std::vector<Span> sp;
    sp.reserve(512);
    auto rd32 = [&](const u8 *p) -> u32 { return le ? (u32)p[0] | (u32)p[1] << 8 | (u32)p[2] << 16 | (u32)p[3] << 24 : be32(p); };
    for (;;) {
        const u8 *m4 = in.peek(4);
        if (!m4) break;
        bool l2, n2;
        if (is_magic(m4, l2, n2)) {   // (next) pcap file header
            const u8 *fh = in.peek(24);
            if (!fh) break;
            le = l2; nano = n2;
            network = rd32(fh + 20) & 0x0FFFFFFF;
            in.consume(24);
            have_hdr = true;
            nfiles++;
            continue;
        }
        if (!have_hdr) { fprintf(stderr, "input is not a classic pcap stream (pcapng is not supported; use editcap -F pcap)\n"); _exit(3); }
        const u8 *h = in.peek(16);
        if (!h) break;
        u32 sec = rd32(h), frac = rd32(h + 4), incl = rd32(h + 8);
        if (incl > (1u << 20)) { fprintf(stderr, "corrupt record length %u\n", incl); _exit(4); }
        h = in.peek(16 + (size_t)incl);
        if (!h) { trunc = 1; break; }
        const u8 *d = h + 16;
        in.consume(16 + (size_t)incl);
        u64 ts = (u64)sec * 1000000000ull + (nano ? frac : (u64)frac * 1000);
        if (ts / 1000000000ull > P.out.t1 && P.out.t1 != ~0ull) { past_end = true; break; }
        npk++;
        if ((npk & 0x3FFFF) == 0) {
            auto now = std::chrono::steady_clock::now();
            if (std::chrono::duration<double>(now - tl).count() > 20) {
                tl = now;
                fprintf(stderr, "  ... itch_tape: %llu packets, %llu messages, file %llu, %.0fs elapsed\n", (unsigned long long)npk,
                        (unsigned long long)P.n_msgs, (unsigned long long)nfiles, std::chrono::duration<double>(now - t0).count());
            }
        }
        // ---- link / IP / UDP
        size_t n = incl, off, udp;
        u32 et;
        if (network == 1) {
            if (n < 14) { non_udp++; continue; }
            et = be16(d + 12);
            off = 14;
            while ((et == 0x8100 || et == 0x88A8 || et == 0x9100) && n >= off + 4) { et = be16(d + off + 2); off += 4; }
        } else if (network == 113 && n >= 16) { et = be16(d + 14); off = 16; }
        else if (network == 276 && n >= 20) { et = be16(d); off = 20; }
        else if ((network == 101 || network == 12) && n >= 1) { et = (d[0] >> 4 == 4) ? 0x0800 : 0x86DD; off = 0; }
        else { unsupported++; continue; }
        if (et == 0x0800) {
            if (n < off + 20 || d[off + 9] != 17) { non_udp++; continue; }
            if (((d[off + 6] & 0x3F) << 8) | d[off + 7]) { non_udp++; continue; }  // fragment
            udp = off + (d[off] & 0x0F) * 4;
        } else if (et == 0x86DD) {
            if (n < off + 40 || d[off + 6] != 17) { non_udp++; continue; }
            udp = off + 40;
        } else { non_udp++; continue; }
        if (n < udp + 8) { non_udp++; continue; }
        size_t ulen = be16(d + udp + 4);
        size_t plen = ulen >= 8 ? std::min(ulen - 8, n - udp - 8) : 0;
        const u8 *pl = d + udp + 8;
        // ---- MoldUDP64
        if (plen < 20) { short_udp++; continue; }
        u64 count = be16(pl + 18);
        if (count == 0 || count == 0xFFFF) { hb++; continue; }
        u64 seq = be64(pl + 10);
        sp.clear();
        size_t pos = 20;
        for (u64 i = 0; i < count; i++) {
            if (pos + 2 > plen) break;
            size_t ln = be16(pl + pos);
            pos += 2;
            if (pos + ln > plen) break;
            sp.push_back(Span{(u32)pos, (u32)ln});
            pos += ln;
        }
        if (!first_sec) first_sec = ts / 1000000000ull;
        Q.push(std::string((const char *)pl, 10), seq, count, ts, pl, plen, sp);
    }
    Q.flush();
    for (auto &b : P.books) if (b.s.dirty) P.out.row(b.s, b.view());
    P.out.close();
    wr.finish();
    double secs = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    fprintf(stderr, "itch_tape: %llu files, %llu packets, %llu itch messages in %.1fs\n", (unsigned long long)nfiles, (unsigned long long)npk,
            (unsigned long long)P.n_msgs, secs);
    fprintf(stderr, "  dup_packets=%llu held_out_of_order=%llu gap_msgs=%llu overlap_msgs=%llu heartbeats=%llu non_udp=%llu short_udp=%llu bad_msgs=%llu truncated=%llu unsupported_link=%llu\n",
            (unsigned long long)Q.dup, (unsigned long long)Q.held, (unsigned long long)Q.gap, (unsigned long long)Q.overlap,
            (unsigned long long)hb, (unsigned long long)non_udp, (unsigned long long)short_udp, (unsigned long long)P.bad_msgs,
            (unsigned long long)trunc, (unsigned long long)unsupported);
    fprintf(stderr, "wrote %llu snapshots (%llu skipped: one-sided or crossed book) -> %s\n", (unsigned long long)P.out.rows, (unsigned long long)P.out.bad, out.c_str());
    fprintf(stderr, "CHECK lost=%llu first_second=%llu\n", (unsigned long long)Q.gap, (unsigned long long)first_sec);
    if (past_end) _exit(0);   // the window is done: leave the rest of the input unread
    in.drain();
    rd.join();
    return 0;
}
