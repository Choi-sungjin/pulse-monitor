# Pulse Monitor

CPU·GPU·메모리 사용률을 Ubuntu 상단 바와 Windows 작업표시줄에서 확인하는 시스템 모니터다. Ubuntu에서는 핑을 계속 볼 수 있고, 필요할 때 인터넷 다운로드·업로드 속도를 직접 측정할 수 있다.

## Ubuntu 상단 바

![Ubuntu 상단 바에서 파란 C, 초록 G, 주황 R의 사용률과 핑이 갱신되는 모습](docs/images/ubuntu-panel.gif)

| 표시 | 읽는 방법 |
| --- | --- |
| 파란 C | PC 전체 CPU 사용률(%) |
| 초록 G | 첫 번째 NVIDIA GPU 사용률(%) |
| 보라 V | 첫 번째 NVIDIA GPU VRAM 사용량. 사용/전체 GiB |
| 주황 R | PC 전체 메모리 사용률(%) |
| P | 1.1.1.1까지의 왕복 시간(ms). 약 5초마다 갱신한다. |
| S | 마지막 인터넷 속도 측정값. ↓는 다운로드, ↑는 업로드다. |

### 인터넷 속도 측정

상단 바 메뉴나 상세 창에서 **인터넷 속도 측정**을 누른다. Pulse가 로스앤젤레스의 LibreSpeed 서버와 데이터를 주고받는 동안 상단 바에는 `S …`가 뜬다. 측정이 끝나면 상세 창에 다운로드 속도, 업로드 속도, 서버와 측정 시각이 표시된다. 아래 GIF는 실제 측정의 대기 구간을 빠르게 재생한다.

![인터넷 속도 측정 전, 측정 중, 다운로드와 업로드 결과가 표시된 상세 창](docs/images/ubuntu-speed-test.gif)

### 상세 창

**상세 정보 열기**를 누르면 CPU·GPU 온도와 메모리 사용량, 프로세스별 사용률을 함께 볼 수 있다. 프로세스 표는 열 제목을 클릭해 정렬한다. 표에서 CPU 100%는 코어 하나를 뜻한다. 창을 닫으면 상단 바에서 계속 실행된다.

![Ubuntu의 Pulse 상세 창. 상단에는 센서와 인터넷 속도, 아래에는 정렬 가능한 프로세스 표가 있다.](docs/images/ubuntu-detail.png)

### Ubuntu 24.04 설치

저장소 루트에서 실행한다.

```sh
sh linux/install.sh --autostart
"${XDG_DATA_HOME:-$HOME/.local/share}/pulse-monitor/launch.sh"
```

- **상단 바 글자색**은 GNOME Shell 46에서 지원한다. 설치 후 다시 로그인하고 Pulse를 실행한다. Ubuntu AppIndicators와 사용자 확장이 켜져 있어야 한다.
- **인터넷 속도 측정**에는 LibreSpeed CLI가 필요하다. 실행 파일을 `PATH` 또는 Pulse 설치 폴더의 `bin/librespeed-cli`에 둔다. [Linux 설치·업데이트·제거 안내](linux/README.md)

## Windows 11 x64

Windows판은 시계 옆 숫자 아이콘 세 개로 사용률을 표시한다. C는 민트색 CPU, G는 파란색 GPU, R은 보라색 RAM이다. 숫자를 클릭하면 상세 창이 열리고, 우클릭하면 센서와 자동 실행을 설정할 수 있다.

저장소 루트에서 PowerShell로 설치한다.

```powershell
./install-windows.ps1
```

기존 Pulse가 실행 중이면 메뉴에서 종료한 뒤 설치한다. 현재 사용자 계정에 시작 메뉴 바로가기와 자동 시작을 등록한다. 작업표시줄 아이콘을 꺼내는 방법과 Windows판 사용 GIF는 별도 안내에서 볼 수 있다. [Windows 사용법과 빌드 안내](docs/windows.md)
