# 呆啵宠物 · DyberPet

让喜欢的角色住进桌面。原生动画、养成、自由装扮、桌面陪伴与可选本地 AI。

简体中文 | [English](README_EN.md)

**R1 综合功能候选版** · [交付与验收 PR #106](https://github.com/clonetimer/DyberPet/pull/106)

R1 目前按该 PR 的实际合并状态交付。在合入前，直接下载 main 不包含完整 R1。通过 CI 的便携包仍是候选包，不是正式稳定版或签名安装程序。

## 开始使用

| 系统 | 入口 | 启动方式 |
| --- | --- | --- |
| Windows | [Windows 便携包工作流](https://github.com/clonetimer/DyberPet/actions/workflows/windows-portable.yml) | 下载已通过验收的 R1 工件，解压完整目录，运行 `DyberPet.exe` |
| Ubuntu 24.04 x86_64 / X11 | [Linux 便携包工作流](https://github.com/clonetimer/DyberPet/actions/workflows/linux-acceptance.yml) | 下载已通过验收的 R1 工件，解压内层 tar.gz，运行 `./DyberPetDesktop` |

**从 [R1 交付 PR](https://github.com/clonetimer/DyberPet/pull/106) 查找对应提交的最新通过版本**，不要把其他分支的绿色构建误认为 R1。Actions 下载有时包着内层 ZIP 或 tar.gz，需完整解压至个人可写目录，不要只复制 EXE。Windows 便携版不需要另装 Python；Linux 仍需相应系统库。工件有效期有限，下载前确认未过期。

首次启动可以选择基础角色。AI 是可选功能，不配置模型也能正常使用桌宠。

**新用户先读 [R1 中文使用指南](docs/r1-user-guide-zh.md)**（便携包内同名内容为 `R1_USER_GUIDE_ZH.md`）。

## 功能从哪里打开？

| 想做什么 | 功能入口 |
| --- | --- |
| 安装自己喜欢的原神等二创角色 | 系统 → 角色管理 → 添加角色 / 安装作者原画角色 |
| 更换衣服和饰品 | 右键桌宠 → 角色装扮；自定义原生角色可快速适配并预览标定 |
| 成长、专注与探索 | 右键桌宠 → 角色成长记录 / 自主探索与收藏 |
| 性格和自主行为 | 右键桌宠 → 角色情绪与行为 |
| 多角色同屏 | 右键/托盘 → 多角色陪伴 |
| 家具布置与伙伴互动 | 多角色陪伴 → 我的房间 → 进入观赏模式 |
| 聊天、本地模型、语音 | 角色助手；模型需在本机自行启动 |
| 屏幕分析和文件操作 | 完整助手 → 单次屏幕分析 / 启动应用 / 打开工作区 / 只读查看文件 |
| 减少桌面干扰 | 桌面陪伴模式中的固定栖息、极简、安静、鼠标穿透或 Windows 全屏避让 |

已有的喂食、背包、商店、计时和角色 MOD 仍保留。多角色小队为一位完整主角色和最多两位轻量陪伴角色；双击陪伴角色可将其设为主角色。

## 自定义角色与升级

- 支持原生主桌宠文件夹/ZIP、Codex 图集和 GIF/PNG 动作素材。入口见 [个人本地角色导入](docs/personal_character_install.md)。
- 角色模板不是已安装的美术素材。个人候选包不再附带 125 套低保真占位角色；用户按需安装有权使用的真实原画。来源见 [作者原画角色安装](docs/artist_original_sources.md)。
- 分层装扮适用于原生逐帧角色。自动几何建议必须预览确认，复杂姿态需要手动调整，不改写原始图片。
- 升级前退出程序，通过存档备份功能保存游戏数据，额外保留自定义 `res/role/` 和本地助手数据。详见 [升级和数据保护](docs/r1-user-guide-zh.md#8-数据保护与升级)。

## 重要边界

- 本地模型连接使用 OpenAI 兼容回环 HTTP 服务；支持的快捷地址不是预装模型。
- 截图必须逐次预览确认，桌面操作使用固定白名单与用户授权。不会自动监控屏幕或执行任意 Shell 命令。
- 独立 Live2D 尚未统一接入原生房间、多角色小队和换装。
- CI 虚拟机的短时性能验收不代表实体多屏、音频、GPU 或过夜运行已通过；真实二创角色美术仍需本机验收。
- [候选版验收与限制](docs/r1-release-candidate.md)

## 从源码运行（开发者）

建议 Python 3.11 独立环境。从 [R1 交付 PR](https://github.com/clonetimer/DyberPet/pull/106) 核对需要的分支与提交。

Windows：

```powershell
python -m pip install -r requirements-windows-portable.txt
python run_DyberPet.py
```

Ubuntu X11：

```bash
python -m pip install -r requirements-linux-portable.txt
python run_DyberPet.py
```

Linux 系统依赖、冻结构建及测试环境见 [Linux 验收](docs/linux_acceptance.md)；Windows 构建见 [Windows 便携打包](docs/windows_portable.md)。

## 更多资料

- [桌宠助手详细说明](docs/pet_assistant.md)
- [角色与模组合集](docs/collection.md) · [MOD 开发文档](docs/art_dev.md)
- [R1 开发追踪](docs/r1-desktop-companion.md) · [开发经验](docs/DEVELOPMENT_EXPERIENCE.md)
- [原 README、历史更新记录与开发入口（冻结快照）](https://github.com/clonetimer/DyberPet/blob/2dec46700d490c76bd609b90367f2d0f530717c3/README.md)

## 来源与致谢

本项目基于 [ChaozhongLiu/DyberPet](https://github.com/ChaozhongLiu/DyberPet)，保留 [GPL-3.0 许可](LICENSE)。[原项目官网](https://dyberpet.com/) 和原项目 Release 仅用于查看上游版本，不是本仓库 R1 候选包的下载入口。

- UI 重构基于 [Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets)，感谢作者 zhiyiYo。
- 原 Demo 部分素材来自 [daywa1kr/Desktop-Cat](https://github.com/daywa1kr/Desktop-Cat)。
- 早期动画逻辑参考 [yanji255](https://toscode.gitee.com/yanji255/desktop_pet/)，拖拽掉落参考 [WolfChen1996/DesktopPet](https://github.com/WolfChen1996/DesktopPet)。
- 第三方角色素材和语音遵循各自作者许可；程序许可不等于第三方素材的再分发许可。
