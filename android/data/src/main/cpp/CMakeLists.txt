cmake_minimum_required(VERSION 3.22)
project(cortex_data C)

set(THIRD_PARTY ${CMAKE_CURRENT_LIST_DIR}/../../../../../third_party)

add_library(sqlite_vec SHARED ${THIRD_PARTY}/sqlite-vec/sqlite-vec.c)
target_include_directories(sqlite_vec PRIVATE
        ${THIRD_PARTY}/sqlite-vec
        ${THIRD_PARTY}/sqlite-headers)
if(ANDROID_ABI STREQUAL "arm64-v8a")
    target_compile_definitions(sqlite_vec PRIVATE SQLITE_VEC_ENABLE_NEON)
endif()
# Cortex never loads vectors from files, so leave that code out.
target_compile_definitions(sqlite_vec PRIVATE SQLITE_VEC_OMIT_FS)
target_compile_options(sqlite_vec PRIVATE -O3)
target_link_libraries(sqlite_vec PRIVATE m)
