<div align="center">

<p>
  <img src="docs/assets/logo.png" alt="Lumio" width="320">
</p>

**面向光电与光谱测量数据的本地优先、开源解析与确定性物理分析基础设施。**

<p>
  <a href="https://pypi.org/project/lumio-optics/"><img src="https://img.shields.io/pypi/v/lumio-optics?style=flat-square&color=2563eb&label=PyPI" alt="PyPI"></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+"></a>
  <a href="#开源协议"><img src="https://img.shields.io/badge/license-Apache--2.0-22c55e?style=flat-square" alt="License Apache-2.0"></a>
  <a href="https://docs.astral.sh/ruff/"><img src="https://img.shields.io/badge/code%20style-ruff-d7ff64?style=flat-square&logo=ruff&logoColor=black" alt="Code style: Ruff"></a>
  <a href="#为什么选择-lumio"><img src="https://img.shields.io/badge/privacy-local--first%20%7C%20zero%20telemetry-0f172a?style=flat-square" alt="Local-First"></a>
</p>

<p>
  <a href="README.md">English</a> | <strong>简体中文</strong>
</p>

<p>
  <a href="https://thanatosmoe.github.io/Lumio/"><strong>📖 在线文档</strong></a> ·
  <a href="CHANGELOG.md">更新日志</a> ·
  <a href="#为什么选择-lumio">设计理念</a> ·
  <a href="#支持的格式与物理算法">格式与算法</a> ·
  <a href="#安装">安装</a> ·
  <a href="#快速上手">快速上手</a> ·
  <a href="#系统架构">系统架构</a> ·
  <a href="#路线图">路线图</a> ·
  <a href="#参与贡献">参与贡献</a>
</p>

</div>

---

**Lumio** 将分散的实验室与产线光电/光谱原始文件（UV-Vis-NIR、PL/LED 发射光谱、Raman、FTIR、薄膜透射/反射光谱）统一解析为严格类型化、全程可溯源、面向 AI Agent 的中间表示（**`OpticsIR` v1.0**），随后执行可审计的确定性物理分析管线，一键导出 Markdown 实验报告、论文级 LaTeX `booktabs` 表格、纯矢量 SVG 图表以及有界 JSON 摘要。

<p align="center">
  <img src="docs/assets/webui_demo.png" alt="Lumio v0.5 离线本地 WebUI 实机截图，展示全局多峰反卷积子峰、CIE 1931 马蹄图、CRI Ra/R9、LER 与离线 HTML 导出" width="880">
  <br>
  <sub><strong>Lumio v0.5 离线本地 WebUI</strong>（<code>lumio webui</code>）—— 全局多峰反卷积子峰叠图、Shift+拖选 ROI 波段、多文件对比、CIE 1931 色度马蹄图、CRI Ra/R9、LER 与一键导出独立 HTML/LaTeX/SVG 报告。</sub>
</p>

<details>
<summary><strong>纯矢量 SVG 命令行直出示例（无需安装 <code>matplotlib</code>）</strong></summary>
<p align="center">
  <img src="docs/assets/led_demo.svg" alt="Lumio 对白光 LED 光谱执行 ALS 基线扣除、高斯双峰拟合与 CIE 1931 色度/色温分析后直接生成的纯矢量 SVG 图" width="820">
  <br>
  <sub>由 <code>lumio parse samples/led_ocean.txt --baseline als --peaks --cie -o docs/assets/led_demo.svg</code> 直接生成。</sub>
</p>
</details>

---

## 为什么选择 Lumio？

实际光电与光谱数据处理中，原始数据分散在不同厂商的封闭导出格式里，临时脚本往往悄悄丢弃物理单位、原地覆盖原始数据，且 GUI 手动点选难以复现。

Lumio 坚持四项不可妥协的工程边界：

