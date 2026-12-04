# NCM Unlocker · 网易云 .ncm 音频解密转换

纯离线、零安装、文件不出本机的 .ncm 加密音频解密转换工具。
基于 2026-12-04 完成的完整逆向工程（5/5 样本逐字节验证）。

## 快速开始（任何人拿到就能用）
**双击 `NCM Unlocker.exe`** —— 无需安装 Python、无需 ffmpeg、无需网易云客户端。
所有依赖（解密库、ffmpeg、VC 运行时）已内置于单个 exe。

拖入 `.ncm` 文件 → 选输出格式 → 点「开始转换」→ 完成。

### 分发须知
- **单文件绿色版**：`dist/NCM Unlocker.exe` 拷到任何 64 位 Windows 10/11 即可运行。
- **SmartScreen 提示**：未购买代码签名证书时，首次运行 Windows 可能提示
  「已保护你的电脑」→ 点「更多信息」→「仍要运行」。这是对所有未签名 exe 的通用行为。
- **杀毒软件**：PyInstaller 打包的 exe 偶有误报，属已知现象；
  源码完全开放（本目录），可自行核对或用 PyInstaller 自行重建。
- **WebView2**：Win10/11 系统自带；若极端缺失，程序自动回退到系统默认浏览器（Edge）。

## 功能
- **批量拖放**：一次拖入多个 .ncm，自动去重、跳过非 .ncm 文件
- **输出格式**：原格式（零损耗直通）/ MP3 / FLAC / WAV / M4A / OGG
  - 同格式直通 = 零损耗；异格式经内置 ffmpeg 转码
- **输出位置**：默认桌面（符合习惯），原生文件夹对话框随时更换；同名覆盖/自动重名可选
- **队列管理**：并发 2、逐项状态、失败重试、随时停止、单实例防多开
- **隐私**：所有处理 100% 本地，无任何网络请求（界面右上角有标识）

## 运行要求
| 项目 | 要求 |
|---|---|
| 操作系统 | 64 位 Windows 10 / 11 |
| Python | ❌ 不需要（已内置） |
| ffmpeg | ❌ 不需要（已内置 essentials 构建） |
| 网易云客户端 | ❌ 不需要（纯离线算法） |
| 其他 | 无 |

## 算法（纯离线，已验证）
```
.ncm → [0xE..+size] XOR 0x64 → AES-128-ECB(key="hzHRAmso5kInbaxW")
     → "neteasecloudmusic" || prefix || R → 去 padding → payload
     → T 表扩展（RC4 风格置换，客户端 0xceb6a0 纯函数复现）
     → 扫描 ID3 头定位音频 → keystream XOR → 音频
```
验证：5/5 样本 ffprobe 通过 + 与独立实现输出逐字节一致。
详细逆向记录见 `../cloudmusic/RESEARCH.md`。

## 文件结构
```
ncm_converter/
├── dist/NCM Unlocker.exe   ← 分发产物（单文件，含一切依赖）
├── 启动NCM转换器.bat        ← 开发模式启动（源码运行）
├── app.py                  ← 入口：HTTP 服务 + 原生窗口
├── core.py                 ← 解密核心算法（可独立 import/CLI 使用）
├── NCM_Unlocker.spec       ← PyInstaller 打包配置
├── bundle/ffmpeg.exe       ← 内置 ffmpeg（gyan essentials 9.1, GPL）
├── web/                    ← 前端（暗色玻璃拟态主题）
├── test_api.py             ← API 端到端测试（13 项）
├── LICENSES.txt            ← 第三方组件许可证
└── README.md
```

## 从源码构建 exe
**方式一（推荐）：双击 `build_exe.bat`** —— 自动装依赖、下载内置 ffmpeg、生成图标、构建。

**方式二（手动）：**
```
pip install -r requirements.txt
python make_icon.py
pyinstaller NCM_Unlocker.spec --noconfirm
# 产物: dist/NCM Unlocker.exe
```

**方式三（CI）：** 推送 `v*` 标签或手动触发 GitHub Actions
（`.github/workflows/build.yml`），自动在 Windows runner 上构建并上传 artifact。

> 仓库不含 `bundle/ffmpeg.exe`（105MB 超 GitHub 单文件限制）与 `dist/`，
> 二者由构建脚本/CI 自动获取；成品 exe 经 GitHub Releases 分发。

## 已知限制
- 仅支持 version 0x7001 的 .ncm（当前网易云主流格式）；其他版本给出明确错误提示
- 有损转码（MP3/M4A/OGG 输出）为二次编码，追求音质请选「原格式」或 FLAC/WAV
- 未代码签名：首次运行需过 SmartScreen（见上）