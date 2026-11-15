#include <assert.h>
#include <string.h>
#include <stdio.h>
#include "wallet.h"

static int contains(const uint8_t *data, size_t size, const char *text)
{
    const size_t length = strlen(text);
    for (size_t i = 0; i + length <= size; ++i)
        if (!memcmp(data + i, text, length)) return 1;
    return 0;
}

int main(void)
{
    uint8_t seed[32], blind[32] = {1}, first[20], second[20], hash[32];
    for (unsigned i = 0; i < sizeof(seed); ++i) seed[i] = (uint8_t)i;
    const uint8_t empty_keccak[] = {
        0xc5,0xd2,0x46,0x01,0x86,0xf7,0x23,0x3c,0x92,0x7e,0x7d,0xb2,0xdc,0xc7,0x03,0xc0,
        0xe5,0x00,0xb6,0x53,0xca,0x82,0x27,0x3b,0x7b,0xfa,0xd8,0x04,0x5d,0x85,0xa4,0x70};
    wallet_keccak((const uint8_t *)"", 0, hash);
    assert(!memcmp(hash, empty_keccak, 32)); /* Keccak, NOT SHA3-256. */
    assert(wallet_create(seed, sizeof(seed), blind)); assert(wallet_address(first));
    uint8_t hdkey[WALLET_KEYSTONE_HDKEY_CBOR_MAX];
    size_t hdkey_size = wallet_keystone_hdkey(hdkey, sizeof(hdkey));
    const uint8_t expected_public[] = {
        0x03,0xf3,0x05,0x70,0x47,0x4d,0x7d,0xbe,0x3c,0x13,0xaa,0x5c,0x40,0x5b,0xf3,0xf6,
        0xb3,0x93,0x22,0xad,0xc4,0xa2,0xf9,0x00,0x6e,0xa1,0xbd,0xb0,0x77,0xa4,0x3c,0x6b,0x60};
    const uint8_t expected_chain[] = {
        0x17,0x50,0x37,0xd7,0x87,0xbd,0x5b,0x6f,0xa6,0x32,0x38,0x6a,0x77,0x31,0x44,0x18,
        0xcf,0x70,0x3a,0xa7,0x63,0x85,0xc6,0xb2,0xb8,0xcc,0x45,0x7d,0xfe,0x03,0x33,0x2c};
    assert(hdkey_size == 154 && hdkey[0] == 0xa8 && hdkey[1] == 3);
    assert(!memcmp(hdkey + 4, expected_public, sizeof(expected_public)));
    assert(!memcmp(hdkey + 40, expected_chain, sizeof(expected_chain)));
    assert(contains(hdkey, hdkey_size, "Keystone"));
    assert(contains(hdkey, hdkey_size, "account.standard"));
    assert(!wallet_keystone_hdkey(hdkey, hdkey_size - 1));
    evm_request_t request = {.chain_id = 1};
    /* MetaMask omits the optional sender for transaction requests. The fixed
     * derivation path is validated by the parser, so the current account is
     * used; present address/fingerprint metadata must still match. */
    assert(!strcmp(wallet_check(&request), "ACCOUNT ID MISSING"));
    memcpy(request.address, first, sizeof(request.address));
    request.has_address = true;
    assert(wallet_check(&request) == NULL);
    request.address[0] ^= 1;
    assert(!strcmp(wallet_check(&request), "SENDER MISMATCH"));
    request.has_address = false;
    assert(hdkey[97] == 2 && hdkey[98] == 0x1a);
    request.fingerprint = ((uint32_t)hdkey[99] << 24) | ((uint32_t)hdkey[100] << 16)
        | ((uint32_t)hdkey[101] << 8) | hdkey[102];
    request.has_fingerprint = true;
    assert(wallet_check(&request) == NULL);
    request.fingerprint ^= 1;
    assert(!strcmp(wallet_check(&request), "FINGERPRINT MISMATCH"));
    wallet_clear(); assert(!wallet_address(second)); assert(!wallet_keystone_hdkey(hdkey, sizeof(hdkey)));
    assert(wallet_create(seed, sizeof(seed), blind)); assert(wallet_address(second));
    assert(!memcmp(first, second, 20));
    seed[0] ^= 1;
    assert(wallet_create(seed, sizeof(seed), blind)); assert(wallet_address(second));
    assert(memcmp(first, second, 20));
    assert(!wallet_create(seed, 15, blind)); assert(!wallet_address(second));
    assert(!wallet_create(seed, sizeof(seed), NULL)); assert(!wallet_address(second));
    uint8_t output[89]; memset(output, 0xa5, sizeof(output));
    assert(!wallet_sign(NULL, 0, true, output, sizeof(output)));
    assert(!wallet_sign(NULL, 0, false, output, sizeof(output)));
    for (unsigned i = 0; i < sizeof(output); ++i) assert(output[i] == 0xa5);
    wallet_clear(); puts("Keccak vectors, optional sender, account metadata, replacement/clear and signing gate passed");
    return 0;
}
