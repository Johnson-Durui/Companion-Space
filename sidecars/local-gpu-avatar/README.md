# Companion Space 本地 GPU 与 AI 短剧级实时数字人 Sidecar 指南（Apache-2.0）

本目录是 **Companion Space `TutorVideo Sidecar Protocol v1`** 的官方开源参考服务与本地/云端实时数字人接入模板（100% Apache-2.0，完全独立于主应用运行环境，不向主仓库引入任何 GPL 代码或受地域限制的模型权重）。

---

## 为什么借鉴 AI 短剧的具身动作架构？

现代 AI 短剧与实时数字人（如 Wan2.2-S2V、Hallo3、Sonic、LivePortrait+MuseTalk、Vidu-Q2 RTC、Vivix W1/A1）之所以比传统“口播大头贴”流畅自然，核心在于 **四层协同**：

1. **构图原生带手**：9:16 竖屏中近景（胸腰以上入画，小臂与双手自然搁在桌面或身前），比划要点、托腮思考、指向右侧白板时手部从画面内自然起势，不会凭空闪现。
2. **韵律驱动身体（Audio-Prosody Choreography）**：语音能量包络（重音峰值、分句气口停顿、语速起伏）实时牵引头部微倾、眼神转换、手势节奏与呼吸起伏，而非机械循环单一视频。
3. **对话流 + 抢断式动作流双轨解耦（Dual-Track Control）**：
   - **轨道 A（语音口型流）**：`LLM -> TTS -> 24kHz PCM16 (TSVA)` 驱动精准口型与呼吸；
   - **轨道 B（语义动作直发流）**：课堂 `<cue>` / `<point>` / 判分反馈绕过生成延迟，在 **≤150ms** 内抢断触发点头、竖食指提示、指向白板、鼓掌或打断收声。
4. **四档无感降级**：
   - **Tier 3（`cloud_live` 云端实时流）**：Vidu-Q2 RTC / Vivix W1-A1 全身与交互级实时视频流（内置 `LiveCostGuard` 30 秒静默挂起与单课预算熔断）；
   - **Tier 2（`local_sidecar` 本地 GPU 实时流）**：本机 RTX 显卡运行 LivePortrait+MuseTalk / Sonic / Hallo3 / Wan2.2-S2V，零 API 计费；
   - **Tier 1（`loop_pack` 27 槽韵律编排短片包）**：无需显卡，内置反重复转移图、气口重音自动切镜与多拍自然桥接；
   - **Tier 0（`static` 7 表情差分立绘）**：任意轻薄本或 `prefers-reduced-motion` 无障碍模式流畅运行。
   当 Tier 2/3 显存不足、网络抖动或预算到顶时，前端在 **≤1 秒**内平滑切回 Tier 1/0，老师语音与板书零中断。

---

## 快速启动（2 分钟联调协议基线）

```powershell
cd sidecars\local-gpu-avatar
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8090
```

打开 Companion Space → **「设置 → 高级 / 视频形象」**：
1. 填入本地驱动地址 `http://127.0.0.1:8090` 并点击 **「测试连接」**；
2. 将导师默认视频档位设为 **「本地实时」**，进入课堂即可验证 `TSVA` 音频上行、`TSVF` WebP 帧下行与 1 秒拔线自动回落。

> **说明**：默认 `anime_2d_reference` 是基于 Pillow 的协议联调参考渲染器，用于验证 24kHz PCM 能量传输、姿态指令与打断时序，不冒充神经网络口型模型。

---

## 硬件显存与 AI 短剧模型选型矩阵

| 方案路线 | 显存 / 硬件门槛 | 帧率与延迟 | 动作表现力（二次元 & 写实） | 算力/费用特征 |
| :--- | :--- | :--- | :--- | :--- |
| **1. LivePortrait + MuseTalk** | **6–8 GB VRAM**（RTX 4060 / 5060 8G） | **25–30 FPS**，首帧 ~120ms | 精准神经口型 + 细腻眨眼、微笑、微点头、眼神朝向白板 | 本地免费，8G 甜点卡首选 |
| **2. Sonic（全局音驱人像）** | **8–12 GB VRAM**（RTX 4060Ti / 4070） | **20–25 FPS**（微切片流式） | 语音韵律自动带动肩颈起伏、自然转头与情绪神态，去塑料感强 | 本地免费，适合轻写实/韩漫学姐学长 |
| **3. Hallo3（DiT 动态肖像）** | **16–24 GB VRAM**（RTX 5060Ti 16G / 4090，建议 ≥32G 内存） | **15–24 FPS**（因果块推理） | 大动态头部姿态 + 自然上半身微动作 + 文本姿态条件控制 | 本地免费，短剧级电影光影质感 |
| **4. Wan2.2-S2V（音驱半身短剧模型）** | **16–24 GB VRAM**（RTX 5060Ti 16G + 32G 内存 / 4090） | 流式微块 **12–20 FPS** 或离线高精生成 27 槽短片包 | **双手比划、数要点、指白板**等完整半身肢体语言，短剧感最强 | 本地免费（既可跑 Sidecar，也可离线生产 Tier 1 高连贯素材包） |
| **5. Vidu-Q2 RTC / Vivix (W1 / A1)** | **0 本地显存**（纯云端 WebRTC / 流式 API） | **24–30 FPS**，端到端全双工 | 全身/半身自由动作、道具互动、双轨抢断式动作指令（如转身、比赞、指黑板） | 实测约 **¥2.6–3.0 / 分钟**（强烈建议开启 `LiveCostGuard` 静默挂起） |

