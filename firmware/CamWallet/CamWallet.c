#include <stdio.h>
#include <inttypes.h>
#include <string.h>
#include "pico/stdlib.h"
#include "pico/rand.h"

#include "drivers/camera.h"
#include "drivers/lcd.h"
#include "drivers/touch.h"
#include "qr.h"
#include "ui/scan_preview.h"
#include "ur_transport.h"
#include "cur_memory.h"
#include "evm_request.h"
#include "ui/evm_review.h"
#include "wallet.h"
#include "crypto/seed_store.h"
#include "memzero.h"

#define UR_FRAME_MS 1000u

_Static_assert(CAMERA_WIDTH == LCD_WIDTH && CAMERA_HEIGHT == LCD_HEIGHT,
               "Preview dimensions must match the LCD");

/* DMA32 requires word alignment. Capture and display always own different
 * buffers; no pixel copy or dynamic allocation is needed.
 */
static _Alignas(4) uint8_t camera_frames[2][CAMERA_FRAME_BYTES];
static qr_payload_t received_payload;
static qr_symbol_t response_symbol;
static cw_ur_message_t ur_message;
static evm_request_t evm_request;
static bool touch_ready;
static bool signing_account;

/* Same release/debounce gate as transaction review. No active camera DMA. */
static int account_button(void)
{
    evm_review_t gate; evm_review_init(&gate);
    unsigned failures = 0;
    uint8_t fingers = 0; uint16_t x = 0, y = 0;
    while (true) {
        bool valid = touch_read(&fingers, &x, &y);
        if (valid) failures = 0;
        else if (++failures >= 10) return -1;
        if (evm_review_touch(&gate, valid, fingers, x, y, time_us_64() / 1000u))
            return gate.decision == EVM_REJECTED ? 0 : 1;
        sleep_ms(20);
    }
}

static void account_progress(const char *stage)
{
    lcd_fill_rect(0, 100, LCD_WIDTH, 60, LCD_BLACK);
    lcd_draw_text(10, 100, stage, 1, LCD_WHITE, LCD_BLACK);
    printf("[Wallet] stage=%s time_ms=%llu\n", stage,
           (unsigned long long)(time_us_64() / 1000u));
    /* Give USB a chance to flush before a synchronous operation / flash write. */
    stdio_flush();
}

static bool show_keystone_account_qr(uint8_t *frame)
{
    const size_t size = wallet_keystone_hdkey(ur_message.cbor, sizeof(ur_message.cbor));
    if (!size || !cw_ur_tx_begin("crypto-hdkey", ur_message.cbor, size)) return false;
    printf("[Wallet] Keystone sync: type=crypto-hdkey cbor=%u parts=%u path=m/44'/60'/0'/0/*\n",
           (unsigned)size, cw_ur_tx_count());
    evm_review_t gate; evm_review_init(&gate);
    unsigned failures = 0, number = 0;
    bool ok = false;
    while (true) {
        const uint64_t start = time_us_64();
        char part[CW_UR_TX_PART_MAX + 1u], label[22];
        if (!cw_ur_tx_next(part) || !qr_encode_ur(part, &response_symbol)
            || !qr_render_rgb565_be(&response_symbol, frame, CAMERA_FRAME_BYTES, LCD_WIDTH, LCD_HEIGHT)) break;
        ++number;
        snprintf(label, sizeof(label), "FRAME %u TAP DONE", number);
        scan_preview_compose(frame, CAMERA_FRAME_BYTES, "KEYSTONE", label);
        lcd_display_rgb565_be(frame, CAMERA_FRAME_BYTES);
        while (time_us_64() - start < UR_FRAME_MS * 1000u) {
            uint8_t fingers = 0; uint16_t x = 0, y = 0;
            bool valid = touch_read(&fingers, &x, &y);
            if (valid) failures = 0;
            else if (++failures >= 10) goto done;
            if (evm_review_touch(&gate, valid, fingers, x, y, time_us_64() / 1000u)) {
                ok = true; goto done;
            }
            sleep_ms(20);
        }
    }
done:
    cw_ur_tx_end();
    return ok;
}

