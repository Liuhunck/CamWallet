#ifndef CAMWALLET_SEED_STORE_H
#define CAMWALLET_SEED_STORE_H
#include <stdbool.h>
#include <stdint.h>
int seed_store_load(uint8_t seed[64]);
bool seed_store_save(const uint8_t seed[64]);
#endif
