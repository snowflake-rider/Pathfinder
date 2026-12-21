# 신호등 노드 (HH-CAM)

TV에 띄운 보행 신호등을 웹캠으로 보고, 신호 색과 색깔별 남은 초를 NATS로 발행한다.
FR-02, FR-03, FR-04(HH), FR-06(노드 heartbeat), NFR-02, NFR-07, NFR-09.

```
웹캠 ─USB─ Pi 5 ──이더넷(TCP :9000)── AI-G (YOLOv8 상시 추론 서버)
             │
             └─Wi-Fi── NATS (맥북)
                 crosswalk.hh.<node_id>.state  SignalState, 프레임마다
                 hb.<node_id>                  Heartbeat, 1초마다
```

| 폴더 | 내용 |
|---|---|
| `proto/` | `crosswalk.proto` (팀 공용, SERVER도 같은 파일로 디코딩) |
| `common/` | Pi와 AI-G 사이 TCP 프로토콜 헤더 |
| `pi/` | Pi 5 노드 (C): 캡처, AI-G 클라이언트, 7-segment 판독, 안정화, NATS 발행 |
| `aig/` | AI-G 추론 서버 (C++): 백엔드 `npu` / `onnx` / `mock` |

## Pi 5 빌드

```bash
sudo apt install build-essential cmake pkg-config libprotobuf-c-dev protobuf-c-compiler libturbojpeg0-dev

# nats.c (소스 빌드)
git clone --depth 1 https://github.com/nats-io/nats.c && cd nats.c
cmake -B build -DNATS_BUILD_STREAMING=OFF -DNATS_BUILD_WITH_TLS=OFF -DBUILD_TESTING=OFF
cmake --build build -j4 && sudo cmake --install build && sudo ldconfig && cd ..

cd signal-node/pi
cmake -B build && cmake --build build -j4
./build/hh_tests          # 하드웨어 없이 7-segment·안정화 단위 테스트
```

PC의 WSL(Ubuntu)에서도 똑같이 빌드할 수 있다. 웹캠 없이 `--image 스크린샷.ppm`으로 판독을 시험할 수 있다.

## 네트워크

| 장치 | 주소 | 비고 |
|---|---|---|
| Pi eth0 | 192.168.0.1/24 | **Pi↔AI-G 랜선 직결 시 두 기기 간 연결 IP** (NetworkManager `netplan-eth0` 에 고정) |
| AI-G eth0 | 192.168.0.100/24 | **Pi↔AI-G 랜선 직결 시 두 기기 간 연결 IP** (보드 기본 설정, systemd-networkd) |
| Pi wlan0 | `<파이 ip>` (DHCP 또는 고정) | 무선 네트워크, 맥북(NATS)과 통신 |

192.168.0.x 는 Pi 와 AI-G 를 랜선 한 줄로 직결했을 때 두 기기끼리만 쓰는 주소다 (인터넷·외부망과 무관).
AI-G 는 무선이 없어 Pi 와만 연결된다. AI-G 콘솔은 USB-TTL(115200)로 본다.
AI-G 의 `setip.service` 는 실습실용으로 eth0 를 지우고 `<AI-G ip>` 를 넣는다. 재부팅 뒤 직결 연결 IP(192.168.0.100)가
사라지면 이 서비스를 끄거나 `setip.sh` 에 192.168.0.100 을 추가한다.

## AI-G 빌드 (PC 에서 크로스 빌드)

AI-G 에는 컴파일러가 없다. tc-nn-toolkit 문서가 쓰는 GNU Arm 9.2 툴체인으로 PC(WSL)에서 빌드한다.

```bash
cd signal-node/aig
cmake -B build-aig -DCMAKE_TOOLCHAIN_FILE=cmake/aarch64-topst.cmake -DUSE_OPENCV=OFF       -DTOOLCHAIN_DIR=$HOME/toolchain/gcc-arm-9.2-2019.12-x86_64-aarch64-none-linux-gnu
cmake --build build-aig -j8
# 결과: build-aig/aig_server, build-aig/npu_probe  ->  AI-G 의 /home/root 로 복사
```

NPU 는 보드의 `/usr/lib/libtcndnpu.so.1` 을 실행 중에 `dlopen` 으로 연다. 이 라이브러리는 공개 헤더가 없어서
보드의 `tcnnapp` 이 부르는 방식을 분석해 [aig/src/topst_npu.h](aig/src/topst_npu.h) 에 함수 형태를 적었다.

보드의 예제 모델(`/usr/share/yolov8s_quantized`, COCO)로 확인한 내용:

