# 캐릭터 OpenGL 플레이어

macOS에서 `실행.command`를 열면 C++ 플레이어가 빌드되고 상위 폴더의 `Character.glb`에서 달리기(`Run`)를 재생합니다. `1`을 누르면 걷기(`Walk`)로 바뀝니다. 최초 빌드에는 CMake 3.16 이상과 Xcode Command Line Tools가 필요합니다. 빌드 파일은 사용자의 캐시 폴더에 보관되며, 이후 실행은 변경된 소스만 다시 빌드합니다.

| 조작 | 기능 |
| --- | --- |
| 1 / 2 | 걷기 / 달리기 |
| C | 촬영 카메라와 자유 시점 전환 |
| Space | 재생 또는 일시정지 |
| 마우스 왼쪽 드래그, 방향키 | 캐릭터를 중심으로 회전 |
| 스크롤, W / S | 확대 또는 축소 |
| A / D | 좌우 회전 |
| Q / E | 카메라의 기준 높이 조절 |
| B | 원래 바인드 포즈 보기 |
| [ / ] | 이전 또는 다음 클립 선택 |
| R | 걷기 시작 자세와 기본 카메라로 돌아가기 |
| Esc | 종료 |

기본 카메라는 옆 사선에서 캐릭터와 나란히 이동합니다. 드래그나 방향키로 직접 카메라를 돌릴 수 있습니다. 동작을 전환하면 현재 지지하는 발을 기준으로 두 동작을 맞추고, 한 보폭에 걸쳐 자세와 전진 속도를 바꿉니다. 전환 중 바닥에 닿는 밑창 정점의 움직임을 이용해 발 미끄러짐을 보정합니다. 모델은 각 클립의 `extras.speedMps`에 따라 월드 좌표에서 전진합니다.

`Run.mp4`는 달리는 전신과 반대편 상체를 동시에 보여줍니다. 처음에는 실제 속도로, 후반에는 0.5배속으로 재생합니다. `Before and After.mp4`는 달리기 수정 전후를 같은 속도와 카메라에서 비교하는 영상입니다. `Gameplay.mp4`에서는 약 3.4초간 걷다가 달리기로 속도를 올립니다. `Gameplay.png`는 왼발을 디딘 직후의 자세입니다.

## 빌드와 캡처

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 4
./build/character_player
./build/character_player --check --time 0.18 --width 960 --height 1200 --screenshot pose.png
./build/character_player --clip 0 --time 0 --switch-at 3.375 --frames-dir frames --frames 488 --fps 60 --width 1440 --height 960 --directed
```

`--travel-shot`을 켜면 렌즈가 캐릭터를 천천히 따라갑니다. 다른 파일은 `--model <file.glb>`로 지정할 수 있습니다. `--check`는 각 클립의 여러 시점에서 최종 스키닝 좌표와 루프 연결을 검사합니다. `--switch-at`은 캡처 시작 후 지정한 초에 다른 보행 동작으로 전환합니다. GLB의 위치·회전·크기와 모프 가중치 키프레임을 읽고, 정점마다 최대 네 관절의 영향을 계산합니다. 얼굴 표정은 위치와 노멀의 변화를 먼저 적용한 뒤 뼈를 따라 움직입니다. 기본 색상 텍스처에는 첫 번째 UV 세트를 사용합니다.

## 수업 코드와 의존성

`character.cpp`는 수업 Lab 4 캐릭터 프로그램의 glTF 접근자 처리, TRS 보간, 선형 혼합 스키닝, GLFW 창, 프레임 캡처를 기반으로 합니다. 정점 셰이더는 관절 행렬을 텍스처 버퍼에서 읽습니다. GLB 안의 sRGB 색상 텍스처와 노멀을 사용해 스튜디오 조명을 계산하고, 별도 깊이 패스로 바닥과 캐릭터 그림자를 만듭니다.

`vendor/lab4-source.tar.gz`는 실습에서 제공된 GLAD 3.3, GLFW 3.1.2, GLM 0.9.7.1, TinyGLTF 2.9.3의 빌드용 소스와 헤더, 실습 셰이더 컴파일러와 라이선스 고지를 담고 있습니다. CMake가 빌드 폴더에 압축을 풉니다. 기존 수업 폴더를 직접 사용하려면 CMake 설정 시 `-DLAB4_ROOT=/path/to/lab4`를 지정하세요.
