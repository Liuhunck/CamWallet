#include "seed_record.h"
#include "wallet.h"
#include "memzero.h"
#include <string.h>
static const uint8_t magic[8] = {'C','W','S','E','E','D',1,64};
void seed_record_make(const uint8_t seed[64], uint8_t record[SEED_RECORD_SIZE])
{
    memset(record, 0xff, SEED_RECORD_SIZE);
    memcpy(record, magic, 8); memcpy(record + 8, seed, 64);
    wallet_keccak(record, 72, record + 72);
}
int seed_record_read(const uint8_t record[SEED_RECORD_SIZE], uint8_t seed[64])
{
    memzero(seed, 64);
    bool blank = true;
    for (unsigned i = 0; i < SEED_RECORD_SIZE; ++i) blank &= record[i] == 0xff;
    if (blank) return 0;
    uint8_t hash[32]; wallet_keccak(record, 72, hash);
    bool valid = !memcmp(record, magic, 8) && !memcmp(record + 72, hash, 32);
    for (unsigned i = 104; i < SEED_RECORD_SIZE; ++i) valid &= record[i] == 0xff;
    memzero(hash, sizeof(hash));
    if (!valid) return -1;
    memcpy(seed, record + 8, 64); return 1;
}
