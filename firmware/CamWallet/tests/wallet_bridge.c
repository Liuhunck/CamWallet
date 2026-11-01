/* Host-only bridge for independent Python/C interoperability tests. */
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "evm_request.h"
#include "ui/evm_review.h"
#include "wallet.h"

static int nibble(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}
static size_t from_hex(const char *hex, uint8_t *out, size_t capacity)
{
    size_t n = strlen(hex);
    if (n % 2 || n / 2 > capacity) return 0;
    for (size_t i = 0; i < n / 2; ++i) {
        int a = nibble(hex[2*i]), b = nibble(hex[2*i+1]);
        if (a < 0 || b < 0) return 0;
        out[i] = (uint8_t)(a * 16 + b);
    }
    return n / 2;
}
int main(int argc, char **argv)
{
    int rc = 2;
    if ((argc == 3 || argc == 5) && !strcmp(argv[1], "wallet")) {
        /* Public test seeds supplied only to this host test binary. */
        uint8_t seed[64], blind[32] = {1}, addr[20];
        size_t n = from_hex(argv[2], seed, sizeof(seed));
        if (!wallet_create(seed, n, blind) || !wallet_address(addr)) goto done;
        char hex[WALLET_SIGNATURE_CBOR_SIZE * 2 + 1]; evm_hex(addr, 20, hex); puts(hex);
        if (argc == 5) {
            uint8_t data[768]; n = from_hex(argv[3], data, sizeof(data));
            n = wallet_sign(data, n, !strcmp(argv[4], "approve"), data, sizeof(data));
            if (!n) goto done;
            evm_hex(data, n, hex); puts(hex);
        }
        rc = 0;
    } else if (argc == 4 && !strcmp(argv[1], "decision")) {
        uint8_t data[768];
        size_t size = from_hex(argv[2], data, sizeof(data));
        evm_decision_t decision = !strcmp(argv[3], "confirm") ? EVM_CONFIRMED :
                                  !strcmp(argv[3], "reject") ? EVM_REJECTED : EVM_PENDING;
        size = evm_decision_response(data, size, decision, data, sizeof(data));
        if (!size) goto done;
        char hex[EVM_DECISION_CBOR_SIZE * 2 + 1];
        evm_hex(data, size, hex); puts(hex); rc = 0;
    } else if (argc == 3 && !strcmp(argv[1], "review")) {
        uint8_t data[768]; evm_request_t request;
        size_t size = from_hex(argv[2], data, sizeof(data));
        if (!size || evm_parse_request(data, size, &request)) goto done;
        for (unsigned page = 0; page < REVIEW_PAGE_COUNT; ++page) {
            char rows[REVIEW_ROWS][REVIEW_COLUMNS + 1];
            evm_review_lines(&request, page, rows);
            for (unsigned row = 0; row < REVIEW_ROWS; ++row) puts(rows[row]);
        }
        rc = 0;
    } else if (argc == 3 && !strcmp(argv[1], "evm")) {
        uint8_t data[768]; evm_request_t request;
        size_t size = from_hex(argv[2], data, sizeof(data));
        if (!size) goto done;
        const char *error = evm_parse_request(data, size, &request);
        if (error) { puts(error); goto done; }
        char uuid[33], to[41], value[79], fee[79];
        evm_hex(request.request_id, 16, uuid); evm_hex(request.to, 20, to);
        evm_uint256_decimal(request.value, value); evm_uint256_decimal(request.max_total_fee, fee);
        printf("{\"request_id\":\"%s\",\"chain_id\":%" PRIu64 ",\"nonce\":%" PRIu64
            ",\"to\":\"%s\",\"value\":\"%s\",\"gas_limit\":%" PRIu32 ",\"max_total_fee\":\"%s\"}\n",
            uuid, request.chain_id, request.nonce, to, value, request.gas_limit, fee);
        rc = 0;
    }
done:
    wallet_clear();
    return rc;
}
