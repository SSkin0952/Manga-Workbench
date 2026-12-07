# 架构与迁移说明

## 模块边界

```text
src/manga_workbench/
  cli.py                 CLI 参数入口
  paths.py               配置 / 缓存位置
  core/
    ordering.py          自然排序与兼容文件名
    archives.py          ZIP 检查、解包、打包、校验、原子发布
    conversion.py        可在子进程执行的图片转换
    planning.py          只读扫描与明确的处理计划
    workflow.py          编排、暂停、复用、发布、任务记录
    reader_io.py         阅读器共享页序与图像加载
  desktop/
    app.py               工作台、任务记录、书架入口
    reader.py            现有 PC 阅读器迁移与集成
    assets/app.ico       桌面图标
```

Tk 主线程只负责界面，扫描和工作流在后台线程执行，图片转换使用有界进程池。引擎通过事件通知前端进度，不依赖 Tk。CLI 与 GUI 调用同一计划及工作流接口。

## 来源与变化

- 原 `Group_Zips_By_Prefix.bat` 的方括号前缀规则迁入计划层；移动原件改为校验后复制导出。
- 原 `Unzip_All_v2.bat` 改为安全解包，保留原 ZIP。
- 原 `Zip_Folder_Contents.bat` 的内容打包迁入引擎。
- 原 `merge_webp.ps1` 的同前缀数字卷规则迁入计划层，支持文件夹与压缩包混合，不仅限 WebP。
- 原 `jpg_to_webp.py` 的自然页序、500,000 字节目标、质量搜索及缩小流程迁入转换层，增加明确策略与任务记录。
- 原 `MangaReader` 的 PC 阅读器保留交互功能，路径、页序和读图逻辑统一；原工具和原阅读器均不就地修改。

## 任务持久化

工作目录下 `jobs/<UUID>/task.json` 保存 schema=1 的完整计划、状态、源文件快照、已发布结果及发布意图；`events.jsonl` 保存过程事件；`pages/<book-id>/` 保存可校验复用的页图和逐页元数据；`maps/<book-id>.json` 保存原页与成品页映射。

状态流：`planned → running → completed / paused / failed`。恢复重新检查源文件与成品，复用已完成页。成品首先在目标磁盘同目录创建任务专属暂存文件，经 CRC / 图片校验后再重命名发布。发布意图先保存，避免发布后中断造成重复分卷；同一任务用进程锁防止重复运行。不要同时启动多个任务写入同一成品目录。

原样解包 / 打包可保留说明文件；页图工作流只发布已识别图片。现阶段不保留 ZIP 内空目录作为打包结果要求，不执行原件删除或自动清理缓存，也不监视输入目录的实时变化。原件快照使用体积 / 修改时间检查，逐页处理另记 SHA-256；它不是对抗恶意伪造时间戳的文件审计系统。

## 安卓扩展路线

当前交付的是可用的 PC 工作台与 PC 阅读器，旧安卓工程尚未直接合入，也没有在此版本生成 APK。

建议后续在 `apps/android/` 放置独立 Kotlin / Compose 应用，保留同一仓库的产品规范、合成测试样本生成器和页序映射 schema。安卓通过 Storage Access Framework 选择目录 / USB 存储，使用 URI 而非 PC 路径；封面三列、自适应网格、排序、阅读进度、进度条与自动翻页由安卓原生实现。不要让安卓运行依赖 Windows 路径或 Tk 的 Python 代码。

大型处理优先在 PC 执行，手机读取成品 ZIP / CBZ；后续若需要手机端处理，再按一致的计划、排序和分卷规则实现移动引擎。可共享 JSON 数据契约，避免为了共享语言将整个 PC UI 强行移植。首阶段不引入本地 HTTP 服务、账户或云同步。