static void setup_test_account(void)
{
    if (!touch_ready) return;
    uint8_t seed[64], blind[32], account[20];
    int stored = seed_store_load(seed);
    lcd_clear(LCD_BLACK);
    if (stored < 0) {
        lcd_draw_text(10, 80, "ACCOUNT DATA ERROR", 1, LCD_RED, LCD_BLACK);
        lcd_draw_text(10, 112, "ACCOUNT NOT REPLACED", 1, LCD_WHITE, LCD_BLACK);
        return;
    }
    if (!stored) {
    lcd_draw_text(10, 20, "CAMWALLET ACCOUNT", 1, LCD_WHITE, LCD_BLACK);
    lcd_draw_text(10, 80, "CREATE NEW ACCOUNT", 1, LCD_WHITE, LCD_BLACK);
    lcd_draw_text(10, 112, "SAVE ON DEVICE", 1, LCD_WHITE, LCD_BLACK);
    lcd_draw_text(10, 144, "FLASH: UNENCRYPTED", 1, LCD_RED, LCD_BLACK);
    lcd_fill_rect(4, 270, 108, 46, 0x39e7);
    lcd_draw_text(8, 285, "WAIT", 1, LCD_WHITE, 0x39e7);
    lcd_fill_rect(128, 270, 108, 46, 0x0320);
    lcd_draw_text(149, 285, "CREATE", 1, LCD_WHITE, 0x0320);
    int choice;
    do { choice = account_button(); } while (choice == 0);
    if (choice < 0) return;
    lcd_clear(LCD_BLACK);
    account_progress("1/4 RANDOM SEED");
    /* SDK 2.3.1 mixes RP2350 TRNG into its PRNG. This prototype is restricted
     * to known EVM networks; production entropy qualification is future work. */
    for (unsigned i = 0; i < sizeof(seed); i += 8) {
        uint64_t random = get_rand_64(); memcpy(seed + i, &random, 8);
    }
    }
    account_progress("2/4 RANDOM BLINDING");
    for (unsigned i = 0; i < sizeof(blind); i += 8) {
        uint64_t random = get_rand_64(); memcpy(blind + i, &random, 8);
    }
    account_progress("3/4 DERIVE ACCOUNT");
    signing_account = wallet_create(seed, sizeof(seed), blind);
    if (signing_account && !stored) {
        account_progress("4/4 SAVE ACCOUNT");
        if (!seed_store_save(seed)) {
            wallet_clear(); signing_account = false;
        }
    }
    memzero(seed, sizeof(seed)); memzero(blind, sizeof(blind));
    if (!signing_account || !wallet_address(account)) {
        lcd_draw_text(10, 150, "CREATE FAILED", 1, LCD_RED, LCD_BLACK);
        printf("[Wallet] create failed; signing disabled\n"); sleep_ms(3000); return;
    }
    account_progress("ACCOUNT READY");
    char text[43] = "0x"; evm_hex(account, sizeof(account), text + 2);
    qr_payload_t address_payload = {.length = 42};
    memcpy(address_payload.bytes, text, 42);
    printf("[Wallet] EVM address=%s path=m/44'/60'/0'/0/0; persistent test account\n", text);
    if (qr_encode_payload(&address_payload, &response_symbol)
        && qr_render_rgb565_be(&response_symbol, camera_frames[0], CAMERA_FRAME_BYTES, LCD_WIDTH, LCD_HEIGHT)) {
        scan_preview_compose(camera_frames[0], CAMERA_FRAME_BYTES, "EVM ADDRESS", "DONE < KEYSTONE >");
        lcd_display_rgb565_be(camera_frames[0], CAMERA_FRAME_BYTES);
        const int choice = account_button();
        if (choice < 0 || (choice > 0 && !show_keystone_account_qr(camera_frames[0]))) {
            wallet_clear(); signing_account = false;
        }
    } else { wallet_clear(); signing_account = false; }
}

static void show_camera_error(const char *reason)
{
    lcd_clear(LCD_BLACK);
    lcd_draw_text(10, 32, "CAMERA ERROR", 1, LCD_RED, LCD_BLACK);
    lcd_draw_text(10, 80, reason, 1, LCD_WHITE, LCD_BLACK);
    lcd_draw_text(10, 128, "SEE USB LOG", 1, LCD_WHITE, LCD_BLACK);
    lcd_draw_text(10, 160, "POWER OFF BEFORE", 1, LCD_WHITE, LCD_BLACK);
    lcd_draw_text(10, 184, "CHECKING THE CABLE", 1, LCD_WHITE, LCD_BLACK);
}

