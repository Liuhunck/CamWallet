cmake_minimum_required(VERSION 3.13)
project(camwallet_wallet_tests C)
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

enable_testing()
add_subdirectory(../transport transport-library)
add_subdirectory(../evm evm-library)
add_subdirectory(../crypto crypto-library)
add_executable(wallet_test wallet_test.c)
target_link_libraries(wallet_test PRIVATE camwallet_wallet)
target_compile_options(wallet_test PRIVATE -Wall -Wextra -Werror)
add_test(NAME wallet COMMAND wallet_test)
add_executable(seed_record_test seed_record_test.c ../crypto/seed_record.c)
target_link_libraries(seed_record_test PRIVATE camwallet_wallet)
target_compile_options(seed_record_test PRIVATE -Wall -Wextra -Werror -UNDEBUG)
add_test(NAME seed_record COMMAND seed_record_test)
add_executable(scan_preview_test
    scan_preview_test.c
    ../ui/scan_preview.c
    ../third_party/waveshare/font16.c)
target_include_directories(scan_preview_test PRIVATE
    .. ../third_party/waveshare)
if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(scan_preview_test PRIVATE -Wall -Wextra -Werror)
endif()
add_test(NAME scan_preview COMMAND scan_preview_test)

add_executable(evm_review_test evm_review_test.c
    ../ui/evm_review.c ../ui/evm_review_render.c
    ../drivers/touch_report.c ../third_party/waveshare/font16.c)
target_include_directories(evm_review_test PRIVATE .. ../third_party/waveshare)
target_link_libraries(evm_review_test PRIVATE camwallet_evm)
if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(evm_review_test PRIVATE -Wall -Wextra -Werror)
endif()
add_test(NAME evm_review COMMAND evm_review_test)

add_executable(keystone_ur_test keystone_ur_test.c)
target_link_libraries(keystone_ur_test PRIVATE camwallet_transport)
if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(keystone_ur_test PRIVATE -Wall -Wextra -Werror)
endif()
add_test(NAME keystone_ur COMMAND keystone_ur_test)

# Host-only C/Python bridge for signing, parsing and review validation.
add_executable(wallet_bridge wallet_bridge.c ../ui/evm_review.c)
target_include_directories(wallet_bridge PRIVATE ..)
target_link_libraries(wallet_bridge PRIVATE camwallet_evm camwallet_wallet)
if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(wallet_bridge PRIVATE -Wall -Wextra -Werror)
endif()
