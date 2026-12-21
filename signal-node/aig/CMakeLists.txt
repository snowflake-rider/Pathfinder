cmake_minimum_required(VERSION 3.16)
project(aig_server CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
add_compile_options(-Wall -Wextra)

add_executable(aig_server
  src/main.cpp src/yolo_post.cpp src/topst_npu.cpp
  src/detector_mock.cpp src/detector_npu.cpp src/detector_onnx.cpp)
target_include_directories(aig_server PRIVATE src ${CMAKE_CURRENT_SOURCE_DIR}/../common)
# NPU 라이브러리(libtcndnpu.so.1)는 보드에서 dlopen 으로 연다. 빌드 때는 필요 없다.
target_link_libraries(aig_server ${CMAKE_DL_LIBS})

# 보드에서 NPU 입력 형식/속도를 확인하는 도구
add_executable(npu_probe tools/npu_probe.cpp src/topst_npu.cpp)
target_include_directories(npu_probe PRIVATE src)
target_link_libraries(npu_probe ${CMAKE_DL_LIBS})

# ---- OpenCV DNN (onnx 백엔드, 선택) ----
option(USE_OPENCV "OpenCV DNN 으로 ONNX 모델 CPU 추론" ON)
if(USE_OPENCV)
  find_package(OpenCV QUIET COMPONENTS core dnn)
  if(OpenCV_FOUND)
    message(STATUS "OpenCV ${OpenCV_VERSION}: onnx 백엔드 사용 가능")
    target_compile_definitions(aig_server PRIVATE HAVE_OPENCV)
    target_include_directories(aig_server PRIVATE ${OpenCV_INCLUDE_DIRS})
    target_link_libraries(aig_server ${OpenCV_LIBS})
  else()
    message(STATUS "OpenCV 없음: onnx 백엔드 제외")
  endif()
endif()

