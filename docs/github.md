# GitHub 提交与发布

本项目可以初始化成本地 Git 仓库，再自行连接 GitHub。不要把个人漫画和转换缓存放进源码提交。

首次提交前：

- 运行单元测试并在工作台用少量样本预览 / 转换 / 阅读。
- 用 `git status --short --ignored` 检查 `_runtime`、虚拟环境、成品、缓存和个人配置确实被忽略。
- 检查 README、截图及日志中没有你的私人路径或漫画内容。
- 确认 MIT 许可符合你的发布意图；第三方 Pillow 许可在分发运行包时随其安装内容保留。
- 设置 GitHub 仓库地址后再推送，不需要上传旧工具副本或个人漫画来演示。

```powershell
git add .
git commit -m "Initial MangaWorkbench desktop workflow and reader"
git remote add origin https://github.com/YOUR_NAME/MangaWorkbench.git
git push -u origin main
```

`ci.yml` 验证源码；`windows-release.yml` 在 Actions 中手动运行，产出 `MangaWorkbench-windows.zip` 构建附件，不自动公开创建 Release。审核后再把 ZIP 附到正式 Release。免安装包包含 Python / Pillow 运行依赖，源码仓库只保存代码与配置。

仓库没有附带任何真实漫画。测试数据均在运行时合成。