static const char *scan_hint(qr_scan_status_t status)
{
    switch (status) {
    case QR_SCAN_NONE: return "NO QR FOUND";
    case QR_SCAN_DECODE_FAILED: return "QR DECODE FAILED";
    case QR_SCAN_OK: return "QR DECODED";
    case QR_SCAN_TOO_LONG: return "QR OVER 512 BYTES";
    case QR_SCAN_UNSUPPORTED: return "QR MODE UNSUPPORTED";
    case QR_SCAN_EMPTY: return "QR IS EMPTY";
    case QR_SCAN_BAD_FRAME: return "QR FRAME ERROR";
    default: return "SCAN QR";
    }
}

static void log_scan_info(qr_scan_status_t status, const qr_scan_info_t *info)
{
    printf("[QR] scan: diag=2 candidates=%u decoded=%u gray=%u..%u status=\"%s\" error=\"%s\" mirrored=\"%s\"\n",
           info->candidates, info->decoded, (unsigned)info->gray_min,
           (unsigned)info->gray_max, scan_hint(status),
           info->decode_error != NULL ? info->decode_error : "none",
           info->mirrored_error != NULL ? info->mirrored_error : "none");
}

static const char *prepare_ur_response(bool *evm)
{
    *evm = false;
    if (!signing_account) return "CREATE ACCOUNT FIRST";
    if (strcmp(ur_message.type, "eth-sign-request") != 0) return "UR TYPE UNSUPPORTED";
    const char *error = evm_parse_request(ur_message.cbor, ur_message.length, &evm_request);
    if (error) return error;
    if (signing_account) {
        error = wallet_check(&evm_request);
        if (error) return error;
        evm_request.signing = true;
    }
    /* Preserve the exact request until the user's decision binds its digest. */
    *evm = true;
    return NULL;
}

static evm_decision_t show_evm_review(uint8_t *frame)
{
    char uuid[33], address[41], value[79], fee[79];
    evm_hex(evm_request.request_id, 16, uuid);
    evm_hex(evm_request.to, 20, address);
    evm_uint256_decimal(evm_request.value, value);
    evm_uint256_decimal(evm_request.max_total_fee, fee);
    printf("[EVM] %s request_id=%s chain_id=%" PRIu64 " nonce=%" PRIu64 "\n",
           evm_request.signing ? "REVIEW TO SIGN" : "REVIEW ONLY", uuid, evm_request.chain_id, evm_request.nonce);
    printf("[EVM] recipient=0x%s amount_base_units=%s gas_limit=%" PRIu32 "\n", address, value, evm_request.gas_limit);
    printf("[EVM] max_fee_per_gas=%" PRIu64 " priority_fee_per_gas=%" PRIu64 " max_total_fee_wei=%s\n",
           evm_request.max_fee_per_gas, evm_request.priority_fee_per_gas, fee);
    printf("[EVM] path=m/44'/60'/0'/0/0; sender=%s\n", evm_request.signing ? "VERIFIED" : "UNVERIFIED / NO KEY");
    if (!touch_ready) goto touch_error;
    evm_review_t review;
    evm_review_init(&review);
    unsigned errors = 0;
    uint8_t fingers = 0, last_fingers = 0;
    uint16_t x = 0, y = 0;
    if (!evm_review_render(frame, CAMERA_FRAME_BYTES, &evm_request, &review)) return EVM_PENDING;
    lcd_display_rgb565_be(frame, CAMERA_FRAME_BYTES);
    printf("[EVM] review page=1/5; waiting for manual touch; no automatic response\n");
    while (review.decision == EVM_PENDING) {
        bool valid = touch_read(&fingers, &x, &y);
        if (valid) {
            errors = 0;
            if (fingers && !last_fingers) printf("[Touch] down x=%u y=%u page=%u\n", x, y, review.page + 1);
            last_fingers = fingers;
        } else if (++errors >= 10) goto touch_error;
        if (evm_review_touch(&review, valid, fingers, x, y, time_us_64() / 1000u)) {
            if (review.decision == EVM_PENDING) {
                evm_review_render(frame, CAMERA_FRAME_BYTES, &evm_request, &review);
                lcd_display_rgb565_be(frame, CAMERA_FRAME_BYTES);
                printf("[EVM] review page=%u/5\n", review.page + 1);
            }
        }
        sleep_ms(20);
    }
    printf("[EVM] decision=%s request_id=%s; signature not generated yet\n",
           review.decision == EVM_CONFIRMED ? "CONFIRMED" : "REJECTED", uuid);
    return review.decision;
touch_error:
    printf("[Touch] unavailable/read error; review ABORTED; no receipt; RESET to retry\n");
    lcd_clear(LCD_BLACK);
    lcd_draw_text(10, 70, "TOUCH ERROR", 1, LCD_RED, LCD_BLACK);
    lcd_draw_text(10, 110, "NO RESPONSE SENT", 1, LCD_WHITE, LCD_BLACK);
    lcd_draw_text(10, 150, "RESET TO RETRY", 1, LCD_WHITE, LCD_BLACK);
    sleep_ms(5000);
    return EVM_PENDING;
}

