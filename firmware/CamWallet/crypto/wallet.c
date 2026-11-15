#include "wallet.h"
#include "secp256k1.h"
#include "secp256k1_preallocated.h"
#include "secp256k1_recovery.h"
#include "hmac.h"
#include "sha3.h"
#include "sha2.h"
#include "ripemd160.h"
#include "memzero.h"
#include <string.h>

static _Alignas(16) uint8_t context_memory[1024];
static secp256k1_context *context;
static uint8_t secret[32], address[20], account_public[33], account_chain[32];
static uint32_t fingerprint;
static bool ready;

void wallet_keccak(const uint8_t *data, size_t size, uint8_t out[32]) { keccak_256(data, size, out); }
void wallet_clear(void)
{
    ready = false;
    memzero(secret, sizeof(secret)); memzero(address, sizeof(address));
    memzero(account_public, sizeof(account_public)); memzero(account_chain, sizeof(account_chain));
    fingerprint = 0;
    if (context) secp256k1_context_preallocated_destroy(context);
    context = NULL; memzero(context_memory, sizeof(context_memory));
}
static bool public_bytes(const uint8_t key[32], uint8_t *out, bool compressed)
{
    secp256k1_pubkey pub;
    size_t size = compressed ? 33 : 65;
    bool ok = secp256k1_ec_pubkey_create(context, &pub, key)
        && secp256k1_ec_pubkey_serialize(context, out, &size, &pub,
                  compressed ? SECP256K1_EC_COMPRESSED : SECP256K1_EC_UNCOMPRESSED);
    memzero(&pub, sizeof(pub)); return ok;
}
bool wallet_create(const uint8_t *seed, size_t size, const uint8_t blind[32])
{
    wallet_clear();
    if (!seed || size < 16 || size > 64 || !blind
        || secp256k1_context_preallocated_size(SECP256K1_CONTEXT_NONE) > sizeof(context_memory)) return false;
    context = secp256k1_context_preallocated_create(context_memory, SECP256K1_CONTEXT_NONE);
    uint8_t node[64] = {0}, material[37] = {0}, child[64] = {0}, pub[65] = {0}, hash[32] = {0};
    bool ok = false;
    if (!context || !secp256k1_context_randomize(context, blind)) goto done;
    hmac_sha512((const uint8_t *)"Bitcoin seed", 12, seed, (uint32_t)size, node);
    if (!secp256k1_ec_seckey_verify(context, node) || !public_bytes(node, pub, true)) goto done;
    sha256_Raw(pub, 33, hash); ripemd160(hash, 32, pub);
    fingerprint = ((uint32_t)pub[0] << 24) | ((uint32_t)pub[1] << 16) | ((uint32_t)pub[2] << 8) | pub[3];
    if (!fingerprint) goto done;
    static const uint32_t path[] = {0x8000002c, 0x8000003c, 0x80000000, 0, 0};
    for (unsigned i = 0; i < 5; ++i) {
        if (path[i] & 0x80000000) { material[0] = 0; memcpy(material + 1, node, 32); }
        else if (!public_bytes(node, material, true)) goto done;
        for (unsigned j = 0; j < 4; ++j) material[33 + j] = (uint8_t)(path[i] >> (24 - 8*j));
        hmac_sha512(node + 32, 32, material, sizeof(material), child);
        /* For the fixed path, an invalid child aborts instead of silently
         * changing the index and signing with a different derivation path. */
        if (!secp256k1_ec_seckey_tweak_add(context, node, child)) goto done;
        memcpy(node + 32, child + 32, 32);
        if (i == 2) {
            if (!public_bytes(node, account_public, true)) goto done;
            memcpy(account_chain, node + 32, sizeof(account_chain));
        }
    }
    if (!public_bytes(node, pub, false)) goto done;
    wallet_keccak(pub + 1, 64, hash);
    memcpy(secret, node, 32); memcpy(address, hash + 12, 20); ready = true; ok = true;
done:
    memzero(node, sizeof(node)); memzero(material, sizeof(material)); memzero(child, sizeof(child));
    memzero(pub, sizeof(pub)); memzero(hash, sizeof(hash));
    if (!ok) wallet_clear();
    return ok;
}
bool wallet_address(uint8_t out[20])
{
    if (!ready || !out) return false;
    memcpy(out, address, 20); return true;
}