- **本地优先、隐私安全**：所有解析与物理计算完全在本地离线运行，零遥测、零账号、绝不静默上传敏感实验或产线测试数据。
- **确定性物理优先于 AI**：物理单位换算、基线扣除、谱峰拟合、CIE 1931 色度/色温与 Tauc 带隙计算严格采用可审计的确定性数学方法；AI Agent 消费结构化分析结果，绝不用大模型猜测物理数值。
- **单一数据源契约（`OpticsIR` v1.0）**：所有仪器格式统一解析为 Pydantic v2 强类型契约，原始光谱 `raw` 严格不可变，显式保留物理单位（缺失单位标注为 `"unknown"` 并输出 `DiagnosticWarning`，绝不静默猜测），每一步处理自动追加 `ProvenanceStep` 参数溯源。
- **插件化与轻量核心**：强制运行时依赖仅限 `numpy`、`scipy`、`pydantic`、`typer`；可选扩展（`[plot]`、`[webui]`、`[mcp]`、`[imaging]`）仅在调用时延迟加载，零导入副作用。

---

## 支持的格式与物理算法

### 内置仪器解析器（Readers）

| Reader ID | 仪器厂商 / 标准格式 | 扩展名 | 优先级 | 状态 |
| :--- | :--- | :--- | :---: | :---: |
| `bruker_opus` | Bruker OPUS 二进制 FTIR/NIR/Raman | `.0`, `.1`, `.2`, `.opus` | 85 | ✅ v0.5 |
| `renishaw_wdf` | Renishaw WiRE 二进制 WDF | `.wdf` | 85 | ✅ v0.3 |
| `thermo_spa` | Thermo Fisher OMNIC 二进制 SPA | `.spa` | 85 | ✅ v0.3 |
| `spc` | Galactic / Thermo / Grams 二进制 SPC（`0x4B` 与旧版 `0x4D`） | `.spc` | 80 | ✅ v0.4 |
| `jcamp` | JCAMP-DX ASCII 与 ASDF 压缩编码（`AFFN` / `SQZ` / `DIF` / `DUP`） | `.dx`, `.jdx`, `.jcamp` | 70 | ✅ v0.4 |
| `agilent_cary` | Agilent / Varian Cary WinUV 双表头 CSV | `.csv` | 65 | ✅ v0.5 |
| `ocean_optics` | Ocean Insight / OceanView / SpectraSuite（兼容欧洲逗号小数） | `.txt`, `.sco`, `.scope` | 60 | ✅ v0.4 |
| `beam_image` | 2D 激光光斑图像 | `.png`, `.tiff`, `.tif`, `.bmp` | 55 | ✅ v0.2 |
| `delimited` | Thorlabs / Avantes / 通用 CSV、TSV 与文本回退 | `.csv`, `.tsv`, `.txt`, `.dat`, `.asc` | 10 | ✅ v0.1 |

> 需要新增仪器格式？请参考 3 文件接入清单：[`docs/reader-guide.md`](docs/reader-guide.md)。

### 确定性物理处理与渲染能力

