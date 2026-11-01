#include "seed_store.h"
#include "seed_record.h"
#include "memzero.h"
#include "hardware/flash.h"
#include "hardware/sync.h"
#include "hardware/regs/addressmap.h"
#include <string.h>
/* Linker limits firmware to [0, 0xff000). One reserved 4 KiB sector.
 * Called only at boot, before camera DMA starts; core1 is never launched.
 * Plaintext testnet seed: integrity checksum is NOT encryption. */
#define SEED_OFFSET 0xff000u
_Static_assert(FLASH_PAGE_SIZE == SEED_RECORD_SIZE, "Account record must fit one flash page");
_Static_assert(SEED_OFFSET % FLASH_SECTOR_SIZE == 0, "Account sector must be aligned");
_Static_assert(SEED_OFFSET + FLASH_SECTOR_SIZE <= PICO_FLASH_SIZE_BYTES,
               "SDK flash capacity must include the account sector; limit the linker separately");
static const uint8_t *stored(void) { return (const uint8_t *)(XIP_BASE + SEED_OFFSET); }
int seed_store_load(uint8_t seed[64]) { return seed_record_read(stored(), seed); }
bool seed_store_save(const uint8_t seed[64])
{
    /* Never erase or overwrite an existing or damaged account. */
    for (unsigned i = 0; i < FLASH_SECTOR_SIZE; ++i) if (stored()[i] != 0xff) return false;
    uint8_t page[FLASH_PAGE_SIZE], check[64];
    seed_record_make(seed, page);
    uint32_t interrupts = save_and_disable_interrupts();
    flash_range_program(SEED_OFFSET, page, sizeof(page));
    restore_interrupts(interrupts);
    bool ok = seed_store_load(check) == 1 && !memcmp(seed, check, 64);
    memzero(page, sizeof(page)); memzero(check, sizeof(check)); return ok;
}
