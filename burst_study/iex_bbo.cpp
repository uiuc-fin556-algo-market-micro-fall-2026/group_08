// Rebuild best bid/ask from IEX DEEP price-level updates (one symbol). size 0 removes a level.
// A row is emitted only when an event is complete (flag bit 0x1) and the best bid or ask price changed.
// Built automatically by box_pipeline.py: g++ -O2 -shared -fPIC
#include <cstdint>
#include <map>
extern "C" int64_t iex_bbo(int64_t n, const uint8_t* is_bid, const int64_t* px, const int64_t* sz, const uint8_t* flags,
                           int64_t* idx, int64_t* bid, int64_t* ask) {
    std::map<int64_t, int64_t> B, A;
    int64_t k = 0, lb = -1, la = -1;
    for (int64_t i = 0; i < n; i++) {
        auto& m = is_bid[i] ? B : A;
        if (sz[i] == 0) m.erase(px[i]); else m[px[i]] = sz[i];
        if (!(flags[i] & 1)) continue;
        int64_t b = B.empty() ? 0 : B.rbegin()->first, a = A.empty() ? 0 : A.begin()->first;
        if (b != lb || a != la) { idx[k] = i; bid[k] = b; ask[k] = a; k++; lb = b; la = a; }
    }
    return k;
}