---

## 五大 AI 短剧模型接入配方（基于 `adapters/gpu_bridge_template.py`）

所有本地模型均在 **独立虚拟环境** 中实现 `BaseAvatarRenderer` 的 6 个生命周期方法，再通过环境变量启动：

```powershell
$env:AVATAR_ADAPTER = "gpu_bridge"
.\.venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8090
```

### 配方一：LivePortrait + MuseTalk（6–8 GB 显存实时低延迟口型与头姿）

适合 RTX 3060 / 4060 / 5060 等主流显卡，兼顾 **25+ FPS 实时帧率** 与 **二次元/写实双画风兼容**：

1. **独立环境准备**：在外部虚拟环境中安装 PyTorch（CUDA 版）、`whisper-tiny`（流式音频特征提取）、`MuseTalk`（嘴部潜空间修复）与 `LivePortrait`（头部姿态与眨眼关键点驱动，开启 `flag_stitching=True`）。
2. **`BaseAvatarRenderer` 对接要点**：
   - `load_anchor(image_bytes, width, height)`：一次性提取角色 `anchor.webp` 的 3D 隐式关键点 `x_s`、外观特征 `f_s` 与嘴部框坐标缓存进显存（避免每帧重复检测人脸）。
   - `on_audio_pcm(gen, seg, sample_rate, pcm16)`：丢弃 `gen < self._active_gen` 的过期帧；将 24kHz PCM16 重采样为 16kHz 送入 200ms 滑动窗口 `Whisper-tiny` 编码器，输出逐帧口型特征队列。
   - `on_pose(pose, gen)` / `on_mood(emotion, intensity, gen)`：
     - `pose == "board_guiding"`：向 LivePortrait 驱动关键点叠加 `+8° ~ +12°` 水平偏航角（朝右侧白板看）与专注眼神偏置；
     - `pose == "listening_empathy"`：叠加周期性 `2°` 轻柔点头曲线与自然眨眼包络；
     - `emotion == "cheerful"`：叠加嘴角与眼轮匝肌微笑系数。
   - `on_instant_action(action, gen)`：抢断注入 0.8–1.5s 关键点动作包络（如 `empathy_nod` 双次点头、`praise_thumbs_up` 灿烂微笑点头）。
   - `on_interrupt(gen)`：立刻清空音频与口型特征队列（`self._audio_queue.clear()`），重置嘴型回闭合中立帧，确保 **≤150ms** 停嘴倾听。

```python
# render_frame 核心流水线示意（运行在你独立的 CUDA 环境中）
def render_frame(self, elapsed_sec: float) -> tuple[bytes, int]:
    audio_feat = self._pop_next_whisper_feature()  # 无音频时返回静音闭合特征
    kp_driving = self._compose_liveportrait_kp(elapsed_sec, self._pose, self._emotion, self._active_action)
    head_frame = self.live_portrait.warp_decode(self._f_s, self._x_s, kp_driving)
    if audio_feat is not None:
        final_rgb = self.musetalk.inpaint_mouth(head_frame, self._mouth_bbox, audio_feat)
    else:
        final_rgb = head_frame
    return self._encode_webp_fast(final_rgb, quality=82), CODEC_WEBP
```

---

### 配方二：Sonic（8–12 GB 显存全局音频韵律驱动自然头肩动态）

**Sonic** 直接用音频韵律驱动全局人像（含头、颈、双肩呼吸感与微表情），无需手工拼装骨骼模板，非常适合消除“只有嘴巴动、脖子像焊死”的机械感：

