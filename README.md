# NekoScope · 猫耳报文监视器

<p align="center">
  <img src="docs/icon.png" width="96" alt="NekoScope 图标">
</p>

<p align="center">
  <strong>把串口 / TCP 上的字节流，变成能看懂、能标记、能带走的一帧一帧。</strong>
</p>

<p align="center">
  <img alt="平台" src="https://img.shields.io/badge/Windows-x64-0078D4?style=flat-square">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square">
  <img alt="版本" src="https://img.shields.io/badge/version-v0.3.6-00A9A5?style=flat-square">
</p>

> 面向嵌入式联调、设备排障和协议学习：**自动分帧 + 请求/响应配对 + 周期与抖动统计 + 异常着色 + 人工标记 + CSV 闭环**。<br>
> 它不是电气层分析仪，而是帮你回答：“哪一帧错了？多久错一次？是不是这一帧拖慢了轮询？”

[下载最新版](https://github.com/1772631792/NekoScope/releases/latest) · [30 秒开始](#30-秒开始无需硬件) · [真实连接怎么用](#真实连接怎么用) · [工具对比](#和常见工具对比) · [协议支持](#支持哪些协议) · [已知边界](#已知边界)

---

## 为什么需要它

现场调试里，最难的不是“收到数据”，而是**从滚动的字节里定位那一帧异常**。

| 你遇到的问题 | NekoScope 的做法 |
| --- | --- |
| 数据刷得太快，错过出错瞬间 | 一帧一行，暂停只冻结界面，后台继续接收，恢复后补齐缓冲帧 |
| 不知道请求和响应谁对谁 | 自动配对，显示耗时；超过 600 ms 标红「超时」 |
| 怀疑轮询频率不准 | 按分组算周期、频率、抖动，异常帧不会把主频带偏 |
| CRC / BCC / 异常响应藏在日志里 | 校验错、断帧、噪声、异常响应单独标色和计数 |
| 现场问题回到工位说不清 | 右键标记 + 写备注，导出 CSV；导入后继续看标记 |

---

## 30 秒开始（无需硬件）

不用接任何设备，先用模拟流量熟悉界面：

1. 打开程序（没有 Python 环境可直接用 [发布包](https://github.com/1772631792/NekoScope/releases/latest) 里的 `NekoScope.exe`）。
2. 「数据源」选择 **模拟**；「协议」选择 **RTU**（默认「自动识别」也可以）。
3. 点右上角 **开始监视**，按钮变成「停止监视」，状态胶囊显示「已连接」。
4. 看三个区域：上方报文流逐帧滚动，左下「周期 / 频率」显示 5 Hz / 2 Hz / 1 Hz，右侧「帧详情」显示选中帧的字段与 HEX。

![浅色主题 · 模拟模式，标记帧带 ★ 并高亮](docs/neko-sim-light.png)

接着可以试这几个动作：

- 按 **空格**：暂停显示，后台继续收；再按一次补齐并恢复。
- 按 **Ctrl+H**：摘要列切换成原始 HEX；按 **Ctrl+T**：切换深浅主题。
- 在报文表右键一行 → **★ 标记为问题帧**；再次右键可「编辑标记备注…」。
- 勾选「仅标记」，用「上一个 / 下一个」在问题帧之间跳转。
- 在「周期 / 频率」里双击某一组，自动定位到报文流对应帧。

<details>
<summary>更多界面截图（深色、HEX、协议模拟）</summary>

| 深色主题 | 仅标记 + HEX 视图 |
| --- | --- |
| ![深色主题](docs/neko-sim-dark.png) | ![仅标记 + HEX](docs/neko-sim-hex.png) |

| CompoWay/F 模拟 | FINS/TCP 模拟 | CAN 模拟 |
| --- | --- | --- |
| ![CompoWay/F 模拟](docs/neko-sim-compoway.png) | ![FINS/TCP 模拟](docs/neko-sim-fins.png) | ![CAN 模拟](docs/neko-sim-can.png) |

</details>

---

## 界面速览

| 区域 | 你能做什么 |
| --- | --- |
| 顶部命令条 | 选数据源（串口 / TCP / 模拟）、填连接参数、选协议、开始 / 停止监视；右侧切换主题、打开设置 |
| 报文流 | 搜索地址 / 功能 / HEX；「仅异常」「HEX」「跟随」「暂停」「清空」；导入 / 导出 CSV；第二行显示「人工标记 N」和「仅标记 / 上一个 / 下一个」 |
| 周期 / 频率 | 按分组看次数、周期 ms、频率 Hz、抖动 ms、最近 ms、是否规律；单击看最近一帧，双击定位报文 |
| 帧详情 | 看状态徽章、解析字段、备注、`offset / 十六进制 / ASCII` 转储；点「复制 HEX」带走原始字节 |
| 状态栏 | 帧数、错误数、超时数、帧 / 秒、接收字节速率；无数据 5 秒后会提示排查方向 |

报文表列：`# / 时间 / 周期 / 方向 / 地址 / 功能 / 摘要 / 配对 / 状态`。标记帧在 `#` 列显示 `★`，整行高亮。

---

## 真实连接怎么用

### 串口

1. 插好 USB 转串口；「数据源」保持默认 **串口**。
2. 端口列表每 2 秒自动刷新，悬停可看设备描述；也可点刷新按钮手动刷新。
3. 选端口、选或输入波特率（预置 9600 ~ 921600，可输入 300 ~ 3,000,000）、选协议。
4. 点 **开始监视**。连接后 5 秒仍无数据，状态栏会提示检查接线、串口参数或总线通信。
5. 若不是默认 8N1，到 **设置 → 串口** 改数据位 / 校验 / 停止位 / 流控；串口帧参数在**下次连接**时生效。

> 普通 USB 转串口适合接设备独立调试口。要监听正在运行的 RS-485 总线，需要高阻监听接法或隔离抓包设备，避免改变原总线电气状态。

### TCP

「数据源」选 **TCP** → 填主机（默认 `127.0.0.1`）和端口（默认 `502`，FINS/TCP 常用 `9600`）→ 选协议 → **开始监视**。软件作为**客户端**连接远端 TCP 服务。

### 发送 HEX

发送区只在串口 / TCP 数据源下显示。输入形如 `01 03 00 00 00 0A` 的 HEX，点「发送」；勾选「自动 CRC」会追加 Modbus CRC16，但仅在协议为 **自动识别** 或 **RTU** 时可用。发送帧同样参与配对。

### 标记、备注与 CSV

1. 报文表右键可疑帧 → **★ 标记为问题帧**；再次右键可编辑多行备注或取消标记。
2. 用「仅标记」「上一个 / 下一个」快速定位；备注也参与搜索，并随 CSV 导出。
3. 点 **导出 CSV** 保存帧、标记和备注（UTF-8 BOM，Excel 可直接打开）。
4. 回来分析时，先**停止监视**，再点 **导入 CSV**。导入上限 64 MB / 30000 帧，并会自动跳到第一条标记帧。

离开现场前记得导出 CSV；未导出的帧只保留在当前界面。

---

## 和常见工具对比

| 维度 | 普通串口助手 | 专用总线分析仪 | NekoScope |
| --- | --- | --- | --- |
| 看总线数据 | 字节流滚动，自己找帧头、算 CRC、掐时间 | 厂商界面，数据维度固定 | 自动分帧，一帧一行，直接看地址 / 功能 / 摘要 |
| 找偶发问题 | 翻日志，凭感觉猜 | 强在电气层，协议层常需另配软件 | 周期 / 抖动 / 超时 / 错误码直接标色和计数 |
| 暂停查看 | 往往等于停止接收或丢数据 | 可捕获，但导出链路较长 | 空格冻结显示，后台继续收，恢复后补帧 |
| 现场记录 | 截图、手抄，回工位再整理 | 导出厂商格式 | 标记 + 备注 + CSV，导入后继续分析 |
| 换协议 | 换工具、换插件或换授权 | 通常按总线类型购买授权 | Modbus / AIBus / CompoWay/F / FINS / CAN 同一界面 |
| 接入成本 | 一根 USB 转串口即可 | 分析仪硬件贵且重 | 现成串口、USB-CAN（SLCAN）或 TCP 转接即可 |
| 不擅长 | 协议语义、统计、配对 | 通用协议排障、跨协议对比 | 电气层测量、逻辑分析仪级时序 |

一句话：**串口助手解决“收得到”，分析仪解决“测得到”，NekoScope 解决“看得懂、说得清”。**

---

## 支持哪些协议

| 协议 | 能看到什么 | 备注 |
| --- | --- | --- |
| 自动识别 | 自动嗅探帧格式并解析 | 优先级：FINS → 冒号 ASCII → CRC 正确的 RTU → CompoWay/F → CAN → Modbus TCP → 默认 RTU |
| Modbus RTU / ASCII / TCP | 地址、功能码、寄存器 / 数据、CRC 校验、请求响应 | 下拉里是三个独立选项，不是单一「Modbus」 |
| 宇电 AIBus | PV / SV / MV、状态字报警位、参数值 | 请求 8 字节 / 响应 10 字节；响应无地址时按校验反推仪表地址 |
| 欧姆龙 CompoWay/F | 节点、命令文本、BCC、MRC/SRC、结束码 | BCC 错单独标色；2 字符命令方言按原文展示 |
| 欧姆龙 FINS/TCP | ICF、网络 / 节点 / 单元、SID、MRC/SRC、存储区读写、错误码 | 默认端口 9600，含节点地址握手；按节点 + 命令码配对 |
| CAN / SLCAN | 标准 / 扩展 / 远程帧、CAN FD 帧结构、ID、DLC、数据、ASCII | 通过 SLCAN 文本适配器或 TCP 转 SLCAN 接入；按 CAN ID 统计频率 |
| 文本行 / 原始字节 | 按行切帧或直接看十六进制 | 适合自定义协议先抓下来再说 |

模拟模式会按所选协议生成对应流量：Modbus / CompoWay/F / FINS 约 5 Hz / 2 Hz / 1 Hz，CAN 约 50 / 10 / 5 / 1 Hz，并有异常响应、校验错和丢响应。

---

## 周期 / 频率怎么算

- 分组规则：一般是 `地址 + 功能码 + 请求/响应`；CompoWay/F 按节点，FINS/TCP 按目标节点 + MRC/SRC + 方向，CAN 按 CAN ID。
- **周期 ms**：该分组最近 40 个相邻间隔的中位数，抗偶发抖动。
- **频率 Hz**：`1000 / 周期`。
- **抖动 ms**：相邻间隔的标准差。
- **规律**：分组次数 ≥ 6、间隔样本 ≥ 5，且 `抖动 / 周期 < 6%`。
- 报文表「周期」列是该帧与**同组上一帧**的瞬时间隔；周期面板显示的是统计值。

---

## 快捷键

| 快捷键 | 作用 |
| --- | --- |
| `F5` | 开始 / 停止监视 |
| `空格` | 暂停 / 继续显示（输入框内仍是普通空格） |
| `Ctrl+P` | 暂停 / 继续显示 |
| `Ctrl+L` | 清空报文 |
| `Ctrl+E` | 导出 CSV |
| `Ctrl+F` | 定位搜索框 |
| `Ctrl+H` | 切换 HEX 视图 |
| `Ctrl+T` | 切换明暗主题 |
| `Ctrl+,` | 打开设置 |

快捷键可在 **设置 → 快捷键** 里改；不允许重复绑定，空格只能留给暂停动作。

---

## 下载与安装

**推荐：直接用发布包（Windows x64，无需 Python）**

- [Releases 页面](https://github.com/1772631792/NekoScope/releases/latest)
- `NekoScope.exe`：单文件，双击即用；启动时解压到临时目录，稍慢。
- `NekoScope_v{版本}_win64_onedir.zip`：目录版，解压后运行 `NekoScope/NekoScope.exe`，启动更快；附带 `Create_Desktop_Shortcut.cmd` 可创建桌面快捷方式。
- `SHA256SUMS.txt`：附件校验值。

**源码运行**

```bash
git clone https://github.com/1772631792/NekoScope.git
cd NekoScope
pip install -r requirements.txt
python main.py
```

---

## 长时间运行

- 报文表最多保留 30000 帧，超出按段裁掉最旧数据；暂停缓冲最多 5000 帧。
- 解析结果按 16 ms 批次送 UI，空闲时停止刷新；状态栏可看实际刷新耗时。
- CSV 导入限制 64 MB / 30000 帧；回显表和分帧缓冲都有长度保护。
- 串口 / TCP 异常断开后自动退避重连，最多 5 次；手动停止即取消。
- 未捕获异常追加到 `%LOCALAPPDATA%\NekoScope\crash.log`，便于现场回溯。

---

## 已知边界

- 目前只支持 **TCP 客户端**，TCP 服务端代码已实现但界面未接入。
- 自动识别对 RTU / ASCII / FINS/TCP / CompoWay/F / CAN 首包有效；Modbus TCP 首包被拆分时建议手动选协议；AIBus 需手动选择。
- AIBus 同一串口建议只挂一台表；多表时若响应校验损坏则无法反推地址。
- CompoWay/F 响应不带命令文本，方向按「子地址 + 结束码」和常见 MRC/SRC 推断。
- FINS 目前仅 FINS/TCP；FINS/UDP 与串口 FINS 未接入。
- CAN 不支持 SocketCAN / PCAN / 厂商原生驱动；CAN FD 只解析帧结构，不解析 CANopen / J1939 应用层。
- 暂未实现点表（寄存器地址 → 工程量）、自定义帧模板、告警规则。

下一版优先级：自定义帧模板、点表导入、TCP 服务端 / UDP、周期漂移与越界告警。

---

## 开发者说明

### 打包

```bash
pip install pyinstaller
python build.py        # 单文件：dist/NekoScope.exe
python build_fast.py   # 目录版：dist/NekoScope/NekoScope.exe + 发布 zip
```

`monitor/assets` 会一起打包，QSS 中的箭头和勾选图标在冻结模式下也能正常加载。

### 发布 Release

```bash
python release.py --repo 1772631792/NekoScope --dry-run
python release.py --repo 1772631792/NekoScope
```

- 直连 GitHub API 上传 `dist/NekoScope.exe`、目录版 zip 与 `SHA256SUMS.txt`，不依赖 gh CLI，也不执行 git push。
- 旧仓库名 `1772631792/Monitor` 已被 GitHub 重定向，发布时需显式传 `--repo 1772631792/NekoScope`。
- 代理默认读取 `HTTPS_PROXY`，取不到时用 `127.0.0.1:7897`；可用 `--proxy` / `--no-proxy` 覆盖。
- 令牌依次读取 `GH_TOKEN` / `GITHUB_TOKEN` / `NEKOSCOPE_TOKEN`，再回退到本机已保存的 git 凭据。

### 目录结构

```text
NekoScope/
├── main.py                   # 启动入口
├── build.py                  # 单文件打包
├── build_fast.py             # 目录版打包（启动快 + 快捷方式 + zip）
├── release.py                # GitHub Release API 直传附件
├── requirements.txt
└── monitor/
    ├── main_window.py        # 顶部命令条、面板布局、状态栏、快捷键
    ├── engine.py             # 数据源 → 分帧 → 解析 → 分析 → 批量刷新 UI
    ├── protocol.py           # 分帧器与 Modbus / AIBus / CompoWay/F / FINS / CAN 解析
    ├── analysis.py           # 周期、频率、抖动、配对、超时
    ├── model.py / table_model.py / csv_io.py
    ├── serial_worker.py / transport.py / sim.py
    ├── settings.py / shortcuts.py / theme.py / icons.py / widgets.py
    ├── ui/                   # 报文流 / 周期频率 / 帧详情 / 设置对话框
    └── mixins/               # 数据源、展示、会话操作
```

结构参考 [VOFA_Flash](https://github.com/1772631792/VOFA_Flash)：`theme / icons / widgets / protocol / transport / mixins / ui` 分层；视觉参考 USB Tool 的白色大圆角卡片、青绿强调色、胶囊状态和明亮 / 深色双主题。
