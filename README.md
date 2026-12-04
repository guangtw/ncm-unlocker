# NCM Unlocker

纯离线的网易云 `.ncm` 加密音频解密转换工具。**不需要网易云客户端、不需要联网、不需要登录**——
拿到一个 `.ncm` 文件，双击运行，直接还原成 MP3/FLAC 等可用音频。

[![Build Windows exe](https://github.com/guangtw/ncm-unlocker/actions/workflows/build.yml/badge.svg)](https://github.com/guangtw/ncm-unlocker/actions/workflows/build.yml)
[![Release](https://img.shields.io/github/v/release/guangtw/ncm-unlocker?color=ff4757)](https://github.com/guangtw/ncm-unlocker/releases/tag/v1.0.0)

---

## 主要思路

`.ncm` 并不是"真加密"，而是一层**容器包装**：网易云客户端并没有把密钥藏在云端或服务器里，
而是把解密所需的全部材料**放进了文件自己的头部**。客户端的角色只是"读出来、算一遍"。

因此逆向的核心问题只有一个：**把客户端那遍计算，在文件本地复现出来。**

我们做了三件事：

1. **静态逆向了客户端的解密代码路径**（`cloudmusic.dll`），看清数据从文件头到音频输出的完整流向；
2. **把路径上每个函数复现为独立的纯 Python 实现**，逐环节与客户端运行时行为对照验证；
3. **发现全部密钥材料都来自文件自身**——这就是"纯离线"成立的根本原因：
   不需要客户端、不需要网络、不需要知道账号，任何一台机器上拿到文件就能解。

一个直观的类比：`.ncm` 像两层嵌套的锁，而**两把钥匙都装在信封里**（文件头部）。
客户端只是负责拆信封；拆开后，锁对它不再是秘密。

## 网易 .ncm 解密算法路径

```
 .ncm 文件
 ├─ 魔数 "CTENFDAM" + 版本/长度字段
 ├─ block2 密文（0x80 字节）──────────────┐
 └─ 音频密文（封面图 + 加密音频流）        │
                                          │ ① 整块 XOR 0x64
                                          ▼
                              第一层密文：AES-128-ECB
                                          │ ② 解密（密钥为客户端内置固定串）
                                          ▼
              明文 = "neteasecloudmusic"(17B 标记) + prefix + R(80B)
                                          │ ③ 去标记/去填充 → payload = prefix + R
                                          ▼
              ④ 表扩展：RC4 风格置换洗牌 → 256 字节替换表 T（每文件唯一）
                                          │
                                          ▼
              ⑤ 音频流 = 密文 ⊕ keystream(T)   → 还原 MP3/FLAC
```

各步说明：

- **① 头部拆解**：文件头是固定魔数 `CTENFDAM`，其后紧跟一段定长密文块（block2）。
  客户端先对它整块异或 `0x64`，得到第一层密文。
- **② 第一层解密**：block2 是**标准 AES-128-ECB** 密文，密钥是客户端硬编码的 16 字符固定串。
  解密后得到三段拼接：17 字节应用名标记、每文件不同的 **prefix**（16~19 位）、
  以及 80 字节的 **R**（同账号所有文件相同，属账号/设备级材料）。
- **③ 提取种子**：去掉标记与 PKCS#7 填充，`prefix + R` 就是后续一切计算的"种子"。
  **种子完全来自文件本身**——prefix 逐文件变化、R 随账号变化但都写在文件里，
  所以离线解密天然支持任意文件、任意账号。
- **④ 表扩展**：种子送入一个置换函数：先初始化 256 字节恒等表，再执行 256 轮
  「取种子字节 + 上轮结果 + 当前表值 → 交换表中两项」的洗牌（RC4 KSA 族、带链式进位），
  产出该文件唯一的替换表 T。这是一个**纯函数**：只依赖种子，不依赖任何全局状态。
- **⑤ 音频解密**：音频体不是整段 AES，而是**逐字节异或**。keystream 由 T 三级查表生成
  （`r9=(p+1)&0xff; A=T[r9]; B=T[(r9+A)&0xff]; ks=T[(A+B)&0xff]`），
  与密文逐字节异或即还原音频；音频起点通过扫描 ID3 头签名定位（兼容无封面的文件）。

用一段代码概括整条链路：

```python
block2  = bytes(b ^ 0x64 for b in file[0xE:0xE+size])          # ①
dec     = AES_ECB_decrypt(block2, b"hzHRAmso5kInbaxW")          # ②
payload = strip_pkcs7(dec)[17:]                                 # ③  prefix + R
T       = rc4_style_shuffle(payload)          # ④  256 字节替换表
audio   = xor keystream(T) against ciphertext                 # ⑤
```

## 验证

每一环都做了**三方交叉验证**，不依赖单一来源：

- 与客户端**运行时内存捕获**（frida）逐字节对照：block2、AES 明文、T 表全部一致；
- 与历史独立实现输出的 MP3 **逐字节一致**（5/5 样本）；
- `ffprobe`/`ffmpeg` 真实解码验证：时长、码率、格式全部正确。

逆向过程中还纠正了两个早期误判（DLL"自修补"实为节偏移换算错误；
T 表函数"依赖全局状态"实为纯函数），最终结论以磁盘字节静态分析 + 运行时对照为准。

## 快速开始

**下载**：[Releases → v1.0.0 → `NCM Unlocker.exe`](https://github.com/guangtw/ncm-unlocker/releases/tag/v1.0.0)
（单文件 62MB，已内置 ffmpeg 与 VC 运行时，拷到任意 64 位 Win10/11 双击即用，零安装）。

![SmartScreen 处理指引](docs/install-guide.png)

> 安装/运行只有两道系统询问：**下载时「删除」旁箭头 →「仍然保留」**；
> **运行时「更多信息」→「仍要运行」**。见上图①②。

**使用**：拖入 `.ncm` 文件 → 选输出格式（默认原格式零损耗直通）→ 开始转换。
输出默认写入**桌面**，可用原生对话框随时更换文件夹。

> 首次运行若遇 Windows SmartScreen 提示：点「更多信息」→「仍要运行」。
> 这是所有未代码签名 exe 的通用行为，源码完全开放，可核对或自行重建。

## 功能

- **批量拖放**：多文件队列、自动去重、并发处理、失败重试、随时停止
- **输出格式**：原格式（零损耗）/ MP3 / FLAC / WAV / M4A / OGG（内置 ffmpeg 转码）
- **输出位置**：默认桌面；同名覆盖或自动重名可选
- **纯本地**：全程无网络请求，文件不出本机
- **单实例、端口冲突自愈**：多开自动复用，端口被占自动更换

## 从源码构建

双击 `build_exe.bat` 一键构建（自动装依赖、下载内置 ffmpeg、产出 `dist\NCM Unlocker.exe`）；
或手动：`pip install -r requirements.txt && pyinstaller NCM_Unlocker.spec`。
推送 `v*` 标签也会触发 GitHub Actions 自动构建 Windows exe。

## 项目结构

```
├── app.py            入口：本地 HTTP 服务 + 原生窗口（pywebview，缺失回退浏览器）
├── core.py           解密核心算法 + ffmpeg 转码 + 目录/对话框（可独立 import）
├── web/              前端：暗色玻璃拟态界面（原生 HTML/CSS/JS，无构建步骤）
├── NCM_Unlocker.spec PyInstaller 单体 exe 配置
├── build_exe.bat     一键构建脚本
├── test_api.py       13 项 API 端到端测试
└── .github/workflows CI 自动构建
```

## 音档覆盖矩阵（2026-12-04 实测）

| 下载音档 | 内层编码 | 规格 | 解密还原 | 转码 | 通用播放器 |
|---|---|---|---|---|---|
| 标准 / 极高 | MP3 | ~320kbps | ✓ | ✓ | ✓ |
| 无损 / 高解析度无损 | FLAC | 16/24bit | ✓ | ✓ | ✓ |
| 高清臻音 | FLAC | 96kHz/24bit | ✓ | ✓ | ✓ |
| 超清母带 | FLAC | 192kHz/24bit | ✓ | ✓ | ✓ |
| 沉浸环绕声 | FLAC | 44.1kHz/16bit | ✓ | ✓ | ✓ |
| 臻音全景声 | **Audio Vivid (av3a)** | 12 声道对象音频 | ✓ 完整还原 | ✗ 无解码器 | 仅支持 av3a 的客户端 |

容器层另支持 WAV/OGG/M4A/裸 MP3 等（合成 5 容器测试 5/5 逐字节还原），
未知容器有 ffmpeg 探测兑底。

## 已知限制

- 仅支持 version `0x7001` 的 `.ncm`（当前主流格式）；其他版本会给出明确错误提示
- **臻音全景声 = Audio Vivid（av3a，国产沉浸音频标准）**：解密/还原完全正常
  （容器+元数据完好），但 ffmpeg/主流播放器无 Audio Vivid 解码器 →
  该档转码不支持（工具会给出明确提示），原格式输出可用支持该编码的客户端播放
- 有损格式（MP3/M4A/OGG）为二次编码；追求音质请选「原格式」或 FLAC/WAV
- 未代码签名：首次运行需过 SmartScreen（下载「仍然保留」→ 运行「仍要运行」，见开头指引图）
- 关闭窗口即彻底退出进程；若极端情况卡死，可用任务管理器结束
  `NCM Unlocker.exe`（或 `taskkill /F /IM "NCM Unlocker.exe"`）

## 许可

本工具源码以 MIT 许可发布；发行版捆绑的 FFmpeg 为 GPL，以独立进程方式调用，
详见 [LICENSE](LICENSE) 与 [LICENSES.txt](LICENSES.txt)。
解密仅用于用户本地持有文件的格式转换，请遵守当地法律与版权方条款。