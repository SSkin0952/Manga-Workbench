# MangaWorkbench

离线漫画原件处理工作台与桌面阅读器。把 ZIP 分组、解包、图片转 WebP、合卷、拆卷、重新打包和阅读放进同一个项目。

**处理前预览，原件始终保留，成品验证后发布。** 不会执行旧解包脚本中“解压后删除 ZIP”的行为。处理失败可以继续任务，已有成品不会被覆盖。

## 本机启动

双击根目录的 **启动工作台.cmd**，本机优先打开 `dist/MangaWorkbench/MangaWorkbench.exe` 免安装版，无需另装 Python。可分发的目录压缩包为 `dist/MangaWorkbench-windows.zip`，需完整解压后运行，不能单独移动 EXE。

当前本机副本也附有被 Git 忽略的 `_runtime/PIL`，可用已安装的 Python 3.10+ 执行 `python run.py` 启动源码版。运行依赖与构建产物不随源码提交。

从 GitHub 获取源码后，在安装了 Tk 的 Python 3.10+ 环境中运行：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe run.py
```

Windows 官方 Python 通常自带 Tk；Linux 需要发行版提供的 Tk 包。桌面界面主要面向 Windows，核心处理引擎也可独立使用。

## 推荐工作流

1. 选择原件目录或单个 ZIP / CBZ，可选外接硬盘上的目录。
2. 分别选择**成品目录**与**工作目录**。它们必须互不包含，且放在原件目录之外。
3. 选择处理模式和图片策略，可叠加前缀分类、数字卷合并、按页数或体积分卷。
4. 点击“预览处理计划”，核对书名、卷序、页数和非图片项提示。
5. 点击“执行已预览计划”。完成后点击“阅读成品”打开封面书架。

建议目录关系（源码与个人漫画分开）：

```text
MangaWorkbench/          源码仓库
MangaWorkbenchData/     单独选择的数据根目录
  originals/            原件，只读使用
  exports/              已校验成品
  workspace/jobs/       任务记录、页图缓存、页序映射、日志
