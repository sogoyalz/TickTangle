cmake_minimum_required(VERSION 3.21)
project(TickTangle LANGUAGES CXX)

set(CMAKE_CXX_EXTENSIONS OFF)

find_package(ZLIB REQUIRED)
find_package(Threads REQUIRED)

option(TICKTANGLE_FUZZ "Build the decoder fuzz smoke test with Clang sanitizers" OFF)
if(TICKTANGLE_FUZZ)
    if(NOT CMAKE_CXX_COMPILER_ID MATCHES "Clang")
        message(FATAL_ERROR "TICKTANGLE_FUZZ requires Clang with libFuzzer")
    endif()
    add_compile_options(-fsanitize=fuzzer-no-link,address,undefined -fno-sanitize-recover=all)
    add_link_options(-fsanitize=address,undefined)
endif()

add_library(ticktangle_decoder
    src/decoder/framing.cpp
    src/decoder/gzip_archive.cpp
    src/decoder/itch_header.cpp
    src/decoder/itch_message.cpp
    src/decoder/order_delta.cpp
    src/decoder/session_inventory.cpp
    src/decoder/session_registry.cpp
)
target_include_directories(ticktangle_decoder PUBLIC include)
target_compile_features(ticktangle_decoder PUBLIC cxx_std_20)
target_link_libraries(ticktangle_decoder PRIVATE ZLIB::ZLIB)

add_library(ticktangle_order_book
    src/orderbook/archive_quote_lifetimes.cpp
    src/orderbook/order_book.cpp
    src/orderbook/quote_lifetimes.cpp
)
target_link_libraries(ticktangle_order_book PUBLIC ticktangle_decoder)

add_library(ticktangle_simulation
    src/simulation/fifo_replay.cpp
    src/simulation/lifetime_scores.cpp
)
target_link_libraries(ticktangle_simulation PUBLIC ticktangle_order_book)

add_library(ticktangle_attribution src/attribution/busy_period.cpp)
target_link_libraries(ticktangle_attribution PUBLIC ticktangle_simulation)

add_library(ticktangle_native_replay
    src/replay/clock_probe.cpp
    src/replay/native_replay_window.cpp
    src/replay/paced_replay.cpp
)
target_link_libraries(ticktangle_native_replay PUBLIC ticktangle_order_book PRIVATE Threads::Threads)

add_executable(native_clock_probe apps/native_clock_probe.cpp)
target_link_libraries(native_clock_probe PRIVATE ticktangle_native_replay)

add_executable(replay_rows apps/replay_rows.cpp)
target_link_libraries(replay_rows PRIVATE ticktangle_simulation)

add_executable(warsaw_quote_replay apps/warsaw_quote_replay.cpp)
target_link_libraries(warsaw_quote_replay PRIVATE ticktangle_order_book)

add_executable(native_timing benchmarks/native_timing.cpp)
target_link_libraries(native_timing PRIVATE ticktangle_order_book)

add_executable(native_archive_timing benchmarks/native_archive_timing.cpp)
target_link_libraries(native_archive_timing PRIVATE ticktangle_native_replay)

add_executable(native_development_pairs benchmarks/native_development_pairs.cpp)
target_link_libraries(native_development_pairs PRIVATE ticktangle_native_replay)

add_executable(native_probe_matrix benchmarks/native_probe_matrix.cpp)
target_link_libraries(native_probe_matrix PRIVATE ticktangle_native_replay)

add_executable(replay_profile benchmarks/replay_profile.cpp)
target_link_libraries(replay_profile PRIVATE ticktangle_native_replay)

