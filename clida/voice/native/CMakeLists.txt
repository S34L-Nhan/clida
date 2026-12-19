# The speech recognition worker of CLIDA's voice input, linked statically against whisper.cpp.
# clida/voice/install.py configures it with WHISPER_SOURCE pointing at a checkout of the pinned tag.
# On a Mac, ggml uses Metal (the GPU) by default; elsewhere it is built for this machine's CPU.

cmake_minimum_required(VERSION 3.16)
project(clida_whisper C CXX)

set(WHISPER_SOURCE "" CACHE PATH "a checkout of whisper.cpp")
if (NOT EXISTS "${WHISPER_SOURCE}/include/whisper.h")
    message(FATAL_ERROR "WHISPER_SOURCE must name a whisper.cpp checkout")
endif()

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if (NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release)
endif()

set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_SERVER OFF CACHE BOOL "" FORCE)
add_subdirectory(${WHISPER_SOURCE} whisper EXCLUDE_FROM_ALL)

add_executable(clida-whisper worker.cpp)
target_link_libraries(clida-whisper PRIVATE whisper)