```

首次默认成品与工作目录位于用户主目录的 `MangaWorkbenchData`，可以改到容量更大的硬盘。运行配置、封面缓存、阅读进度放在 Windows 的 `%LOCALAPPDATA%/MangaWorkbench`；环境变量 `MANGA_WORKBENCH_HOME` 可替换配置根目录。

## 功能与规则

| 模式 | 行为 |
| --- | --- |
| 完整工作流 | 扫描 → 可选合卷 → 转换 / 保留 → 可选拆卷 → 分类导出 → 校验 |
| 前缀分组 | 将 `[作者] 书名.zip` 复制到成品目录的 `作者/`，原 ZIP 不动 |
| 解包 | 保留 ZIP 内目录及说明文件，解包到成品目录，原 ZIP 不动 |
| 图片转换 | 按自然页序转换，输出图片文件夹 / ZIP / CBZ |
| 数字卷合并 | `系列1`、`系列2`、`系列10` 按数字顺序合成 `系列`，支持 ZIP 和图片文件夹混合 |
| 拆卷 | 按页数、按成品实际体积，或同时限制；单页过大时明确失败 |
| 原样打包 | 保留文件夹中的文件及层级，不转换图片，输出 ZIP / CBZ |

图片支持 JPEG、PNG、WebP、BMP、GIF。普通扫描识别 ZIP / CBZ 和图片文件夹；目录兼含页图和章节子目录时作为一本递归收集。嵌套分类目录中的压缩包会继续扫描。必要时勾选“所选文件夹作为一本”明确边界。预览结果是执行依据。

转换、合卷、拆卷的页图成品仅包含图片，说明文件不会混入漫画页，预览会提示；需要原样保留说明文件时使用解包或原样打包。每卷页图从 `00001` 重新编号，页序映射记录原书、原路径、原页名、哈希、尺寸与目标卷页。

| 图片策略 | 适用情况 |
| --- | --- |
| 每张体积上限 | 默认 0.5 MB = 500,000 字节；先调质量，必要时缩小尺寸；满足上限的静态 WebP 可直接复用 |
| 指定质量 | 指定 1–100 的有损 WebP 质量，不保证体积上限 |
| 无损 WebP | 保留经 EXIF 方向校正后的像素与透明度，不保证体积上限；超过 WebP 尺寸限制时失败 |
| 保留原格式 | 复用原图片字节，重新排序 / 编号 / 打包 |

关闭“允许缩小尺寸”后，体积模式无法达标会失败。转换动态图片只取第一帧；保留原格式保留原始文件。WebP 编码时可能去除 EXIF / ICC 等元数据，像素无损不等于原文件字节不变。合并输出使用 ZIP_STORED，避免已压缩图片重复压缩，分卷体积按实际 ZIP 文件（含目录开销）校验。MB 均为十进制单位。

### 阅读器

封面书架支持 ZIP、CBZ、图片文件夹及分类目录；桌面常规为六列，左侧保留面板区域。实际阅读时图片以整个窗口居中并适应屏幕。支持上下 / 左右翻页、自动平滑翻页、可拖动进度条、名称 / 创建日期 / 大小升降序、手选目录与外接硬盘。

默认全屏，Esc 退出全屏，F11 切换全屏，Ctrl+O 返回书架；鼠标离开面板三秒收起，靠近左侧展开，手动收起后两秒内不自动展开。在“我的书架”中可导入旧阅读器的 `reader_settings.json`，迁移目录与阅读进度。

### 暂停、失败与恢复

“暂停任务”会等待正在处理的页完成，然后保存状态。在“任务记录 / 继续处理”中选中任务继续；也可载入 `workspace/jobs/<任务ID>/task.json`。工作目录含可复用页图，继续任务前不要清理。硬盘断开后先恢复原挂载路径，再继续。

继续时校验原件的路径、体积和修改时间，并校验已导出成品哈希；改变原件后应重新预览创建新任务。已发布成品若被改动会停止，不覆盖你的修改。源目录后来增加的新文件不会自动加入既有计划，应重新扫描。完成任务后，可自行归档或删除相应工作目录以释放缓存空间。

ZIP 成员路径、重名、加密和链接都会检查；默认最多 10 万条目、32 GiB 展开体积，图片单页最多 256 MiB / 1 亿像素。源码不包含漫画原件、个人设置或读取记录。

## 命令行

以下命令默认只预览；加 `--execute` 才处理。路径仅为示例：

```powershell
python run.py pipeline --input "E:\Comics\originals" --output "E:\Comics\exports" --workspace "E:\Comics\workspace" --merge --group --split-pages 100
python run.py pipeline --input "E:\Comics\originals" --output "E:\Comics\exports" --workspace "E:\Comics\workspace" --merge --group --split-pages 100 --execute
python run.py plan --input "E:\Comics\originals" --output "E:\Comics\exports" --workspace "E:\Comics\workspace" --save plan.json
python run.py run --plan plan.json
python run.py resume "E:\Comics\workspace\jobs\任务ID\task.json" --workers 4
python run.py reader --directory "E:\Comics\exports"
```

单独操作：`group` / `extract` / `convert` / `merge` / `split` / `pack`。例如 `convert ... --format folder --mode lossless --execute`；其余公共参数与 `pipeline` 相同。`--split-mb` 指单卷上限，`--max-bytes` 指单页上限，`--workers` 范围 1–32。

## 开发与发布

```powershell
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -v
python -m build
powershell -ExecutionPolicy Bypass -File scripts/build_windows.ps1
```

测试使用临时生成的图片和 ZIP，覆盖排序、转换、分卷实际大小、防覆盖、原件保留及断点恢复。GitHub Actions 对 Windows / Linux 运行核心测试和源码打包；手动 Windows 打包工作流生成可下载的免安装目录 ZIP。

代码结构及后续安卓适配见 [架构说明](docs/architecture.md)。准备 GitHub 首次提交前请阅读 [提交清单](docs/github.md)。代码采用 MIT 许可，Pillow 等第三方依赖保留各自许可。