static void show_signature_response(uint8_t *frame, bool evm)
{
    evm_decision_t decision = EVM_PENDING;
    bool signed_response = false;
    if (evm) {
        decision = show_evm_review(frame);
        if (decision == EVM_PENDING) return;
        signed_response = evm_request.signing && decision == EVM_CONFIRMED;
        size_t size = signed_response ? wallet_sign(ur_message.cbor, ur_message.length, true,
            ur_message.cbor, sizeof(ur_message.cbor)) : evm_decision_response(
            ur_message.cbor, ur_message.length, decision, ur_message.cbor, sizeof(ur_message.cbor));
        if (!size) { printf("[EVM] receipt encoding failed\n"); return; }
        ur_message.length = size;
        strcpy(ur_message.type, signed_response ? "eth-signature" : "bytes");
    }
    if (!cw_ur_tx_begin(ur_message.type, ur_message.cbor, ur_message.length)) {
        printf("[UR] response allocation failed\n");
        return;
    }
    printf("[UR] response ready: type=%s cbor=%u parts=%u interval=%ums hold=until-DONE; %s\n",
           ur_message.type, (unsigned)ur_message.length, cw_ur_tx_count(), UR_FRAME_MS,
           signed_response ? "SIGNED / NOT BROADCAST" : "NOT A SIGNATURE");
    evm_review_t done_gate; evm_review_init(&done_gate);
    unsigned number = 0, touch_failures = 0;
    while (true) {
        const uint64_t start = time_us_64();
        char part[CW_UR_TX_PART_MAX + 1u];
        if (!cw_ur_tx_next(part) || !qr_encode_ur(part, &response_symbol)
            || !qr_render_rgb565_be(&response_symbol, frame, CAMERA_FRAME_BYTES, LCD_WIDTH, LCD_HEIGHT)) {
            printf("[UR] response encode/render failed\n");
            break;
        }
        ++number;
        scan_preview_compose(frame, CAMERA_FRAME_BYTES, signed_response ? "SIGNED / EVM" : evm ?
            (decision == EVM_CONFIRMED ? "CONFIRMED / NO SIGN" : "REJECTED / NO SIGN") : "SIGN REQUEST",
            "TAP DONE TO CLOSE");
        lcd_display_rgb565_be(frame, CAMERA_FRAME_BYTES);
        if (number % 12u == 1u) printf("[UR] response frame=%u arena_peak=%u/%u\n", number,
            (unsigned)cw_ur_memory_peak(), CW_UR_ARENA_BYTES);
        while (time_us_64() - start < UR_FRAME_MS * 1000u) {
            uint8_t fingers = 0; uint16_t x = 0, y = 0;
            const bool valid = touch_read(&fingers, &x, &y);
            if (valid) touch_failures = 0;
            else if (++touch_failures >= 10) {
                printf("[Touch] response DONE unavailable; closing response\n");
                goto response_done;
            }
            if (evm_review_touch(&done_gate, valid, fingers, x, y,
                                 time_us_64() / 1000u)) goto response_done;
            sleep_ms(20);
        }
    }
response_done:
    cw_ur_tx_end();
    printf("[UR] resuming scanner; arena_used=%u\n", (unsigned)cw_ur_memory_used());
}