1. **推理配置**：使用 FP16 权重加载 Sonic UNet + Audio Projection，将 `anchor.webp` 保持 **576×1024（9:16）** 半身构图，设置 `dynamic_scale=1.05`（讲课时手肩微动自然，不夸张变形）。
2. **微切片流式缓冲（Chunked Streaming）**：
   - 在 `on_audio_pcm` 中按 **480ms（12 帧 @ 25fps，含前序 4 帧音频上下文重叠）** 切块触发后台 CUDA Stream 异步生成，解码出的 RGB 帧推入 `collections.deque` 供 `render_frame` 匀速吐出。
   - 无语音输入（`listening_empathy` / `idle_companion`）时，向 Sonic 注入极低幅度的环境呼吸静音基底，让人物保持自然眨眼与胸廓微呼吸。
   - 收到 `on_interrupt(gen)` 时取消当前未完成的扩散步并清空帧队列。

---

### 配方三：Hallo3（16–24 GB 显存 DiT 电影感肖像与姿态文本引导）

**Hallo3** 基于 Diffusion Transformer（DiT）架构，支持 **音频特征 + 文本动作提示词** 联合条件控制，写实皮肤质感与二次元光影一致性极佳：

1. **硬件建议**：RTX 5060Ti 16G / RTX 4090 24G，**系统内存建议 ≥32 GB**（用于 T5/VAE 权重卸载交换）。开启 `torch.compile` 或 TeaCache / FP8 量化可将单块推理提速约 1.8×。
2. **把 `pose` / `instant_action` 映射为 Hallo3 姿态提示词条件**：
   - `lecturing` -> `"A warm 1-on-1 tutor speaking naturally to camera, subtle expressive hand gestures, soft eye contact"`
   - `board_guiding` -> `"Tutor glancing gently toward the right-side blackboard while explaining, focused expression"`
   - `listening_empathy` -> `"Tutor listening attentively with gentle encouraging nods and warm smile, mouth closed"`
3. **`load_anchor` 预编码**：在会话启动时一次性计算 Reference Net / Identity Latent，会话期间仅按语音分句滚动生成潜变量块。

---

### 配方四：Wan2.2-S2V（16–24 GB 显存 AI 短剧级语音驱动半身手势）

**Wan2.2-S2V（Speech-to-Video）** 原生支持 **胸腰以上半身 + 双手自然手势** 随语音重音同步生成，可通过两种方式服务 Companion Space：

#### 模式 A：实时/准实时 Sidecar 流式推理（RTX 4090 / A100 或蒸馏 LoRA + FP8）
- 加载 `Wan2.2-S2V-14B`（FP8 + CausVid/LCM 4-step 蒸馏 LoRA），分辨率设为 `480×832` 或 `576×1024`。
- 在 `on_audio_pcm` 中按每个 `<say>` 分句（`flags & 1` 标识分句末尾 `last=True`）或每 `1.2s` 语音块结合当前 `self._pose` 动作短句做首帧锚定（First-Frame Conditioning 固定回 `anchor.webp` 潜空间边界），通过 `TSVF` 流式回传。

#### 模式 B：16G 消费级显卡离线批量生产“AI 短剧级 27 槽高连贯短片包”（推荐零日常算力开销）
如果你的显卡是 RTX 4060Ti / 5060Ti 16G（+ 32G 内存），可以在本地 ComfyUI 中用 **Wan2.2-S2V / MiniMax H3** 为新角色一次性生成完整 27 槽 `.webm` 短片包，再交由 Companion Space 内置的 **Tier 1 韵律反重复编排引擎** 实时调度：
1. 生成 `anchor.webp` 时务必让 **双手/小臂自然入画**（如轻搭书桌边缘或自然交叠身前），右侧留出约 15% 视线呼吸空间朝向白板；
2. 每段短片使用首尾帧锚定（FL2VA）确保首末帧平滑回到 `anchor.webp` 坐姿基准帧；
3. 运行仓库自带入库流水线自动完成颜色配准、`settle_ms` 动作回落点测算与单关键帧 VP9 编码：
   ```powershell
   python tools/tutorpack/cli.py ingest --pack <你的成片目录> --tutor <角色slug>
   python tools/tutorpack/cli.py stills --pack <你的表情差分目录> --tutor <角色slug>
   python tools/tutorpack/cli.py validate assets/avatars/packs/tutor-<角色slug>
   ```
   入库后无需常驻任何 GPU 进程，课堂上即可根据实时语音重音、气口停顿与 `<cue>` 标签自动串联 `speak_calm -> speak_explain_a -> speak_explain_b -> speak_board -> hint_finger / nod_yes`！

---

