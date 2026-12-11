# 使用指南

## 目录与配置

原件、成品和工作目录相互独立。成品与工作目录不能位于原件目录内，也不能互相包含。

```text
Comics/
  originals/          原件
  exports/            已校验成品
  workspace/
    jobs/             任务记录、页图缓存、页序映射和日志
```

成品和工作目录默认位于用户主目录的 `MangaWorkbenchData`，可改到其他硬盘。Windows 配置、封面缓存和阅读进度位于 `%LOCALAPPDATA%/MangaWorkbench`；其他环境默认使用 `~/.local/share/MangaWorkbench`。环境变量 `MANGA_WORKBENCH_HOME` 可覆盖配置位置。

外接硬盘可用作原件、成品或工作目录。任务中断后，恢复原挂载路径再继续。

## 处理模式

| 模式 | 行为 |
| --- | --- |
| 完整工作流 | 扫描 → 可选合卷 → 转换 / 保留 → 可选拆卷 → 分类导出 → 校验 |
| 前缀分组 | 将 `[作者] 书名.zip` 复制到成品目录的 `作者/`，保留原 ZIP |
| 解包 | 保留压缩包内目录和说明文件，导出到成品目录 |
| 图片转换 | 按自然页序转换，导出图片文件夹、ZIP 或 CBZ |
| 数字卷合并 | 将 `系列1`、`系列2`、`系列10` 按数字卷序合为 `系列`，支持压缩包与图片文件夹混合 |
| 拆卷 | 按页数、成品体积或同时限制；单页超过上限时停止并提示 |
| 原样打包 | 保留文件及目录层级，不转换图片，导出 ZIP 或 CBZ |

扫描支持 ZIP / CBZ 和图片文件夹，图片格式包括 JPEG、PNG、WebP、BMP、GIF。目录兼含页图和章节子目录时作为一本递归收集；嵌套分类目录中的压缩包继续扫描。可勾选“所选文件夹作为一本”明确边界，执行前以预览结果核对。

转换、合卷和拆卷成品只包含图片，非图片项会在预览中提示。需要保留说明文件时，使用解包或原样打包。原样打包不保留空目录。

每卷页图从 `00001` 重新编号。页序映射记录原书、原路径、原页名、哈希、尺寸与目标卷页。

## 图片策略

| 策略 | 规则 |
| --- | --- |
| 每张体积上限 | 默认 0.5 MB，即 500,000 字节；先调质量，必要时缩小尺寸；符合上限的静态 WebP 可直接复用 |
| 指定质量 | 指定 1–100 的有损 WebP 质量，不保证体积上限 |
| 无损 WebP | 保留经 EXIF 方向校正后的像素及透明度，不保证体积上限；超过 WebP 尺寸限制时失败 |
| 保留原格式 | 复用原图字节，重新排序、编号或打包 |

关闭“允许缩小尺寸”后，体积模式无法达标会停止。转换动态图片只取第一帧，保留原格式则保留原始文件。编码可能去除 EXIF / ICC 等元数据；像素无损不等于原文件字节不变。

ZIP / CBZ 使用 ZIP_STORED，分卷体积包含压缩包目录开销，并在导出后核对实际大小。所有 MB 参数均为十进制单位。

## 阅读器

双击 `启动阅读器.cmd` 可独立打开阅读器；`启动工作台.cmd` 只打开处理工作台。两者共用同一套阅读设置和进度。

工作台中的“打开阅读器”和“阅读成品”打开独立阅读窗口。封面书架支持 ZIP、CBZ、图片文件夹和分类目录，常规为六列，左侧留出面板区域。实际阅读时图片以整个窗口居中并适应屏幕。

支持名称、创建日期、文件大小升降序排序，上下 / 左右翻页，自动平滑翻页和可拖动进度条。默认全屏，Esc 退出，F11 切换，空格切换自动翻页，Ctrl+O 切换书架与阅读视图。

输入搜索词时，除当前层的文件夹外，也会按文件名查找当前目录及子目录中的 ZIP / CBZ，不区分大小写。子目录压缩包在结果中显示所在文件夹，点击直接阅读；清空搜索恢复当前层书架。首次搜索在后台建立文件名索引，新增或改名文件后可点击“刷新书架”更新。

鼠标离开左侧面板三秒后收起，靠近屏幕左边缘展开；手动收起后两秒内不自动展开。“我的书架”提供 `reader_settings.json` 导入功能，用于迁移目录和阅读进度。

## 暂停与恢复

点击“暂停任务”后，等待正在处理的页完成并保存状态。在“任务记录 / 继续处理”中选择任务，或载入 `workspace/jobs/<任务ID>/task.json` 继续。

恢复前保留工作目录，已完成页图可校验后复用。恢复时检查原件路径、体积和修改时间，并检查已发布成品哈希。原件改变后应重新预览建立新任务；已修改的成品不会被覆盖。新增文件需重新扫描，不会自动加入已有计划。

任务完成且不再需要恢复时，可以归档或清理对应任务目录以释放空间。不要同时运行多个任务写入同一成品目录。

## 命令行

预览与执行工作流：

```powershell
python run.py pipeline --input "E:\Comics\originals" --output "E:\Comics\exports" --workspace "E:\Comics\workspace" --merge --group --split-pages 100
python run.py pipeline --input "E:\Comics\originals" --output "E:\Comics\exports" --workspace "E:\Comics\workspace" --merge --group --split-pages 100 --execute
```

保存计划后执行，或继续已有任务：

```powershell
python run.py plan --input "E:\Comics\originals" --output "E:\Comics\exports" --workspace "E:\Comics\workspace" --save plan.json
python run.py run --plan plan.json
python run.py resume "E:\Comics\workspace\jobs\任务ID\task.json" --workers 4
```

直接打开阅读器：

```powershell
python run.py reader --directory "E:\Comics\exports"
```

可独立使用 `group`、`extract`、`convert`、`merge`、`split`、`pack` 子命令，默认只预览，添加 `--execute` 才执行。公共参数如下：

| 参数 | 说明 |
| --- | --- |
| `--input` | 原件目录或 ZIP / CBZ |
| `--output` | 成品目录 |
| `--workspace` | 工作目录 |
| `--format` | `folder`、`zip` 或 `cbz`，默认 `cbz` |
| `--mode` | `size`、`quality`、`lossless` 或 `preserve`，默认 `size` |
| `--quality` | 指定质量模式下的质量值，默认 95 |
| `--max-bytes` | 单页体积上限，默认 500000 |
| `--no-resize` | 禁止缩小图片尺寸 |
| `--merge` / `--group` | 数字卷合并 / 前缀分类 |
| `--split-pages` / `--split-mb` | 单卷页数 / 体积限制，0 为不限 |
| `--single-book` | 所选文件夹作为一本 |
| `--workers` | 并发进程数，1–32，默认 8 |

原样打包、分组和解包使用保留原格式策略。使用 `python run.py <子命令> --help` 查看对应参数。

## 处理边界

压缩包检查成员路径、重名、加密和链接，默认限制 10 万条目及 32 GiB 展开体积。处理页图时，单页最多 256 MiB / 1 亿像素。加密压缩包需先解密。