| 模块 | 已实现能力（v0.5） | 精度与工程保障 |
| :--- | :--- | :--- |
| **物理单位与 ROI** | `nm` ↔ `um` ↔ `cm-1` ↔ `eV` ↔ `THz`（拉曼位移需 `--excitation-nm`）；`%T` ↔ `T` ↔ `Abs`、`%R` ↔ `R`；无损 ROI 波段裁剪（`--x-min`/`--x-max`） | CODATA 2018/2022 精确常数；换算后自动单调排序并同步对齐 Y 轴与基线 |
| **基线与归一化** | ALS（Eilers & Boelens）、AirPLS、非破坏式加权迭代多项式；`max` / `minmax` / `area` / `zscore` 归一化 | 稀疏 $O(N)$ 带状求解器（`scipy.sparse.linalg.spsolve`）；合成基线 RMSE 恢复率 $> 95\%$ |
| **平滑滤波** | Savitzky-Golay、1D 高斯卷积平滑 | 样本数与窗口合法性前置校验，异常抛出 `InsufficientSignalError` |
| **寻峰与全局反卷积** | 逐峰拟合 + **全局多峰联合反卷积（`--deconvolve`）**（Gaussian / Lorentzian / Voigt），输出子峰面积占比 % | $0.8\times\text{FWHM}$ 重叠双峰面积比误差 $< 2\%$；SVG 与 WebUI 实时绘制子峰分量与包络线 |
| **色度学与光度学** | CIE 1931 2° $(x, y)$、CIE 1976 $(u', v')$、普朗克 CCT & $\Delta uv$、CIE 13.3 **CRI（$R_a$、$R_9$）**、**辐射光视效能 LER（lm/W）**、**色纯度** | 通过 CIE D65（$R_a = 100.0$、$R_9 = 100.0$）、3000 K 黑体与 555 nm（$\text{LER} = 683\,\text{lm/W}$）验证 |
| **半导体带隙** | Tauc 曲线光学带隙 $E_g$（`direct_allowed`、`indirect_allowed`） | 自动定位吸收边线性区并输出 $E_g$、拟合能区与 $R^2$ |
| **2D 激光光斑** | 二维旋转椭圆高斯拟合（$1/e^2$ 直径、FWHM、椭圆度、主轴角） | 合成旋转高斯光斑直径误差 $< 1\%$；支持 `--pixel-size-um` 微米标定 |
| **色散薄膜 TMM** | 精确 $2\times 2$ 菲涅耳传输矩阵，支持 **Cauchy / Sellmeier 色散**、内置材料库（`SiO2`/`TiO2`/`Si3N4`/`BK7`/`Si`）与联合拟合 | 通过裸衬底菲涅耳极限、无损耗 $R+T=1$、减反零点与 $<1\%$ 色散膜厚反演验证 |
| **批量对比与报告** | 多谱线 `compare()` 叠加与汇总表；**单文件离线 HTML 实验报告**、Markdown、LaTeX `booktabs`、纯矢量 SVG、有界 JSON | 纯标准库零 CDN 生成合法 XML SVG 与可打印 HTML 报告 |

---

## 安装

Lumio 需要 **Python 3.11+**，可通过 PyPI 直接安装 `lumio-optics`（导入模块名仍为 `import lumio`，命令行入口仍为 `lumio`）：

```bash
# 核心 CLI 与 Python SDK（仅依赖 numpy、scipy、pydantic、typer）
pip install lumio-optics

# 包含离线本地 WebUI 与 2D 激光光斑图像解析
pip install "lumio-optics[webui,imaging]"

# 或使用 uvx 零安装直接启动本地离线 WebUI：
uvx --from "lumio-optics[webui,imaging]" lumio webui
```

从源码本地开发安装：

```bash
git clone https://github.com/thanatosmoe/Lumio.git
cd Lumio
uv venv .venv
uv pip install -e ".[dev,test,webui,mcp,imaging]"
```

<details>
<summary><strong>可选功能扩展（Optional Extras）</strong></summary>

| 扩展名 | 依赖包 | 用途 |
| :--- | :--- | :--- |
| `[plot]` | `matplotlib>=3.8` | 可选 PNG / PDF 光栅图表导出（纯 SVG 导出无需此项） |
| `[webui]` | `fastapi`, `uvicorn`, `python-multipart` | 离线交互式本地 WebUI（`lumio webui`） |
| `[mcp]` | `mcp>=1.0` | 面向 AI Agent 的 stdio MCP 服务（`lumio mcp`） |
| `[imaging]` | `pillow`, `tifffile` | 2D 激光光斑图像读取（`.png`、`.tiff`） |
| `[dev,test]` | `ruff`, `pytest` | 代码规范检查、格式化与物理回归测试 |

</details>

---

## 快速上手

### 1. 命令行工具（`lumio`）

