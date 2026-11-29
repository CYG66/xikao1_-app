# 开源组件版本、许可证与实际分发风险

- 环境：`C:\Users\29924\Codes\poc-envs\opensource-312`，Python 3.12.16，Windows 10
- 记录方式：`importlib.metadata` 读取实际安装版本与元数据；包体大小为 `site-packages` 实际文件统计
- 重要：许可证判断以**实际安装版本、wheel 内容和上游项目**为准，不只看包名

## 1. 实际安装清单

| 组件 | 实测版本 | 元数据/上游许可证 | 安装体积 | 本轮用途 | 分发风险 |
| --- | --- | --- | --- | --- | --- |
| `planegcs` | 0.9.6 | LGPL-2.1-or-later；wheel 内含 LGPL 全文，注明含 FreeCAD 代码 | 1.0 MB | B 线整草图约束求解 | 中高：LGPL 动态/静态链接义务需法务确认 |
| `slvs` | 3.2 | wheel 分类器为 MIT；上游 SolveSpace 为 GPL-3.0 | 0.6 MB | 仅环境安装，未参与本轮实验 | 高：必须核实 wheel 内原生库的实际许可证与源码提供义务 |
| `numpy` | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | 19.7 MB | 数值数组 | 低 |
| `scipy` | 1.18.1 | BSD-3-Clause；wheel 内含 OpenBLAS 等第三方声明 | 83.4 MB | D 线曲线求值/优化 | 低-中：需随分发保留第三方声明 |
| `shapely` | 2.2.0 | BSD-3-Clause；GEOS 为 LGPL-2.1 | 1.5 MB | E 线平面多边形 | 中：GEOS LGPL 义务 |
| `networkx` | 3.7 | BSD-3-Clause | 6.9 MB | G1 图算法 | 低 |
| `ezdxf` | 1.4.5 | MIT | 14.5 MB | G2 DXF | 低 |
| `cadquery-ocp` / `OCP` | 7.8.1.1.post1 | wheel 元数据未声明许可证；上游 OCCT 为 LGPL-2.1 with OCCT exception | 121.4 MB | C 线精确几何 | 中高：必须补齐 OCCT 许可证与例外文本，确认动态链接/分发方式 |
| `vtk` (`vtkmodules`) | 9.3.1 | BSD-3-Clause | 39.6 MB | OCP 依赖 | 低 |
| `matplotlib` | 3.11.2 | PSF-based / BSD-compatible | 21.4 MB | OCP 依赖 | 低 |
| `pydantic` | 2.14.4 | MIT | 1.8 MB | 导入生产 `app` 做对照 | 低 |

项目原有核心依赖（未在本轮升级）：`ezdxf==1.4.2`、`numpy>=2.0,<3`、`scipy>=1.14,<2`、`networkx>=3.3,<4`、`shapely>=2.0,<3`。

## 2. 关键风险

### 2.1 PlaneGCS（LGPL-2.1-or-later）

- 实际 wheel 为编译扩展，内部来自 FreeCAD 的 PlaneGCS 代码；不是纯 Python 包。
- 若随桌面/服务端二进制分发，需要评估 LGPL 的源码提供、许可证文本、可替换/重链接义务。
- 本项目当前只在独立 POC 环境使用，未进入生产依赖；生产引入前必须由法务确认分发方式。
- 不应把 `planegcs` 的 `SolveStatus.Success` 当作验收；本项目已用独立残差复核。

### 2.2 OCP / OCCT（LGPL-2.1 with OCCT exception）

- `cadquery-ocp` 的 `METADATA` **没有** License 字段，`dist-info` 内也没有 LICENSE 文件；不能仅凭包名判断。
- 上游 OCCT 使用 LGPL-2.1 加 OCCT 例外；OCP 是 pybind11 绑定，wheel 内包含 OCCT 原生库。
- 生产分发前必须：补齐 OCCT LICENSE 与例外文本、确认动态链接、提供可替换库的路径说明、评估静态链接风险。
- 体积约 121 MB，首次导入成本高；不适合无条件加入核心安装包。

### 2.3 SolveSpace / slvs（高风险）

- `slvs` wheel 分类器写 MIT，但 SolveSpace 上游是 GPL-3.0；两者关系必须核实。
- 本轮未使用 `slvs` 求解，不能把“安装成功”当作可分发结论。
- 如生产使用 SolveSpace 后端，必须单独做许可证审查；否则建议保留为可选、不随主程序分发。

### 2.4 Shapely / GEOS

- Shapely 本身 BSD-3；GEOS 是 LGPL-2.1。
- 只用于二维直线多边形计算；不能把多边形近似用于圆弧/样条精确验收。

### 2.5 SciPy / NumPy / OpenBLAS

- SciPy/NumPy 为 BSD 系；wheel 内含 OpenBLAS 等第三方二进制，需要保留 notice。
- 本轮 D 线使用 SciPy 1.18.1；项目主环境仍是 SciPy 1.17.1，生产升级需单独回归。

## 3. 分发建议

1. 核心安装包暂不加入 `planegcs`、`OCP`、`slvs`；保持可选 extras。
2. 若启用 PlaneGCS/OCP，提供独立 `requirements-native-cad.txt` 或 extras，并在关于页/许可证页列明 LGPL 组件与源码地址。
3. OCP 首次导入慢、体积大；生产按需加载，不放入每次启动路径。
4. `slvs` 在许可证未澄清前不进入生产依赖。
5. 所有许可证文本随安装包分发；不修改上游版权头。

## 4. 尚未完成的许可证动作

- 取得并归档 OCCT 完整 LICENSE 与 exception 原文。
- 核实 `slvs` wheel 内 `.dll/.pyd` 的实际来源与 GPL 义务。
- 由法务确认 LGPL 组件在桌面安装包/服务端容器中的分发方式。
- 生成第三方 notice 清单并纳入发布流程。
