cmake_minimum_required(VERSION 3.16)
project(hh_node C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
add_compile_options(-Wall -Wextra)

set(PROTO_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../proto)
set(COMMON_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../common)

find_package(PkgConfig REQUIRED)
find_package(Threads REQUIRED)

# ---- 테스트용 코어 (외부 라이브러리 없음) ----
add_library(hh_core STATIC src/sevenseg.c src/tracker.c)
target_include_directories(hh_core PUBLIC src)
target_link_libraries(hh_core PUBLIC m)

add_executable(hh_tests tests/test_main.c)
target_link_libraries(hh_tests hh_core)

option(BUILD_NODE "신호등 노드 실행 파일 빌드 (nats.c, protobuf-c 필요)" ON)
if(NOT BUILD_NODE)
  return()
endif()

# ---- protobuf-c 코드 생성 ----
find_program(PROTOC_C NAMES protoc-c protoc-gen-c)
if(NOT PROTOC_C)
  message(FATAL_ERROR "protoc-c 가 없습니다: sudo apt install protobuf-c-compiler")
endif()
set(GEN_DIR ${CMAKE_CURRENT_BINARY_DIR}/gen)
file(MAKE_DIRECTORY ${GEN_DIR})
add_custom_command(
  OUTPUT ${GEN_DIR}/crosswalk.pb-c.c ${GEN_DIR}/crosswalk.pb-c.h
  COMMAND ${PROTOC_C} --c_out=${GEN_DIR} -I${PROTO_DIR} ${PROTO_DIR}/crosswalk.proto
  DEPENDS ${PROTO_DIR}/crosswalk.proto
  COMMENT "protoc-c crosswalk.proto")

pkg_check_modules(PROTOBUF_C REQUIRED libprotobuf-c)

# nats.c: 소스 빌드 후 /usr/local 에 설치되어 있다고 가정
find_path(NATS_INCLUDE_DIR nats/nats.h)
find_library(NATS_LIBRARY NAMES nats)
if(NOT NATS_INCLUDE_DIR OR NOT NATS_LIBRARY)
  message(FATAL_ERROR "nats.c 를 찾지 못했습니다 (README 의 설치 방법 참고)")
endif()

pkg_check_modules(TURBOJPEG QUIET libturbojpeg)

add_executable(hh_node
  src/main.c src/util.c src/capture.c src/image.c src/aig_client.c src/publisher.c
  ${GEN_DIR}/crosswalk.pb-c.c)
target_include_directories(hh_node PRIVATE src ${COMMON_DIR} ${GEN_DIR}
  ${PROTOBUF_C_INCLUDE_DIRS} ${NATS_INCLUDE_DIR})
target_link_libraries(hh_node hh_core ${PROTOBUF_C_LIBRARIES} ${NATS_LIBRARY} Threads::Threads)
# 테스트 코어에도 util 이 필요 없도록 aig_protocol.h 경로만 추가
target_include_directories(hh_core PUBLIC ${COMMON_DIR})

if(TURBOJPEG_FOUND)
  message(STATUS "libturbojpeg 사용: MJPEG 캡처, JPEG 프레임 저장 가능")
  target_compile_definitions(hh_node PRIVATE HAVE_TURBOJPEG)
  target_include_directories(hh_node PRIVATE ${TURBOJPEG_INCLUDE_DIRS})
  target_link_libraries(hh_node ${TURBOJPEG_LIBRARIES})
else()
  message(STATUS "libturbojpeg 없음: YUYV 캡처만, 프레임은 PPM 으로 저장")
endif()