### 配方五：Vidu-Q2 RTC 与 Vivix（W1 / Vivix-A1）云端双轨实时流接入

当你希望获得 **零本地显存占用 + 全身自由动作/道具交互**（参考调研案例 V04 优料老师 `Vivix W1` 课堂实时同步、V07 `Vivix-A1` 全身交互、V09 `Vidu-Q2 RTC` 双轨演出控制台）时，可通过本 Sidecar 桥接或 `cloud_live` 驱动接入云端流式数字人 API：

1. **双轨协同架构（消除“嘴上还在铺垫、动作慢半拍”或“动作与台词割裂”）**：
   - **对话语音轨（Track 1）**：Companion Space 教学引擎产出的 `<say>` 音频经 `TSVA`（24kHz PCM16）或 WebRTC AudioTrack 推入 Vidu-Q2 RTC / Vivix Live Session，实时驱动口型与基础神态；
   - **抢断动作轨（Track 2）**：Companion Space 前端在收到 `<cue>`、`<point>`、学生快捷反馈或判分 `judge.preview` 的同一毫秒，下发 `instant_action` / `pose` JSON 控制帧；适配器将其映射为角色 `actionPrompts`（例如 `"微笑着伸出右手指向画面右侧黑板要点，随后回看镜头"`、`"开心地双手鼓掌并竖起大拇指"`），**不经过 LLM 重写直接抢断执行**；同时后端 `live.py` 将 `recent_avatar_action` 回传给下一拍教学上下文，实现“动作演出 <-> 台词上下文”双向闭环。
2. **真实计费与 `LiveCostGuard` 护栏配置（必开）**：
   - 行业实测云端实时视频流成本约为 **¥2.6–3.0 / 分钟（约 ¥160–180 / 小时）**。
   - 在角色配置 `video_avatar.cloud_live` 中务必保留自动护栏：
     - `idle_suspend_sec: 30`：学生思考做题超过 30 秒无语音/动作时自动挂起云端 RTC 流（期间计费为 0，画面平滑停驻在 Tier 1 待机呼吸微动），学生一开口或提交答案立即唤醒；
     - `max_session_minutes` 与 `max_session_cost_cny`：到达单课预算上限自动无感切回本地免费的 Tier 1 循环短片档，课堂顶栏提供一键 **「切免费档」**。
3. **接入所需凭据（保存在本地环境变量或系统加密凭据库，严禁写入代码或提交仓库）**：
   - **Vidu-Q2 RTC**：`VIDU_API_KEY`、实时频道 `model="vidu-q2"`、角色正面半身 PNG/WebP 首图（支持二次元立绘直传或转轻写实）；
   - **Vivix (W1 / Vivix-A1)**：`VIVIX_API_KEY`、`agent_id` / `character_id`（建议先在 Vivix Live Avatar Builder 中将立绘扩图为双手入画的 9:16 竖屏并绑定手势规则）。

---

## 协议端点速查（`TutorVideo Sidecar Protocol v1`）

- `GET /v1/avatar/capabilities`：返回协议版本、驱动名、许可证标识、支持传输方式（`ws_frames` / `webrtc`）、最大帧率与 GPU 型号。
- `POST /v1/avatar/sessions`：接收角色 `anchor_image_b64` 与目标分辨率/帧率，创建隔离推理会话并预热锚点特征。
- `WS /v1/avatar/sessions/{id}/stream`：
  - 上行文本 JSON：`pose` / `mood` / `instant_action` / `interrupt` / `ping`；
  - 上行二进制 `TSVA`：`>4sIIHH`（`TSVA` + `gen` + `seg` + `flags` + `sample_rate`）+ `pcm_s16le`；
  - 下行二进制 `TSVF`：`>4sIIHH`（`TSVF` + `gen` + `ts_ms` + `codec` + `flags`）+ WebP/JPEG 帧字节。
- `DELETE /v1/avatar/sessions/{id}`：释放 CUDA 显存与会话上下文，返回本次活跃秒数。

## 许可与合规红线

- **严守进程隔离**：任何采用 GPL（如部分开源框架外壳）或带地域/商用限制社区许可（如 MiniMax H3 社区许可）的模型与推理代码，**只能由用户自行安装在仓库外的独立本地环境中运行**，通过 `127.0.0.1` HTTP/WebSocket 与 Companion Space 通信，绝不复制进主仓库。
- **密钥不落明文**：云端实时 API Key 仅通过环境变量或应用加密设置注入，不写入日志、清单或前端静态资源。
- **肖像与标识合规**：仅使用原创或已获明确授权的角色立绘与音色样本；公开分享或录制演示时按模型许可要求标明 AI 生成。
