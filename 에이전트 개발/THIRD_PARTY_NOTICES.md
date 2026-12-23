# Third-Party Notices

이 저장소는 아래 외부 자료를 포함한다. 각 자료의 라이선스 원문을 그대로 옮긴다.

| 자료 | 위치 | 출처 | 라이선스 |
|---|---|---|---|
| Go1 보행 정책 `policy_fp32.onnx` | `assets/go1/policy_fp32.onnx` | [Happynood/quant-control-bench](https://github.com/Happynood/quant-control-bench) 커밋 `b2b9847184ca880ae5c33eb9f5d84428f2e9f81a`, `web/assets/onnx/` | MIT |
| Go1 장면 XML, 설정 | `assets/go1/scene/*.xml`, `scene.json` | 같은 커밋의 `web/assets/scene/`. XML은 MuJoCo Playground의 Go1 환경 파일에서 파생 | MIT (quant-control-bench), Apache-2.0 (MuJoCo Playground) |
| 글꼴 IBM Plex Sans KR | `web` 빌드 결과에 포함 (`@fontsource/ibm-plex-sans-kr`) | [IBM Plex](https://github.com/IBM/plex) | SIL Open Font License 1.1 |
| Go1 메시 (STL) | `assets/go1/scene/*.stl` | 같은 커밋의 `web/assets/scene/`. 원본은 [MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie) `unitree_go1` | BSD-3-Clause |

`policy_fp32.onnx`의 SHA-256: `aa130f16ab72c314b5f93222696f0a77c896cef28a5f9efdd783bad515ed8922`

---

## quant-control-bench — MIT License

```text
MIT License

Copyright (c) 2026 Happynood

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Unitree Go1 model (MuJoCo Menagerie `unitree_go1`) — BSD 3-Clause License

```text
BSD 3-Clause License

Copyright (c) 2016-2022 HangZhou YuShu TECHNOLOGY CO.,LTD. ("Unitree Robotics")
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

* Redistributions of source code must retain the above copyright notice, this
  list of conditions and the following disclaimer.

* Redistributions in binary form must reproduce the above copyright notice,
  this list of conditions and the following disclaimer in the documentation
  and/or other materials provided with the distribution.

* Neither the name of the copyright holder nor the names of its
  contributors may be used to endorse or promote products derived from
  this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

## MuJoCo Playground — Apache License 2.0

장면 XML(`go1_mjx_feetonly.xml`, `scene_mjx_feetonly_flat_terrain.xml`, `sensor_feet.xml`)은
[google-deepmind/mujoco_playground](https://github.com/google-deepmind/mujoco_playground)의
Go1 보행 환경 파일에서 파생됐다. Copyright DeepMind Technologies Limited.
Apache License 2.0 전문: <https://www.apache.org/licenses/LICENSE-2.0>