int main(void)
{
    stdio_init_all();
    lcd_init();
    printf("[CamWallet] EVM SIGNER V3 / FLASH ACCOUNT\n");
    touch_ready = touch_init();
    setup_test_account();
    if (!signing_account) {
        printf("[Wallet] no usable account; stopped\n");
        while (true) sleep_ms(1000);
    }
    printf("[UR] cUR ready: rx_part=%u tx_part=%u message=%u fragments=%u arena=%u timeout=%ums\n",
           CW_UR_RX_PART_MAX, CW_UR_TX_PART_MAX, CW_UR_MESSAGE_MAX,
           CW_UR_SEQUENCE_MAX, CW_UR_ARENA_BYTES, CW_UR_TIMEOUT_MS);
    printf("[LCD] preview: composed status bars, one frame transfer\n");
    lcd_draw_text(21, 32, "CamWallet", 2, LCD_WHITE, LCD_BLACK);
    lcd_draw_text(21, 96, "STARTING CAMERA", 1, LCD_WHITE, LCD_BLACK);

    if (!qr_scanner_init(CAMERA_WIDTH, CAMERA_HEIGHT)) {
        lcd_clear(LCD_BLACK);
        lcd_draw_text(10, 80, "QR MEMORY ERROR", 1, LCD_RED, LCD_BLACK);
        while (true) {
            printf("[QR] scanner allocation failed; check RAM and stack reservation\n");
            sleep_ms(1000);
        }
    }
    printf("[QR] scanner ready: %ux%u gray8, max_payload=%u, response=until-DONE\n",
           CAMERA_WIDTH, CAMERA_HEIGHT, QR_SCAN_PAYLOAD_MAX_BYTES);

    uint16_t chip_id = 0;
    if (!camera_init(&chip_id)) {
        show_camera_error(camera_last_error());
        while (true) {
            printf("[Camera] init failed: %s; chip_id=0x%04x; check cable with power off, then reset\n",
                   camera_last_error(), chip_id);
            sleep_ms(1000);
        }
    }

    uint32_t frame_count = 0;
    uint32_t window_frames = 0;
    uint64_t last_report = time_us_64();
    bool showing_error = false;
    bool capture_running = false;
    uint capture_index = 0;
    const char *hint = "SCAN QR";
    uint64_t hint_until = 0;
    uint64_t next_rejection_log = 0;
    while (true) {
        /* Start on the first iteration, or retry after an aborted capture. */
        if (!capture_running) {
            if (!camera_capture_start(camera_frames[capture_index], CAMERA_FRAME_BYTES)) {
                printf("[Camera] start failed: %s\n", camera_last_error());
                show_camera_error(camera_last_error());
                showing_error = true;
                sleep_ms(250);
                continue;
            }
            capture_running = true;
        }

        const uint64_t wait_start = time_us_64();
        uint32_t capture_us;
        if (!camera_capture_wait(2000, &capture_us)) {
            capture_running = false;
            if (!showing_error) {
                show_camera_error(camera_last_error());
                showing_error = true;
            }
            sleep_ms(250);
            continue;
        }
        capture_running = false;
        const uint32_t wait_us = (uint32_t)(time_us_64() - wait_start);
        const uint display_index = capture_index;
        capture_index ^= 1u;

        /* Arm the next frame BEFORE QR decoding and the blocking SPI write.
         * DMA owns only the other buffer; this completed one belongs to the
         * main loop for decoding, status composition, and LCD transmission.
         */
        if (!camera_capture_start(camera_frames[capture_index], CAMERA_FRAME_BYTES)) {
            printf("[Camera] restart failed: %s\n", camera_last_error());
            show_camera_error(camera_last_error());
            showing_error = true;
            sleep_ms(250);
            continue;
        }
        capture_running = true;

        const uint64_t decode_start = time_us_64();
        const qr_scan_status_t scan_status = qr_scan_rgb565_be(
            camera_frames[display_index], CAMERA_FRAME_BYTES, &received_payload);
        const qr_scan_info_t scan_info = qr_last_scan_info();
        const uint32_t decode_us = (uint32_t)(time_us_64() - decode_start);
        if (cw_ur_expire(time_us_64() / 1000u)) {
            printf("[UR] receive timeout; session reset, scan the new request again\n");
            hint = "UR TIMEOUT / RESCAN";
            hint_until = time_us_64() + 2000000u;
        }
        const bool is_ur = scan_status == QR_SCAN_OK
            && cw_ur_is_part(received_payload.bytes, received_payload.length);
        if (is_ur) {
            cw_ur_status_t status = cw_ur_receive(received_payload.bytes, received_payload.length,
                time_us_64() / 1000u, &ur_message);
            hint = cw_ur_status_text(status);
            hint_until = time_us_64() + 2000000u;
            bool evm = false;
            const char *error = NULL;
            if (status == CW_UR_COMPLETE) {
                printf("[UR] complete: type=%s cbor=%u arena_peak=%u/%u\n", ur_message.type,
                    (unsigned)ur_message.length, (unsigned)cw_ur_memory_peak(), CW_UR_ARENA_BYTES);
                error = prepare_ur_response(&evm);
                if (!error) {
                    if (!camera_capture_wait(2000, NULL)) printf("[Camera] drain before UR: %s\n", camera_last_error());
                    capture_running = false;
                    show_signature_response(camera_frames[display_index], evm);
                    hint = "SCAN QR"; hint_until = 0; showing_error = false;
                    window_frames = 0; last_report = time_us_64();
                    continue;
                }
                hint = error;
            }
            if (error || time_us_64() >= next_rejection_log) {
                printf("[UR] %s recovered=%u/%u arena=%u/%u\n", hint, cw_ur_received(), cw_ur_expected(),
                    (unsigned)cw_ur_memory_used(), CW_UR_ARENA_BYTES);
                next_rejection_log = time_us_64() + 1000000u;
            }
        }
        const uint64_t hint_now = time_us_64();
        if (is_ur || cw_ur_active()) {
            /* Do not echo individual UR fragments or interrupt an active UR
             * collection with an unrelated plain-text QR. */
            if (!is_ur && hint_now >= hint_until) hint = "UR RECEIVING";
        } else if (scan_status != QR_SCAN_NONE) {
            hint = scan_status == QR_SCAN_OK ? "SCAN SIGN REQUEST" : scan_hint(scan_status);
            hint_until = hint_now + 2000000u;
            if (hint_now >= next_rejection_log) {
                printf("[QR] rejected: %s; no partial payload returned\n", hint);
                log_scan_info(scan_status, &scan_info);
                next_rejection_log = hint_now + 1000000u;
            }
        } else if (hint_now >= hint_until) {
            hint = "NO QR FOUND";
        }

        const uint64_t lcd_start = time_us_64();
        char scan_label[22];
        snprintf(scan_label, sizeof(scan_label), "FOUND %u READ %u",
                 scan_info.candidates, scan_info.decoded);
        if (cw_ur_active()) snprintf(scan_label, sizeof(scan_label), "UR %u/%u 30s LIMIT",
            cw_ur_received(), cw_ur_expected());
        /* Decode the untouched camera frame first, then compose both bars in
         * RAM. One LCD write avoids showing camera -> blank bar -> text on
         * every frame, with no additional framebuffer allocation.
         */
        scan_preview_compose(camera_frames[display_index], CAMERA_FRAME_BYTES,
                             hint, scan_label);
        lcd_display_rgb565_be(camera_frames[display_index], CAMERA_FRAME_BYTES);
        const uint64_t lcd_end = time_us_64();
        showing_error = false;
        ++frame_count;
        ++window_frames;

        const uint64_t now = lcd_end;
        if (now - last_report >= 1000000u) {
            const unsigned long fps_x10 = (unsigned long)
                ((uint64_t)window_frames * 10000000u / (now - last_report));
            printf("[Camera] id=0x%04x 240x320 RGB565; frames=%lu fps=%lu.%lu capture=%lums wait=%lums lcd=%lums qr=%lums sensor=%lums\n",
                   chip_id, (unsigned long)frame_count, fps_x10 / 10u, fps_x10 % 10u,
                   (unsigned long)(capture_us / 1000u),
                   (unsigned long)(wait_us / 1000u),
                   (unsigned long)((lcd_end - lcd_start) / 1000u),
                   (unsigned long)(decode_us / 1000u),
                   (unsigned long)(camera_sensor_period_us() / 1000u));
            log_scan_info(scan_status, &scan_info);
            last_report = now;
            window_frames = 0;
        }
    }
}
