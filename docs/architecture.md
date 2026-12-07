# 架构说明

## 模块划分

```text
src/manga_workbench/
  cli.py                 命令行入口
  paths.py               配置与缓存位置
  core/
    ordering.py          自然排序与兼容文件名
    archives.py          ZIP 检查、解包、打包、校验与发布
    conversion.py        可在子进程执行的图片转换
    planning.py          只读扫描与处理计划
    workflow.py          任务编排、暂停恢复与结果发布
    reader_io.py         阅读器页序与图像加载
  desktop/
    app.py               工作台与阅读器入口
    reader.py            封面书架与阅读界面
    assets/app.ico       桌面图标
```

工作台与阅读器共用一个 Python 包，使用独立窗口。CLI 与 GUI 调用相同的处理计划和工作流接口。

Tk 主线程负责界面，扫描和工作流在后台线程执行，图片转换使用有界进程池。引擎通过事件通知前端进度，不依赖 Tk。

## 任务数据

每个任务使用独立 UUID，工作目录结构如下：

```text
jobs/<UUID>/
  task.json              计划、状态、原件快照与结果
  events.jsonl           过程事件
  pages/<book-id>/       可复用页图及逐页元数据
  maps/<book-id>.json    原页与成品页映射
```

`task.json` 使用 schema=1。任务状态由 `planned` 进入 `running`，最终为 `completed`、`paused` 或 `failed`。

恢复时重新检查源文件快照和成品哈希，复用已完成页。原件快照记录路径、体积和修改时间，逐页处理另记 SHA-256。新增源文件需要重新生成计划。

## 结果发布

成品先写入目标磁盘同目录下的任务专属暂存项，经校验后发布。页图压缩包检查 CRC 和图片有效性；原样分组副本核对哈希。

任务记录先保存发布意图，再执行发布，便于中断后识别已发布分卷。同一任务用进程锁防止重复运行；不同任务应使用独立成品目录。

引擎保留原件，不覆盖已有成品，不自动清理工作缓存。解包和原样打包可保留说明文件，转换、合卷和拆卷仅导出图片。

## Android 扩展方向

本仓库当前提供 PC 工作台与阅读器。Android 端作为独立应用规划，建议使用 Kotlin / Compose，通过 Storage Access Framework 访问目录及 USB 存储。

可共享页序规则、合成测试样本和 JSON 数据契约。手机端使用 URI 管理文件，原生实现封面网格、排序、阅读进度与翻页。大型处理由 PC 完成，手机读取成品 ZIP / CBZ；需要移动端处理时，再实现遵循同一规则的引擎。
