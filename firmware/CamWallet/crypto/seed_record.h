#ifndef CAMWALLET_SEED_RECORD_H
#define CAMWALLET_SEED_RECORD_H
#include <stdint.h>
#define SEED_RECORD_SIZE 256u
/* 0 erased, 1 valid, -1 damaged/unknown. Output is cleared on failure. */
int seed_record_read(const uint8_t record[SEED_RECORD_SIZE], uint8_t seed[64]);
void seed_record_make(const uint8_t seed[64], uint8_t record[SEED_RECORD_SIZE]);
#endif
