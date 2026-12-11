# MangaWorkbench

[![CI](https://github.com/SSkin0952/Manga-Workbench/actions/workflows/ci.yml/badge.svg)](https://github.com/SSkin0952/Manga-Workbench/actions/workflows/ci.yml)

离线漫画处理工作台与桌面阅读器，支持从原件整理、图片转换到成品阅读的完整流程。

Android 阅读端位于 [`apps/android`](apps/android)，可直接读取 ZIP、CBZ 和图片文件夹，支持三列封面书架、文件名搜索和阅读进度。

处理前预览卷序和页数，处理后校验成品；原件始终保留，任务支持暂停与继续。

## 功能

| 功能 | 说明 |
| --- | --- |
| 原件整理 | 扫描 ZIP、CBZ 和图片文件夹，按 `[前缀]` 分类导出 |
| 图片转换 | 转换为 WebP，支持体积限制、指定质量、无损和保留原格式 |
| 合卷与拆卷 | 按数字卷序合并，按页数或成品体积分卷 |
| 解包与打包 | 导出图片文件夹、ZIP 或 CBZ，支持原样保留说明文件 |
| 任务管理 | 预览计划、显示进度、暂停恢复、记录原页与成品页的对应关系 |
| 漫画阅读 | 封面书架、排序搜索、全屏阅读、平滑翻页、自动播放和进度拖动 |

工作台与阅读器提供独立启动入口，可以分别打开。工作台中也可通过“打开阅读器”或“阅读成品”进入阅读。

## 安装与启动

### PC 端

要求 Python 3.10+ 和 Tk。桌面端主要面向 Windows；核心处理引擎支持独立运行。

以下为 Windows PowerShell 命令：

```powershell
git clone https://github.com/SSkin0952/Manga-Workbench.git
cd Manga-Workbench
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe run.py
```

安装完成后，按需选择根目录中的启动入口：

| 入口 | 用途 |
| --- | --- |
| `启动工作台.cmd` | 打开漫画处理工作台 |
| `启动阅读器.cmd` | 直接打开漫画阅读器，无需先启动工作台 |

Windows 官方 Python 通常附带 Tk；Linux 环境需另外安装发行版提供的 Tk 包。安装后的 GUI 命令分别为 `manga-workbench-gui` 和 `manga-reader`。

使用 Windows 免安装包时，完整解压 `MangaWorkbench-windows.zip`，再选择其中的 `启动工作台.cmd` 或 `启动阅读器.cmd`，保留同目录下的依赖文件。直接运行 `MangaWorkbench.exe` 默认打开工作台。构建方法见 [开发指南](CONTRIBUTING.md)。

### Android 端

支持 Android 8.0+，无需 Python。安装 APK 后，通过系统文件选择器授权漫画目录；搜索支持当前目录及子目录的 ZIP / CBZ 文件名，不区分大小写并忽略首尾空格，点击结果直接阅读。

Android 源码、构建命令和安装说明见 [Android 阅读器](apps/android/README.md)。漫画转换、合卷和拆卷由 PC 工作台完成。

## 快速使用

1. 选择原件目录或单个 ZIP / CBZ 文件，支持外接硬盘。
2. 设置独立的成品目录和工作目录，均放在原件目录之外。
3. 选择图片策略，以及分类、合卷或分卷选项。
4. 点击“预览处理计划”，核对书名、卷序和页数，再执行任务。
5. 完成后点击“阅读成品”进入封面书架。

工作目录保存任务记录和可复用页图，任务恢复前请保留。已有成品使用新名称导出；恢复任务时，已被修改的成品不会被覆盖。

### 阅读快捷键

| 按键 | 操作 |
| --- | --- |
| 方向键 | 翻页 |
| 空格 | 开启 / 关闭自动翻页 |
| F11 | 切换全屏 |
| Esc | 退出全屏 |
| Ctrl+O | 切换书架与阅读视图 |

## 命令行

```powershell
python run.py pipeline --input "E:\Comics\originals" --output "E:\Comics\exports" --workspace "E:\Comics\workspace" --merge --split-pages 100
```

此命令仅预览处理计划，添加 `--execute` 后执行。完整操作、图片策略及恢复命令见 [使用指南](docs/usage.md)。

## 文档

- [使用指南](docs/usage.md)：处理规则、目录配置、命令行与任务恢复。
- [架构说明](docs/architecture.md)：模块边界、数据契约与扩展方向。
- [开发指南](CONTRIBUTING.md)：开发环境、测试、打包与贡献约定。

## 许可

项目代码采用 [MIT License](LICENSE)。第三方依赖遵循各自许可。