- 입력: letterbox 640x640, **HWC RGB uint8** (CHW 는 결과가 깨짐)
- 출력: `net.so` 안의 후처리(DFL decode + NMS)가 상자를 돌려준다. 좌표는 640 letterbox 화소, 점수 0~1,
  클래스 번호는 배경 자리로 **+1** 되어 나온다
- 속도: NPU 17.5 ms, 후처리 포함 22.8 ms, Pi 에서 본 왕복(640x480 전송 포함) 48 ms

```bash
# AI-G 에서
./npu_probe /usr/share/yolov8s_quantized dog.ppm hwc rgb 10     # 입력 형식/속도 확인
```

### 신호등 모델 만들기 (tc-nn-toolkit)

1. 팀원이 학습한 YOLOv5nu(4클래스: person, crosswalk, pedestrian_red, pedestrian_green)의 **float ONNX**
   (고정 크기 640)를 받는다. 우리는 재학습하지 않았다. CPU용 INT8 ONNX(`onnxruntime.quant`)는 NPU 입력으로 못 쓴다
2. tc-nn-toolkit 에서 `input/yolov8_model_zoo/yolov8n.json` 을 복사해 `--num-class 4`, 라벨 파일, 보정 이미지
   폴더를 바꾸고 converter -> quantizer -> compiler 실행. 보정 이미지는 **시연장에서 실제 입력과 같은 조건**
   (조명, 카메라 설정, `--aig-roi` 로 자른 영역)으로 찍는다 (아래 "시연 구성" 참고)
4. `build_network` 에서 `net.so` 빌드. 이때 `post_process.c` 의 검출마다 찍는 로그(`post_process_log`)는 지운다
5. `net.so`, `npu_cmd.bin`, `quantized_network.bin` 을 AI-G 의 한 폴더(예: `/home/root/signal_quantized`)에 둔다

## 실행

```bash
# AI-G
./build/aig_server --backend mock --mock-digits 400,120,560,220 --mock-signal 300,0,560,120
                                     # 모델 없이 색 기반 (흐름 확인용). --mock-signal 로 램프 영역을 제한해야
                                     # 화면의 다른 빨강/초록(UI 버튼 등)을 신호로 잡지 않는다
./build/aig_server --backend onnx --model best.onnx                 # CPU 추론
./aig_server --backend npu --model /home/root/signal_quantized      # AI-G NPU

# Pi (--aig 192.168.0.100 = Pi↔AI-G 랜선 직결 시 두 기기 간 연결 IP)
./build/hh_node --aig 192.168.0.100:9000 --dry-run -v                # NATS 없이 stdout으로 확인
./build/hh_node --aig 192.168.0.100:9000 --nats nats://<맥북 ip>:4222 --node-id hh-01
./build/hh_node --aig ... --dry-run --save-dir frames --save-every 5 # 보정 이미지 수집
```

`--image test.ppm`을 쓰면 웹캠 대신 정지 이미지로 시험할 수 있다. 전체 옵션은 `--help`로 본다.

### 시연 구성 (2026-12-17 실측, 70초 실시간에서 신호 색 전부 정확, 숫자 판독 97.5%)

```bash
# AI-G: 팀 YOLOv5nu(0 person, 1 crosswalk, 2 red, 3 green)를 시연장 사진으로 보정한 모델
#   models/sig5nu_demo_b60 -> /home/root/sig5nu_b60
./aig_server --backend npu --model /home/root/sig5nu_b60 \
    --class-map -1,-1,0,1 --digits-from-signal 0.36 --conf 0.5

# Pi: 4MP 웹캠 1080p MJPEG, AI-G 에는 신호등 주변만 잘라 보내고 숫자는 원본 해상도로 읽는다
#     --aig 192.168.0.100 = Pi↔AI-G 랜선 직결 시 두 기기 간 연결 IP
./build/hh_node --size 1920x1080 --fmt mjpeg --aig-roi 640,60,720,540 \
    --aig 192.168.0.100:9000 --nats nats://<맥북 ip>:4222
```

- `--class-map`: 모델 클래스를 프로토콜 번호(0 빨강, 1 초록, 2 숫자창)로 바꾼다. -1 은 버린다.
- `--digits-from-signal 0.36`: 이 모델은 숫자창 클래스가 없고 상자가 신호등 전체를 감싸므로, 상자 아래쪽 36%를 숫자창으로 쓴다.
- `--aig-roi X,Y,W,H`: 1080p 전체를 640 입력에 넣으면 신호등이 작아져 신뢰도가 0.36까지 떨어졌다(신호등 주변만 넣으면 0.86~0.95).
  카메라나 TV를 옮기면 이 영역을 다시 잡는다.
