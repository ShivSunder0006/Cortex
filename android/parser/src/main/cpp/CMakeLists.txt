cmake_minimum_required(VERSION 3.22)
project(cortex_reader CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# The official build of ncnn, compared with the checksum of the release. All builds share one copy.
set(NCNN ncnn-20261020-android)
get_filename_component(NCNN_FOLDER ${CMAKE_CURRENT_LIST_DIR}/../../../.cxx/ncnn ABSOLUTE)
file(MAKE_DIRECTORY ${NCNN_FOLDER})
file(LOCK ${NCNN_FOLDER} DIRECTORY GUARD FILE)
if(NOT EXISTS ${NCNN_FOLDER}/${NCNN}.done)
    file(DOWNLOAD https://github.com/Tencent/ncnn/releases/download/20261020/${NCNN}.zip ${NCNN_FOLDER}/ncnn.zip
            EXPECTED_HASH SHA256=62a9edb493ceb42a5c9cbf2d3a79b3f44bff06c625134ffb64d183dcc42c25fc)
    file(ARCHIVE_EXTRACT INPUT ${NCNN_FOLDER}/ncnn.zip DESTINATION ${NCNN_FOLDER} PATTERNS "*/arm64-v8a/*" "*/x86_64/*")
    file(REMOVE ${NCNN_FOLDER}/ncnn.zip)
    file(TOUCH ${NCNN_FOLDER}/${NCNN}.done)
endif()
file(LOCK ${NCNN_FOLDER} DIRECTORY RELEASE)

set(ncnn_DIR ${NCNN_FOLDER}/${NCNN}/${ANDROID_ABI}/lib/cmake/ncnn)
find_package(ncnn REQUIRED)

add_library(cortex_reader SHARED reader_jni.cpp)
target_compile_options(cortex_reader PRIVATE -Wall -fopenmp -fvisibility=hidden -ffunction-sections)
target_link_libraries(cortex_reader PRIVATE ncnn)
target_link_options(cortex_reader PRIVATE -Wl,--gc-sections -Wl,--exclude-libs,ALL)