include(CTest)
if(BUILD_TESTING)
    find_package(Python3 REQUIRED COMPONENTS Interpreter)
    add_test(NAME replay.profile COMMAND Python3::Interpreter -B
             "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_replay_profile.py" "$<TARGET_FILE:replay_profile>")
    add_test(NAME remediation.native_matrix COMMAND Python3::Interpreter -B
        "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_native_experiment.py" "$<TARGET_FILE_DIR:native_probe_matrix>")
    add_test(NAME remediation.demo COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/pilot/demo.py")
    add_test(NAME remediation.warsaw COMMAND Python3::Interpreter -B
        "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_three_map.py" "$<TARGET_FILE:warsaw_quote_replay>")
    add_test(NAME pilot.development COMMAND Python3::Interpreter -B
        "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_pilot.py" "$<TARGET_FILE:replay_rows>")
    add_test(NAME remediation.study COMMAND Python3::Interpreter -B
        "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_study.py" "$<TARGET_FILE:replay_rows>")
    add_test(NAME remediation.integrity COMMAND Python3::Interpreter -B
        "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_integrity.py"
        "$<TARGET_FILE:replay_rows>" "$<TARGET_FILE:native_timing>" "$<TARGET_FILE:native_archive_timing>"
        "$<TARGET_FILE:native_clock_probe>" "$<TARGET_FILE:native_development_pairs>")
    add_test(NAME placement.sensitivity
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_placement_sensitivity.py"
                     "$<TARGET_FILE:replay_rows>")
    add_test(NAME placement.baselines
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_placement_baselines.py"
                     "$<TARGET_FILE:replay_rows>")
    add_test(NAME placement.market_baseline_lock
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_market_baseline_lock.py"
                     "$<TARGET_FILE:replay_rows>")
    add_test(NAME placement.warsaw_owner_maps
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_warsaw_owner_maps.py")
    add_test(NAME placement.warsaw_held_out
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_warsaw_held_out.py")
    add_test(NAME orderbook.warsaw_quote_replay
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_warsaw_quote_replay.py"
                     "$<TARGET_FILE:warsaw_quote_replay>")
    add_test(NAME simulation.warsaw_quote_misses
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_warsaw_quote_misses.py"
                     "$<TARGET_FILE:warsaw_quote_replay>")
    add_test(NAME attribution.warsaw_quote_miss_traces
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_warsaw_quote_miss_traces.py"
                     "$<TARGET_FILE:warsaw_quote_replay>")
    add_test(NAME simulation.deterministic_receipt
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_replay_receipt.py"
                     "$<TARGET_FILE:replay_rows>")
    add_executable(profiler_examples_test tests/unit/profiler_examples_test.cpp)
    target_link_libraries(profiler_examples_test PRIVATE ticktangle_attribution)
    add_test(NAME attribution.profiler_examples COMMAND profiler_examples_test)
    add_executable(busy_period_test tests/unit/busy_period_test.cpp)
    target_link_libraries(busy_period_test PRIVATE ticktangle_attribution)
    add_test(NAME attribution.busy_period COMMAND busy_period_test)
    add_executable(fifo_replay_test tests/unit/fifo_replay_test.cpp)
    target_link_libraries(fifo_replay_test PRIVATE ticktangle_simulation)
    add_test(NAME simulation.fifo_replay COMMAND fifo_replay_test)
    add_test(NAME calibration.synthetic
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_native_timing.py"
                     "$<TARGET_FILE:native_timing>")
    add_test(NAME calibration.order
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_calibration_order.py"
                     "$<TARGET_FILE:native_timing>")
    add_test(NAME calibration.archive
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_archive_timing.py"
                     "$<TARGET_FILE:native_archive_timing>")
    add_test(NAME calibration.source_blocks
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_archive_blocks.py"
                     "$<TARGET_FILE:native_archive_timing>")
    add_test(NAME replay.clock_probe COMMAND native_clock_probe)
    add_executable(spsc_ring_test tests/unit/spsc_ring_test.cpp)
    target_link_libraries(spsc_ring_test PRIVATE ticktangle_native_replay Threads::Threads)
    add_test(NAME replay.spsc_ring COMMAND spsc_ring_test)
    set_tests_properties(replay.spsc_ring PROPERTIES TIMEOUT 60)
    add_executable(paced_replay_test tests/unit/paced_replay_test.cpp)
    target_link_libraries(paced_replay_test PRIVATE ticktangle_native_replay)
    add_test(NAME replay.paced_dispatch COMMAND paced_replay_test)
    set_tests_properties(replay.paced_dispatch PROPERTIES TIMEOUT 60)
    add_executable(archive_quote_lifetimes_test tests/integration/archive_quote_lifetimes_test.cpp)
    target_link_libraries(archive_quote_lifetimes_test PRIVATE ticktangle_simulation ticktangle_native_replay ZLIB::ZLIB)
    add_test(NAME orderbook.archive_quote_lifetimes COMMAND archive_quote_lifetimes_test)

    add_executable(quote_lifetimes_test tests/unit/quote_lifetimes_test.cpp)
    target_link_libraries(quote_lifetimes_test PRIVATE ticktangle_order_book)
    add_test(NAME orderbook.quote_lifetimes COMMAND quote_lifetimes_test)

    add_executable(order_book_trace tests/integration/order_book_trace.cpp)
    target_link_libraries(order_book_trace PRIVATE ticktangle_order_book)
    add_test(NAME orderbook.prefix_oracle
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_prefix_oracle.py"
                     "$<TARGET_FILE:order_book_trace>")
    set_tests_properties(orderbook.prefix_oracle PROPERTIES TIMEOUT 180)
    add_test(NAME orderbook.archive_oracle
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/check_archive_oracle.py"
                     "$<TARGET_FILE:replay_rows>")
    set_tests_properties(orderbook.archive_oracle PROPERTIES TIMEOUT 180)
    add_test(NAME orderbook.reference
             COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/compare_order_book.py"
                     "$<TARGET_FILE:order_book_trace>")

    add_executable(framing_test tests/unit/framing_test.cpp)
    target_link_libraries(framing_test PRIVATE ticktangle_decoder)
    add_test(NAME decoder.framing COMMAND framing_test)

    add_executable(itch_header_test tests/unit/itch_header_test.cpp)
    target_link_libraries(itch_header_test PRIVATE ticktangle_decoder)
    add_test(NAME decoder.itch_header COMMAND itch_header_test)

    add_executable(session_registry_test tests/unit/session_registry_test.cpp)
    target_link_libraries(session_registry_test PRIVATE ticktangle_decoder)
    add_test(NAME decoder.session_registry COMMAND session_registry_test)
    add_executable(order_delta_test tests/unit/order_delta_test.cpp)
    target_link_libraries(order_delta_test PRIVATE ticktangle_decoder)
    add_test(NAME decoder.order_delta COMMAND order_delta_test)
    add_executable(gzip_archive_test tests/unit/gzip_archive_test.cpp)
    target_link_libraries(gzip_archive_test PRIVATE ticktangle_decoder ZLIB::ZLIB)
    add_test(NAME decoder.gzip_archive COMMAND gzip_archive_test)
endif()

if(TICKTANGLE_FUZZ)
    add_executable(archive_fuzz tests/fuzz/archive_fuzz.cpp)
    target_link_libraries(archive_fuzz PRIVATE ticktangle_order_book)
    target_link_options(archive_fuzz PRIVATE -fsanitize=fuzzer)
    add_executable(session_fuzz tests/fuzz/session_fuzz.cpp)
    target_link_libraries(session_fuzz PRIVATE ticktangle_decoder)
    target_link_options(session_fuzz PRIVATE -fsanitize=fuzzer)
    if(BUILD_TESTING)
        set(fuzz_seeds "${CMAKE_CURRENT_BINARY_DIR}/fuzz-seeds")
        set(fuzz_corpus "${CMAKE_CURRENT_BINARY_DIR}/fuzz-corpus")
        file(MAKE_DIRECTORY "${fuzz_corpus}")
        add_test(NAME decoder.fuzz_seeds
                 COMMAND Python3::Interpreter -B "${CMAKE_CURRENT_SOURCE_DIR}/tests/fuzz/make_seeds.py"
                         "${fuzz_seeds}")
        set_tests_properties(decoder.fuzz_seeds PROPERTIES FIXTURES_SETUP decoder_fuzz_corpus)
        set(archive_corpus "${CMAKE_CURRENT_BINARY_DIR}/archive-corpus")
        file(MAKE_DIRECTORY "${archive_corpus}")
        add_test(NAME orderbook.fuzz_smoke
                 COMMAND archive_fuzz -seed=1729 -runs=5000 -max_len=8192 -timeout=5 -rss_limit_mb=1024
                         "${archive_corpus}" "${fuzz_seeds}")
        set_tests_properties(orderbook.fuzz_smoke PROPERTIES
                             FIXTURES_REQUIRED decoder_fuzz_corpus TIMEOUT 90)
        add_test(NAME decoder.fuzz_smoke
                 COMMAND session_fuzz -seed=1 -runs=5000 -max_len=4096 -timeout=5 -rss_limit_mb=1024
                         "${fuzz_corpus}" "${fuzz_seeds}")
        set_tests_properties(decoder.fuzz_smoke PROPERTIES
                             FIXTURES_REQUIRED decoder_fuzz_corpus TIMEOUT 60)
    endif()
endif()
