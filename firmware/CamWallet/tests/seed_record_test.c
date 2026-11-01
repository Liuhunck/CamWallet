#include "seed_record.h"
#include "wallet.h"
#include <assert.h>
#include <string.h>
int main(void) {
    uint8_t seed[64], loaded[64], page[256], blind[32] = {1}, before[20], after[20];
    memset(seed, 42, sizeof(seed)); memset(page, 255, sizeof(page));
    assert(seed_record_read(page, loaded) == 0);
    seed_record_make(seed, page);
    assert(wallet_create(seed, 64, blind) && wallet_address(before));
    wallet_clear();
    assert(seed_record_read(page, loaded) == 1 && !memcmp(seed, loaded, 64));
    assert(wallet_create(loaded, 64, blind) && wallet_address(after));
    assert(!memcmp(before, after, 20)); wallet_clear();
    for (unsigned i = 0; i < 256; ++i) {
        page[i] ^= 1;
        assert(seed_record_read(page, loaded) == -1);
        for (unsigned j = 0; j < 64; ++j) assert(loaded[j] == 0);
        page[i] ^= 1;
    }
    /* Torn writes never become valid accounts. */
    for (unsigned i = 1; i < 104; ++i) {
        uint8_t torn[256]; memset(torn, 255, sizeof(torn)); memcpy(torn, page, i);
        assert(seed_record_read(torn, loaded) == -1);
    }
    return 0;
}
