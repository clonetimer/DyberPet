# DyberPet R1 综合交付候选记录

**状态：工程候选，等待主干整合与看护侧合并。不是正式稳定版，不创建或宣称正式 tag。**

## 1. 候选范围

R1-A 至 R1-G3 包含本地 AI 助手、多模型角色路由、单次屏幕分析、受控桌面操作、成长探索、情绪自主行为、分层装扮、自定义原生角色快速适配、多角色同屏、房间家具与本地伙伴互动。R1-H1 增加 Windows/Linux 多角色性能与资源 soak。

## 2. 性能验收证据

前一阶段冻结候选 head：`2dec46700d490c76bd609b90367f2d0f530717c3`（H2 的原目标为 G 分支）；Windows/Linux 性能工件分别为 15270498659、15269993821。以下指标来自重新下载并读取的原始 JSON，不是本次 main-target 新提交的测量结果。Windows ZIP 的 `BUILD_INFO.json` 记录 PR merge build commit `a2a362ff8e27227f29056b35d49ed7ef5226ca4e`。

| 指标 | Windows Qt（60 秒） | Linux X11（90 秒） | 初始预算 |
|---|---:|---:|---:|
| CPU 单核占用 | 2.00% | 1.74% | ≤90% |
| RSS 增长 | +0.25 MiB | +0.27 MiB | ≤128 MiB |
| 小队 tick p95 | 0.256 ms | 0.242 ms | ≤20 ms |
| 陪伴帧绘制 p95 | 0.083 ms | 0.081 ms | ≤40 ms |
| 房间绘制 p95 | 1.216 ms | 0.945 ms | ≤60 ms |
| UI 定时延迟 p95 | 29.173 ms | 1.282 ms | ≤250 ms |
| 完成的伙伴互动 | 3 | 4 | ≥2 |
| 房间开关循环 | 3 | 3 | 3 |

两平台均通过缓存、资源预算及定时器释放检查。测试角色为 Kitty、ChrisKitty 原始默认帧临时副本和临时合成原生角色。CI 的 offscreen/X11 虚拟显示不是用户物理电脑的 GPU 或多屏性能结论；高帧数原神 MOD、长时间（2小时/过夜）和真实 DPI 仍须实机验证。

## 3. 自动化运行与候选包

- Desktop pet assistant：run `46163388438`，矩阵单测、Qt GUI 与 Windows soak 全部通过。
- Windows portable candidate：run `46163388482`，EXE 构建、文档随包与 smoke 通过。
- Linux X11 acceptance and portable candidate：run `46163388407`，真实 Qt/X11、90秒 soak、文档随包、冻结可执行文件与归档均通过。
- Doro standalone Live2D：run `46163388476`，安全回归通过。

临时 GitHub Actions 工件（有效期有限；以下为上一轮包含中文指南的 H2 冻结验收快照；本次 main-target 的新 CI 完成后以 PR 最新工件为准）：

- [Windows 便携包（约 108 MB，含 R1_USER_GUIDE_ZH.md）](https://github.com/clonetimer/DyberPet/actions/runs/46163388482/artifacts/15271035255)
- [Linux x86_64 便携包（约 114 MB，含 R1_USER_GUIDE_ZH.md）](https://github.com/clonetimer/DyberPet/actions/runs/46163388407/artifacts/15270667898)
- [Windows 性能报告 JSON](https://github.com/clonetimer/DyberPet/actions/runs/46163388438/artifacts/15270498659)
- [Linux 性能报告 JSON](https://github.com/clonetimer/DyberPet/actions/runs/46163388407/artifacts/15269993821)
- [真实房间窗口截图（X11）](https://github.com/clonetimer/DyberPet/actions/runs/46163388407/artifacts/15270048834)
- [真实伙伴互动截图（X11）](https://github.com/clonetimer/DyberPet/actions/runs/46163388407/artifacts/15269609237)

后续重新构建的工件可能具有新的 run/artifact ID；请以最新 PR 工作流和包内 `BUILD_INFO.json` 的 source commit 为准，不要把工件名或 PR 编号当作版本号。

构建脚本同时在候选包根目录提供 `BUILD_INFO.json`。
## 4. 明确未完成的实机验收

1. 用户真实 Windows 桌面、多显示器、不同 DPI、任务栏位置、休眠/唤醒。
2. 真实 GPU 环境、长时间 2小时/过夜运行、真实 1000+ 帧二创角色。
3. 用户自行安装的原神等角色的逐姿态换装美术验收。
4. 独立 Live2D 多角色/房间统一接入。
5. 真人用户可用性与无障碍评估。

## 5. 数据与版权边界

- 不随候选包分发未经核验的第三方原神角色图或语音包；用户自行导入的素材仍由用户负责确认使用权。
- 自定义角色素材放在 `res/role/`，升级前应备份；Windows 游戏存档位于便携目录 `data/`，Linux 游戏存档位于用户配置目录。
- 模型连接限定本机回环 HTTP 服务；本地服务仍可能自行记录请求。
- 屏幕分析需逐次预览确认；桌面操作仅固定白名单与用户授权工作区，无任意 Shell/脚本。

## 6. 主干整合状态

R1 前期采用逐阶段 PR 堆栈。综合交付 [PR #106](https://github.com/clonetimer/DyberPet/pull/106) 已将 base 改为 main（检查时基线 `7d9a740d1148a7e41015f7ebca69ffed41c5a14d`），此前冻结候选领先 162 个提交、落后 0 个。#99–#105 保留原阶段审查与证据，不自行关闭。等待 main-target 同一 head 全量 CI 和看护侧审查。不要将之前阶段的绿灯替代本次主干验收；不自行合并 main 或创建正式 tag。