```bash
# 查看已注册的仪器解析器与支持扩展名
lumio readers

# 快速探测格式、读取仪器元数据与坐标轴范围（不刷屏原始数组）
lumio inspect samples/led_ocean.txt

# 端到端白光 LED 分析：ALS 基线 + 高斯拟合 + CIE 1931/CCT -> Markdown 报告
lumio parse samples/led_ocean.txt --baseline als --peaks --cie -o report.md

# 导出出版级矢量 SVG 与论文 LaTeX booktabs 表格
lumio parse samples/led_ocean.txt --baseline als --peaks --cie -o led.svg
lumio parse samples/uvvis_bandgap.csv --bandgap direct_allowed -o bandgap.tex

# 输出面向 AI Agent 的精简 JSON 摘要（省略原始浮点数组）
lumio parse samples/led_ocean.txt --baseline als --peaks --cie --summary-only --output-format json

# 多谱线批量对比与叠加绘图（支持导出 .svg / .md / .csv / .tex）
lumio compare sample_a.txt sample_b.txt --normalize max --peaks --cie -o overlay.svg

# 精确 CODATA 物理单位与格式转换（.spc -> eV 横轴 .csv）
lumio convert samples/ftir_sample.spc -o ftir_ev.csv --x-unit eV

# 启动离线本地交互 WebUI（需安装 lumio-optics[webui]）
lumio webui --host 127.0.0.1 --port 7860

# 启动面向 AI Agent 的 stdio MCP 服务（需安装 lumio-optics[mcp]）
lumio mcp
```

<details>
<summary><strong>MCP 客户端一键接入配置（Claude Desktop / Cursor / Antigravity）</strong></summary>

```json
{
  "mcpServers": {
    "lumio": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/Lumio", "lumio", "mcp"]
    }
  }
}
```

</details>

<details>
<summary><strong>示例输出：有界 <code>OpticsIR</code> JSON 摘要（<code>--summary-only</code>）</strong></summary>

```json
{
  "schema_version": "1.0",
  "producer_version": "0.1.0",
  "modality": "spectrum_1d",
  "source": {
    "file_name": "led_ocean.txt",
    "reader": "ocean_optics",
    "sha256": "9f7149d887554e7d0284f90f3e252cbe0e830790a928cee4d805c44f6e052b6e",
    "bytes": 3410
  },
  "raw": {
    "x_axis": { "label": "Wavelength", "unit": "nm", "original_label": "Wavelengths" },
    "y_axis": { "label": "Intensity", "unit": "counts", "original_label": "Counts" },
    "point_count": 201,
    "x_min": 380.0,
    "x_max": 780.0
  },
  "has_baseline": true,
  "peaks": [
    { "center": 451.20, "height": 3684.01, "fwhm": 21.96, "model": "gaussian", "r_squared": 0.9982 },
    { "center": 563.14, "height": 1740.66, "fwhm": 90.09, "model": "gaussian", "r_squared": 0.9799 }
  ],
  "colorimetry": {
    "cie_x": 0.3088,
    "cie_y": 0.3285,
    "cct_k": 6726.5,
    "duv": 0.00492,
    "peak_wavelength_nm": 452.0,
    "centroid_wavelength_nm": 536.91
  }
}
```

</details>

### 2. Python SDK（`lumio`）

```python
from lumio import convert, inspect, parse

# 1. 快速检查元数据与识别置信度，不执行重计算
info = inspect("samples/led_ocean.txt")
print(info["detection"])  # {'reader': 'ocean_optics', 'confidence': 1.0, ...}

# 2. 解析并执行确定性物理处理管线
result = parse(
    "samples/led_ocean.txt",
    baseline="als",
    smooth="savgol",
    find_peaks=True,
    peak_model="gaussian",
    colorimetry=True,
)

# 3. 直接读取强类型物理指标或导出出版物文件
print(f"CCT = {result.colorimetry.cct_k:.1f} K, 峰数 = {len(result.peaks)}")
result.save_markdown("out/led_report.md")
result.save_latex("out/led_table.tex")
result.save_svg("out/led_plot.svg")
result.save_json("out/led_summary.json", include_arrays=False)

# 4. 精确格式与物理单位转换
convert("samples/ftir_sample.spc", "out/ftir_ev.csv", x_unit="eV")
```

