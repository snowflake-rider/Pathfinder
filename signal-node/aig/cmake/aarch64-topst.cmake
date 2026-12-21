# AI-G(TOPST, Telechips Yocto, glibc 2.35) 용 크로스 빌드
#   cmake -B build-aig -DCMAKE_TOOLCHAIN_FILE=cmake/aarch64-topst.cmake -DTOOLCHAIN_DIR=~/toolchain/gcc-arm-9.2-...
# 툴킷 문서가 쓰는 GNU Arm 9.2 (glibc 2.30) 로 빌드하면 보드의 glibc 2.35 에서 그대로 돈다.
set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR aarch64)

if(NOT TOOLCHAIN_DIR)
  set(TOOLCHAIN_DIR "$ENV{HOME}/toolchain/gcc-arm-9.2-2019.12-x86_64-aarch64-none-linux-gnu")
endif()
set(CMAKE_C_COMPILER   ${TOOLCHAIN_DIR}/bin/aarch64-none-linux-gnu-gcc)
set(CMAKE_CXX_COMPILER ${TOOLCHAIN_DIR}/bin/aarch64-none-linux-gnu-g++)

set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE ONLY)

# 보드의 libstdc++ 버전에 기대지 않도록 C++ 런타임은 정적으로
set(CMAKE_EXE_LINKER_FLAGS_INIT "-static-libstdc++ -static-libgcc")