- 웹캠 화질: 밝기 60, 대비 160, 채도 128. 어두운 시연장에서 기본값(128)이면 숫자창이 하얗게 뜬다.
  Pi 의 `/etc/udev/rules.d/99-hh-webcam.rules` 가 웹캠이 연결될 때마다 넣는다.
- 보정 사진은 실제 시연 조건(장소 조명, 웹캠 설정, ROI 로 자른 영상)으로 찍어야 한다. 다른 방 사진으로 보정한 모델은
  시연장에서 빨강 신뢰도 0.6~0.8, 빨강·초록이 섞였다. 원본 사진은 `calib_raw/demo_hd_b60/`.
- TV 화면에 비친 조명이 숫자창에 겹치면 그 획을 못 읽는다. 카메라 위치에서 TV를 보고 반사를 숫자창 밖으로 뺀다.

## 카메라 설치 조건

- **카메라 화면에서 숫자 높이가 80px 이상이어야 한다.**
  팀 시뮬레이터 글꼴은 숫자 사이 틈이 좁다. 숫자 높이 80px에서 기울기를 바로잡고 나면 점 사이 틈은 1열,
  자리 사이 틈은 2열까지 줄어든다. 이보다 작으면 두 자리를 나누지 못한다.
  `-v` 로그의 `digits=15[1,5 ...]`로 두 자리가 나뉘는지 확인한다.
- **카메라는 고정한다.** 모델이 없을 때 쓰는 mock 백엔드는 램프와 숫자창 위치를 좌표로 받으므로,
  카메라가 움직이면 좌표를 다시 잡아야 한다.
- **비스듬히 찍어도 된다.** 판독기가 글자 기울기를 ±0.35(가로 이동/세로, 약 ±19도)까지 찾아 바로잡는다.
  실측: 책상 위 웹캠으로 모니터를 찍었을 때 0.15. `-v` 로그의 `sh=`가 찾은 기울기다.
- **웹캠 밝기를 낮춘다.** 기본값이면 모니터가 하얗게 떠서 빨강이 살구색으로 찍힌다(R 244, G 199).
  실측에서는 아래 값으로 R 241, G 85가 되었다. 재부팅하거나 웹캠을 다시 꽂으면 초기화되므로 실행 전에 넣는다.
  ```bash
  v4l2-ctl -d /dev/video0 -c brightness=60 -c saturation=128 -c contrast=150
  ```
- LED 번짐은 판독기가 걸러낸다. 가장 밝은 점 밝기의 60% 미만은 끈다.
- 자리 나누기는 고정 비율 대신 "다른 틈보다 확연히 넓은 틈"(2배 이상, 숫자 높이의 2% 이상)을 쓴다.
  숫자 안 점 사이 틈은 고르고 자리 사이 틈만 튀므로 글꼴이 바뀌어도 동작한다.

## 동작 규칙

- **신호 색:** 같은 새 색이 `--confirm`(기본 2) 프레임 연속 보여야 바뀐다. `changed_at_ms`는 새 색이 처음 보인 프레임 시각이다.
  색이 `--unknown-timeout`(기본 1.5초) 동안 안 보이면 `UNKNOWN`이 된다. 초록 점멸의 꺼진 구간은 이보다 짧아야 한다.
- **남은 초:** 숫자창(YOLO `digits` 박스)을 신호 색 기준으로 이진화한 뒤 7-segment 규칙으로 읽는다.
  현재 추정값과 ±1 이내면 바로 받고, 크게 다르면 2프레임 연속 같아야 받는다.
  잠깐 못 읽으면 마지막 값에서 흐른 시간을 빼서 최대 3초 동안 추정값을 낸다. 그래도 없으면 `-1`이다.
- **AI-G 추론이 실패하면** state를 발행하지 않는다. SERVER는 메시지가 끊긴 것으로 감지한다(FR-11).
  heartbeat는 계속 보내되 `online=false`로 보낸다.
- **NATS가 끊긴 동안의 메시지는 버린다.** 재연결 뒤 지난 신호가 한꺼번에 전달되지 않게 하기 위해서다.

## 측정

- **NFR-07:** `-v` 로그의 `rtt`(Pi→AI-G→Pi 왕복)와 `npu`(AI-G 내부 추론 시간). 메시지의 `infer_rtt_ms` 필드에도 들어 있다.
- **NFR-04:** heartbeat의 `fps`
- **NFR-02, NFR-09:** 시뮬레이터의 신호 변경 시각과 SERVER DB에 저장된 `SignalState`를 시각 기준으로 대조한다.