---

## 系统架构

Lumio 严格遵守单向分层依赖边界与零导入副作用原则：

```mermaid
flowchart LR
    A["原始仪器文件<br/>.txt / .dx / .jdx / .spc / .csv"] --> B["lumio.readers<br/>保守嗅探与静态注册表"]
    B --> C["lumio.schema<br/>不可变 OpticsIR v1.0"]
    C --> D["lumio.processing<br/>单位 · 基线 · 平滑<br/>寻峰 · CIE · Tauc"]
    D --> E["lumio.render<br/>JSON · Markdown · LaTeX · SVG"]
    E --> F["lumio.api<br/>SDK · CLI · WebUI · MCP"]
```

- **单向依赖层次**：`schema → readers → processing → render → api → cli / webui / mcp`
- **原始数据不可变**：`OpticsIR.raw` 为冻结对象，任何处理算子均返回新实例并记录 `ProvenanceStep`。
- **延迟导入保障**：`import lumio` 绝不触发 `matplotlib`、`fastapi`、`mcp`、`PIL`、`torch` 或 `typer` 加载。

---

## 路线图

- [x] **v0.1 — 核心 MVP**：`OpticsIR` v1.0、`ocean_optics` / `jcamp` / `spc` / `delimited` 解析器、CODATA 单位换算、ALS / AirPLS / 多项式基线、Savitzky-Golay / 高斯平滑、高斯 / 洛伦兹 / Voigt 谱峰拟合、CIE 1931 + 普朗克 CCT、Tauc 带隙、JSON / Markdown / LaTeX / 纯 SVG 渲染、Python SDK 与 Typer CLI。
- [x] **v0.2 — 交互界面与 2D 光斑**：离线本地 WebUI（`lumio webui`）交互看图与一键导出；2D 激光光斑读取（`.png`/`.tiff`）与二维高斯 $1/e^2$ 光斑宽度及椭圆度拟合。
- [x] **v0.3 — Agent 与生态扩展**：面向 AI Agent 的 stdio MCP 服务（`lumio mcp`）；Renishaw `.wdf` 与 Thermo `.spa` 解析器；薄膜传输矩阵（TMM）求解与膜厚拟合。
- [x] **v0.4 — 批量对比、CRI 显色指数与实测兼容加固**：多谱线 `compare()` 同图叠加与汇总表、CIE 13.3 显色指数（$R_a$ / $R_9$）、CIE 1931 马蹄图 SVG、强度归一化、JCAMP-DX ASDF 压缩 / 旧版 `0x4D` SPC / 欧洲逗号 Ocean Optics 兼容、以及全参数 WebUI 升级。

---

## 本地开发与验证

提交 Pull Request 前请在本地运行全部检查：

```bash
# 代码规范与格式校验
uv run ruff check lumio tests
uv run ruff format --check lumio tests

# 单元测试与解析真值物理回归测试
uv run pytest -q

# 验证零副作用延迟导入边界
uv run python -c "import sys, lumio; assert 'matplotlib' not in sys.modules and 'torch' not in sys.modules"
```

---

## 参与贡献

欢迎提交新的仪器 `Reader` 插件、脱敏最小测试样例（`< 50 KB`）与物理精度回归测试！

- 贡献流程与 PR 清单：[`CONTRIBUTING.md`](CONTRIBUTING.md)
- 3 文件新增仪器 Reader 指南：[`docs/reader-guide.md`](docs/reader-guide.md)

---

## 引用方式

如果 Lumio 对你的实验分析或论文写作有所帮助，可按如下 BibTeX 格式引用：

```bibtex
@software{lumio2026,
  title   = {Lumio: Local-first parsing and deterministic analysis infrastructure for spectroscopic and optoelectronic data},
  author  = {Lumio Contributors},
  year    = {2026},
  version = {0.5.0},
  url     = {https://github.com/thanatosmoe/Lumio},
  license = {Apache-2.0}
}
```

## 开源协议

本项目基于 [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0) 协议开源。