typedef struct { uint8_t *p; size_t left; } writer_t;
static bool write_bytes(writer_t *w, const void *data, size_t size)
{
    if (size > w->left) return false;
    memcpy(w->p, data, size); w->p += size; w->left -= size; return true;
}
static bool write_byte(writer_t *w, uint8_t value) { return write_bytes(w, &value, 1); }
static bool write_u32(writer_t *w, uint32_t value)
{
    const uint8_t bytes[] = {0x1a, (uint8_t)(value >> 24), (uint8_t)(value >> 16),
                             (uint8_t)(value >> 8), (uint8_t)value};
    return write_bytes(w, bytes, sizeof(bytes));
}
size_t wallet_keystone_hdkey(uint8_t *out, size_t capacity)
{
    if (!ready || !out) return 0;
    writer_t w = {out, capacity};
    /* Keystone-compatible BIP44 import model:
     * public m/44'/60'/0', Ethereum mainnet metadata, then change 0 and any index.
     * Version-1 registry tags are required by ur:crypto-hdkey. */
    static const uint8_t before_public[] = {0xa8, 0x03, 0x58, 0x21};
    static const uint8_t before_chain[] = {0x04, 0x58, 0x20};
    static const uint8_t coin_info[] = {0x05, 0xd9, 0x01, 0x31, 0xa2,
                                        0x01, 0x18, 0x3c, 0x02, 0x00};
    static const uint8_t origin[] = {0x06, 0xd9, 0x01, 0x30, 0xa2, 0x01, 0x86,
                                     0x18, 0x2c, 0xf5, 0x18, 0x3c, 0xf5, 0x00, 0xf5, 0x02};
    static const uint8_t children[] = {0x07, 0xd9, 0x01, 0x30, 0xa2, 0x01, 0x84,
                                       0x00, 0xf4, 0x80, 0xf4, 0x02};
    static const uint8_t name_note[] = {
        0x09, 0x68, 'K','e','y','s','t','o','n','e',
        0x0a, 0x70, 'a','c','c','o','u','n','t','.','s','t','a','n','d','a','r','d'};
    if (!write_bytes(&w, before_public, sizeof(before_public))
        || !write_bytes(&w, account_public, sizeof(account_public))
        || !write_bytes(&w, before_chain, sizeof(before_chain))
        || !write_bytes(&w, account_chain, sizeof(account_chain))
        || !write_bytes(&w, coin_info, sizeof(coin_info))
        || !write_bytes(&w, origin, sizeof(origin)) || !write_u32(&w, fingerprint)
        || !write_bytes(&w, children, sizeof(children)) || !write_u32(&w, fingerprint)
        || !write_byte(&w, 0x08) || !write_u32(&w, fingerprint)
        || !write_bytes(&w, name_note, sizeof(name_note))) return 0;
    return capacity - w.left;
}
const char *wallet_check(const evm_request_t *r)
{
    if (!ready || !r) return "NO ACCOUNT";
    if (!evm_chain_name(r->chain_id)) return "CHAIN UNSUPPORTED";
    if (!r->has_address && !r->has_fingerprint) return "ACCOUNT ID MISSING";
    if (r->has_fingerprint && r->fingerprint != fingerprint) return "FINGERPRINT MISMATCH";
    /* EIP-4527 makes the request address optional. MetaMask omits it for
     * transaction signing and identifies the account with the already
     * validated m/44'/60'/0'/0/0 path plus the master fingerprint. In that
     * case the only account held by this firmware is the intended default.
     * At least one account identifier is mandatory; a request that omits both
     * the address and fingerprint is ambiguous and must never be signed.
     * If a coordinator does include an address, keep the
     * stronger consistency check instead of ignoring it. */
    if (r->has_address && memcmp(r->address, address, 20)) return "SENDER MISMATCH";
    return NULL;
}
size_t wallet_sign(const uint8_t *data, size_t size, bool approved, uint8_t *out, size_t capacity)
{
    evm_request_t request;
    if (!approved || !out || capacity < WALLET_SIGNATURE_CBOR_SIZE
        || evm_parse_request(data, size, &request) || wallet_check(&request)) return 0;
    uint8_t hash[32], signature[65] = {0}, result[WALLET_SIGNATURE_CBOR_SIZE];
    secp256k1_ecdsa_recoverable_signature recoverable;
    secp256k1_ecdsa_signature normal;
    secp256k1_pubkey pub;
    int recovery = -1;
    size_t written = 0;
    wallet_keccak(request.sign_data, request.sign_size, hash);
    if (!secp256k1_ecdsa_sign_recoverable(context, &recoverable, hash, secret, NULL, NULL)
        || !secp256k1_ecdsa_recoverable_signature_serialize_compact(context, signature, &recovery, &recoverable)
        || recovery < 0 || recovery > 1
        || !secp256k1_ecdsa_recoverable_signature_convert(context, &normal, &recoverable)
        || !secp256k1_ec_pubkey_create(context, &pub, secret)
        || !secp256k1_ecdsa_verify(context, &normal, hash, &pub)) goto done;
    signature[64] = (uint8_t)recovery; /* Type 2 yParity, 0 or 1; low-S from libsecp. */
    const uint8_t prefix[] = {0xa2, 1, 0xd8, 37, 0x50};
    memcpy(result, prefix, 5); memcpy(result + 5, request.request_id, 16);
    result[21] = 2; result[22] = 0x58; result[23] = 65;
    memcpy(result + 24, signature, 65);
    memcpy(out, result, sizeof(result)); written = sizeof(result);
done:
    memzero(hash, sizeof(hash)); memzero(signature, sizeof(signature)); memzero(result, sizeof(result));
    memzero(&recoverable, sizeof(recoverable)); memzero(&normal, sizeof(normal)); memzero(&pub, sizeof(pub));
    return written;
}
