#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "cur_memory.h"
#include "ur_encoder.h"
#include "ur_transport.h"

int main(void)
{
    uint8_t message[180];
    for (unsigned i = 0; i < sizeof(message); ++i) message[i] = (uint8_t)i;

    /* A short Keystone-compatible request can use one static UR whose
     * Bytewords text is much longer than the decoded CBOR. */
    ur_encoder_t *encoder = ur_encoder_new("eth-sign-request", message, sizeof(message),
                                           sizeof(message), 0, 10);
    assert(encoder != NULL);
    char *allocated = NULL;
    assert(ur_encoder_next_part(encoder, &allocated));
    const size_t length = strlen(allocated);
    assert(length > CW_UR_TX_PART_MAX && length <= CW_UR_RX_PART_MAX);
    char part[CW_UR_RX_PART_MAX + 1u];
    memcpy(part, allocated, length + 1u);
    cw_ur_free(allocated);
    ur_encoder_free(encoder);

    cw_ur_message_t result;
    assert(cw_ur_receive((const uint8_t *)part, length, 1, &result) == CW_UR_COMPLETE);
    assert(!strcmp(result.type, "eth-sign-request"));
    assert(result.length == sizeof(message));
    assert(!memcmp(result.cbor, message, sizeof(message)));

    uint8_t oversized[CW_UR_RX_PART_MAX + 1u];
    memset(oversized, 'a', sizeof(oversized));
    oversized[0] = 'u'; oversized[1] = 'r'; oversized[2] = ':';
    assert(cw_ur_receive(oversized, sizeof(oversized), 2, &result) == CW_UR_REJECTED);
    puts("Keystone-compatible single-frame UR and receive bound passed");
    return 0;
}
