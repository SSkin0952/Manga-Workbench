# 开发指南

## 开发环境

克隆仓库后，在 Python 3.10+ 虚拟环境中安装开发依赖。Windows PowerShell 示例：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python run.py
```

桌面功能需要 Tk。核心引擎位于 `src/manga_workbench/core`，不依赖桌面界面。

## 测试

```powershell
python -m unittest discover -s tests -v
```

测试运行时生成临时图片和 ZIP，覆盖自然排序、转换、分卷体积、原件保留、防覆盖及恢复流程。测试数据不使用真实漫画。

需要桌面显示环境的集成检查单独运行：

```powershell
python scripts/smoke_gui.py
```

该检查会打开工作台和阅读器，并使用临时样本验证预览、转换、合卷、拆卷、跳页及退出全屏。

## 构建

源码分发包和 Python wheel：

```powershell
python -m build
```

Windows 免安装包（在已激活的开发环境中运行）：

```powershell
.\scripts\build_windows.ps1
```

输出为 `dist/MangaWorkbench/` 和 `dist/MangaWorkbench-windows.zip`。分发时保留整个目录及第三方许可文件。

GitHub Actions 的 `Tests and source packages` 工作流在 Windows / Linux、Python 3.10 / 3.12 上运行核心测试并构建源码包。`Build Windows portable package` 工作流可在 Actions 页面手动运行，生成 Windows ZIP 构建附件；正式版本通过仓库 Releases 分发。

## 贡献约定

- 保持 CLI 与桌面端共用处理引擎，界面通过事件接收任务进度。
- 保留原件，不覆盖已有成品；涉及处理规则或恢复逻辑的修改需补充相关测试。
- 行为或参数发生变化时，同步更新使用指南和相关文档。
- 提交说明应描述具体变化，并列出验证结果。
- 不提交漫画、个人配置、任务日志、缓存、密钥或本地运行依赖；相关目录由 `.gitignore` 排除。

模块划分与任务数据结构见 [架构说明](docs/architecture.md)。
