# XLine Rover Backend

这是划线小车 App 的 FastAPI + rclpy 后端。

Windows 上的独立 CAD 研发环境使用 `dev.ps1`，配置和命令见 [本地开发说明](docs/LOCAL_DEVELOPMENT.md)。

## 功能

- HTTP 接口：状态查询、平板底盘控制、喷码机控制、LN150 控制、规划与 Action 任务执行
- WebSocket：向 App 推送实时状态
- ROS2 接入：有 `rclpy` 时连接真实小车；开发机没有 ROS2 时仅提供不可控的离线状态

## Ubuntu 小车端启动

```bash
cd ~/xline_ws3
source /opt/ros/humble/setup.bash
source install/setup.bash
export XLINE_WS_ROOT=/home/qingz/xline_ws3

cd /path/to/test1/backend
python3 -m pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

部署到小车后由两个 systemd 服务分别管理 ROS2 运行层和 FastAPI：

```bash
sudo systemctl enable --now xline-ws3-runtime.service
sudo systemctl enable --now xline-app-backend1.service
```

当前部署只运行 ws3。`xline-ws3-runtime.service` 常驻管理底盘、定位、规划和喷码节点，
`xline-app-backend1.service` 通过 `Wants/After` 启动并等待运行层进程。运行层异常会自动重启，
FastAPI 保持在线并报告未就绪；重启 FastAPI 不会再结束 ROS2 硬件节点。

```bash
systemctl is-active xline-ws3-runtime.service xline-app-backend1.service
curl --fail http://127.0.0.1:8000/health
```

旧 cyg 服务保持禁用，`xline-backend-switch` 不再安装或使用。

后端仅在 SocketCAN `can0`（或显式配置的旧 USB2CAN）和
`differential_wheels_driver` 节点都就绪时开放非零速度控制。
手动速度发布到 `/tablet_cmd_vel`，由 `cmd_vel_mux` 输出最终 `/cmd_vel`。任务启动时先调用
`/plan_path`，再读取 `other/planned_results/planned_*.json` 并逐段调用 `/execute_plan`；取消或失败会停车。
最终底盘驱动和速度仲裁器不再设置固定线速度/角速度裁剪，轮驱协议边界为每轮 `500 RPM`，
指令断流 `0.5 s` 停车。App 的手动线速度默认值为 `0.10 m/s`、允许上限为 `1.00 m/s`，
角速度上限为 `0.40 rad/s`；
路径跟踪与施工任务按 `xline_ws3` 使用 `0.10 m/s` 上限。方向遵循 REP-103：正线速度前进、
正角速度左转，后端不再叠加电机极性反向。

`XLINE_USE_TOTAL_STATION=true` 时使用 `system_test.launch.py enable_hardware:=true`。
默认无全站仪模式使用 `trajectory_painter` 的常驻底层 launch，并额外常驻启动规划器和
`base_controller_node`；不会为每个 App 任务反复启动 `shape_painter` 进程。

`XLINE_WS_ROOT` 必须指向 `xline_ws3` 工作区；规划器用它解析 `cad`、可视化和
`other/planned_results` 等相对路径。后端只读取该 ROS2 工作区，不会修改其中源码或安装文件。

## 智能助手配置

API Key 只保存在小车端，不要写入 Flutter 源码或 APK：

```bash
mkdir -p ~/.config
cp ~/xline_app_backend1/xline-agent.env.example ~/.config/xline-agent-ws3.env
chmod 600 ~/.config/xline-agent-ws3.env
nano ~/.config/xline-agent-ws3.env
```

修改配置后重启后端。智能助手会显示每次请求的输入、输出和总 Token；移动、任务、LN150 与喷码操作必须在 App 内二次确认。
默认提供商为 DeepSeek，环境文件使用 `DEEPSEEK_API_KEY` 和 `DEEPSEEK_MODEL`；切换提供商时使用对应的
`<PROVIDER>_API_KEY`、`<PROVIDER>_MODEL`，也可以在 App 设置页保存配置。

DeepSeek 的基础模式和进阶模式默认均使用 `deepseek-chat`。App 设置中的“CAD 规划模型”默认也为 Chat，
可显式选择 Reasoner 用于 CAD 构造规划；聊天、意图复核和修改解析仍使用常规模型。后端环境配置可使用
`DEEPSEEK_CAD_PLANNING_MODEL=deepseek-reasoner`，用户设置通过 `/api/agent/config` 的 `cad_planning_model`
字段保存。此选项不会绕过几何验收或增加自动修复次数。

此版本只支持 `printer_center`。API 和 Agent 不会把 `left`、`right` 或 `all`
作为真实喷头提供。`enabled` 表示允许发送喷码命令，`auto_connect` 表示是否自动连接，
两者不能混为同一个开关。
`printer_ready` 还要求 `/printer_status` 在 5 秒内更新。测试喷墨和基础模式持续喷墨在发送
`simulate` 后最多重试 3 次，只有 `device_state == 1` 且 `print_count` 增长才判定真实触发成功。
部分固件不提供打印计数时，按 ws3 实机记录间隔 `0.3 s` 发送两次软件触发，并显示“已触发·待确认”，
不能把命令提交成功标成已确认出墨；停止、断连或取消会阻止尚未发送的后续触发。

用户在基础模式主动开启喷墨后，正常 AI 运动完成只发布零速度并清理运动状态，不改变喷墨开关，
因此可以连续提交多次运动。急停、控制租约超时、App 断连、运动执行异常或用户明确停止仍使用
fail-safe，同时停车并发送 `stop_print`。

当前 `xline_ws3` 已提供 CAD 规划 `/plan_path` 和执行 `/execute_plan`，因此进阶模式走版本化 JSON 图纸的
规划执行链。文档中预留的直接 `shape_painter` Action 尚未实现，后端不会伪装或反复拉起该接口。

图纸编辑接口：`GET /api/drawings/{file_name}` 返回 `planned_paths` 和米制 `segments`，供 App 图纸编辑器
加载已有图元；`POST /api/drawings/save` 接收 `segments`。编辑已有图纸时同时传入 `overwrite: true` 和
`file_name`，后端会沿用原图纸基名创建新版本并返回新的 `file_name`，原版本保留不覆盖。

App 连接地址示例：

```text
http://小车IP:8000
ws://小车IP:8000/ws/status
ws://小车IP:8000
```

如果使用当前 Flutter App 的 ROS Bridge 配置页，可以把 IP 填小车 IP，端口填 `8000`。后端根路径 WebSocket 已兼容 App 发送的 ROS Bridge 风格 JSON。

## 主要接口

- `GET /health`
- `GET /api/status`
- `POST /api/cmd_vel`
- `POST /api/printer/quick_command`
- `POST /api/printer/set_active`
- `POST /api/ln150/command`
- `POST /api/mission/control`
- `GET /api/logs`
- `WebSocket /ws/status`
- `WebSocket /` 或 `/ws/rosbridge`

## 原生约束求解器对照试验

复用已有 SolveSpace 隔离 worker，单独安装 Python 绑定，不修改主 `test` 环境。在后端目录运行：

```powershell
.\scripts\setup_native_solver.ps1
& "$env:USERPROFILE\Softwares\miniconda\envs\test\python.exe" -m scripts.compare_constraint_backends
```

安装固定版本 `slvs==3.2` 到 `.local-dev/native-solvespace`。比较程序自动在自身进程中设置原生解释器，生成独立目录内的 `summary.json` 和 `results.json`；不调用模型或硬件。每个案例的完整计划见 `evaluations/fixtures/native_backend_comparison.json`。

服务自动发现上述仓库内安装目录；其他安装位置使用 `XLINE_SOLVESPACE_PYTHON`。自然语言模型的后端字段统一归为 `auto`，模型不能覆盖部署选择。默认自动路由仅将全部约束为圆的同心／圆心距离的批次交给可用的 SolveSpace；其他图元、其他约束和混合批次保留内置路径，不拆分共享对象的混合关系。未安装 SolveSpace 时使用内置路径并在报告中记录 `solvespace_unavailable`；原生执行失败不会偷偷改用内置重试。`selection_reason` 记录实际选择原因。

进程中显式设置 `XLINE_CONSTRAINT_BACKEND_AUTO=builtin|solvespace|planegcs` 仍覆盖自动路由，直接构造 IR 的显式后端同样保留原语义。部署应运行安装脚本并检查求解报告；不持久修改系统环境。

命名圆的明确半径、固定圆心、同心及中心距离共用来源事实视图：支持逐个定义、名称与尺寸的分别列举，以及同句内有明确前项的省略主语；在能唯一绑定已有圆步骤时，将原文固定坐标传入工具参数，将关系编译到已有约束。完整来源确定的移动范围优先于模型自拟的目标/参考方向；执行后仍独立测量，并将对象及关系证据写入要求账本。不会生成缺失图元、猜测同半径对象绑定或忽略未消费的原文。已解析的本句指代复用于会话引用检测，历史指代仍需查找。

创建入口与来源验收共享命令前缀；联合固定声明先于单个对象的后缀消费，保证更换名称或调整声明顺序不改变覆盖结论。已注册名称的圆半径修改复用既有逻辑对象选择器；名称缺失或重名继续澄清，原有空间选择与画布选择保留。

SolveSpace 对仅含同心/中心距的多约束组进行联立求解；其他混合约束仍逐条处理，尚非完整草图联立能力。等宽高明确报告 `builtin_fallback`；端点重合仍由内置后端处理。对照中的双距离问题具有解析见证解，可用于比较联立与逐条求解。PlaneGCS 0.9.6 要求 Python 3.12 及以上，现有 Python 3.11 环境不安装它。

中心组的首次原生求解若失败且输入共线，允许仅对自由圆心使用非共线初值重启同一问题一次，固定点不变；`initialization_attempts` 保留各次结果。最终作用域、全部约束残差与来源验收仍须通过，不能把重启视为满足需求的证据。

导入层角色别名在解析前复用 `ROLE_TO_PATH_SEMANTIC` 归一化。HATCH 的多段线边界复用已有 bulge→圆弧／直线转换；默认仍为参考，显式图层覆盖政策保留。圆弧数学转换委托现有 ezdxf，正负 bulge 均按规范化逆时针弧保留实际曲线，不把弦当成曲线。复杂 edge-only HATCH 边界仍不在本次范围。

评测规则修正不计为生成能力提升：`report_business_acceptance_v2` 默认输出独立 `business-results-v2.1.json`，补核 no-op 候选证据冲突和有限正半径；`--rule-version v2` 仅用于明确的历史重放。旧 v2 函数和已保存成绩保留。历史状态汇总脚本仅列出未运行语料，不再预填通过；记录回放收集器逐条报告损坏／缺失记录，平移评测同时检查非坐标属性与完整图元清单。

曲线数学复用现有 ezdxf 与 SciPy：Bézier／B样条共用求值，显式节点、权重、周期控制点包装及闭合政策保留；既有 vertices／fit_points 折线路径优先政策不在此处改成插值算法。复合路径仍使用原有均匀采样与1000点预算，但以每个节点区间的 Bernstein 控制包络核对同一批输出弦的误差；圆弧使用弓高。原生圆、圆弧、椭圆和正权重样条预览采用同一0.2毫米精度与控制包络细分，上限4096区间加终点，不将复合路径预算套给200米原生圆。浮点包络不是形式化区间算术证明；独立几何测试和来源验收仍保留。非正权重、无法证明连续或超预算的样条离散明确失败，不伪造低精度路径。

控制点来源验收复用已有预览意图分离与创建前缀，支持“依次为／按顺序是”等明确点列连接词及点间标点。只有完整解析的点、阶数、闭合与单位可形成证明；未知几何后缀、多对象组成和错误控制点不会因去除预览意图而通过。该衔接不修改几何或替代完整来源覆盖。

明确坐标的直线接 Bézier 开放路径、分号分隔的独立矩形／原生控制点曲线，复用现有单对象验收和曲线求值形成逐部件来源证明；完整证明同时供最终来源验收使用，未知条款继续待核验。连接路径兼容单条采样多段线与分开的原生线／曲线，检查完整链、端点、偏差及长度；位置关系使用实际预览曲线而非控制多边形范围。单数“当前整条曲线／这条贝塞尔曲线”在当前版本中匹配唯一可见样条图元，多条时澄清，画布点选优先；绕原点旋转通过现有编辑合同与旋转执行器传递，版本身份、其他图元保持与保存回读检查保留。
