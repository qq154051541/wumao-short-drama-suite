# Wumao Short-Drama Director · 中文短剧导演技能

> **V1.2.0 · 现行唯一版本口径**（历史沿革见 `CHANGELOG.md`）
> 总控 + 10 个专项子技能 · **62 份规则库** · 剧本级机检 **C1~C41 + H1~H15** · 全量 **244 项自动化测试**
> 用户是导演统筹全局，AI 是工作者执行——用户只做五个决定（做什么 / 从哪来 / 用什么模型 / 什么画幅 / 要什么结果），锁、路由、规则、机检全部由系统内部完成。

面向 **9:16 中文短剧（真人与漫剧）** 的工业化导演技能包：创意立项 → 剧本 → 数字资产 → 分镜 → 投喂稿 → 出稿质检 → 导演台签审 → 授权出片。剧本与对白用中文，MiniMax-H3 的英文技术正文只用于模型投喂。广告片、外语剧、长剧、电影、纯 MV、PREVIS 不在范围内。

本仓库用 **Git** 做版本控制：改技能 = 改原文 + 跑测试 + 提交（见「开发工作流」）。

---

## 目录

- [两条模型线](#两条模型线)
- [管线与前置锁](#管线与前置锁)
- [四层架构与权威归属](#四层架构与权威归属)
- [scripts/ 脚本清单](#scripts-脚本清单)
- [导演台（导演台 1.7）](#导演台导演台-17)
- [测试](#测试)
- [开发工作流（Git）](#开发工作流git)
- [部署与安装](#部署与安装)
- [边界与合规](#边界与合规)
- [目录结构](#目录结构)

---

## 两条模型线

| | **Seedance 线** | **MiniMax-H3 线（本机部署）** |
|---|---|---|
| 提示词格式 | 七段式中文（权威 `references/model-adapters.md` §5） | Base 三段 / Ref2VA 六段全英文（权威 `references/h3-adapter.md`） |
| 台词写法 | `台词：【角色（语气）："…"】` | `<Subject N> (S1) says, <d>[Chinese] 原文。</d>` + 演绎四段式 |
| 机检 | C1~C41（`validate_prompt.py`） | H1~H15（`validate_prompt.py --model h3`） |
| 演绎引擎 | 语气位三维 + 表演层 C25 | `references/h3-performance-direction.md`（规则 43）：五问 / 十型情绪弧线 / Body→Face→Voice→Aftermath / 听者回声 |
| 出片 | 平台 API | 本机 ComfyUI（`h3_runner.py` → DirectorCS 节点链） |

**H3 线关键事实**（都来自本机实拍验证）：

- 5 秒段 / 124 帧 / 480×864 → lanczos 720×1280 / 4 步 LoRA（试片 0.4MP）；成片档 20 步不挂 LoRA（须二次确认）。
- 主体段**一镜到底**（段内切点不可靠），插入镜单独 3s 段（length=73）。
- 六段全英文是**音轨闸门**：模型会把 prompt 里任何中文念成台词（坑 A）；无台词段不写 `<d>`。
- 参考图一人一张正面单格（四格板直接当 ref 会出无头人/飘浮发型/四宫格，`build_h3_refs.py` 从设定板派生）。
- 每段 1–2 句台词（3 句会乱念）；非说话者须写 `remains completely silent with his/her mouth closed, speaking no dialogue`。
- 画外音官方句式：`says in an off-screen voiceover` + `lips remain completely closed`。
- 导演节点 `MiniMaxH3DirectorCS` **已装**（v1.0.1，2026-12-02 复核；旧文档「本机没有」已作废）。
- refs.json 兼容三种格式：技能字典 / H3 列表 / 真实工程 `h3-i2v-refs/1.0`（`first_frame` + `character_refs[]` + `scene_ref`，读取层 `_h3_refs_norm()` 折算，不改用户文件）。

## 管线与前置锁

```
P0 立项 → P1 剧本 → P2/P2.5 资产 → P3 调度分镜 → P4/P4.5 投喂 → P5 出稿检验 → 导演台签审 → 授权小样 → 验片
```

创作前置锁（全部弹出让用户选，禁止默认）：

| 锁 | 内容 |
|---|---|
| 〇·1 | 素材来源：原创 / 改编（有原著）/ 对标爆款 / 热点速成（后两者只交付《对标情报卡》） |
| A | 模型：Seedance 2.5 / 2.0 / MiniMax-H3 三选一 |
| B | 画幅：仅 9:16（资产整板固定 16:9） |
| C | 交付形态：离线看板 / md / 两者（未指定 = 停下询问） |
| D | 段缝衔接：末帧定格承接 / 换机位硬切 / 空镜过渡 / 技巧型转场 |
| I | 画风锁：推送候选卡确认 |
| E | 生成授权：默认不出图不出片，须明确授权 |

素材形态（正交于 A 轴）：**M0** 纯提示词（文字锁承担一致性）/ **M1** 编号占位（默认，必附《素材接线单》）/ **M2** 已入库（仅表示素材实际可访问并登记，不代表授权、锁定或视觉核验）。

## 四层架构与权威归属

- **L0 总控**：`SKILL.md` + 62 份规则库 + 锁系统 + 机检编排。
- **L1 决策**：`sd-decision-engine`——情境映射 E01~E15，回答「这场戏该用什么镜头」。
- **L2 生产**：recon（采风）/ script（五阶门控 + 台词七维）/ asset（资产板 + 空间台账）/ storyboard（分镜 + 故事板面板链）/ combat / xuanhuan / real（武戏三流派）。
- **L3 交付**：feed（投喂装配 + 闸门）/ qc（质检 + 声音设计）。

**一个规则域只有一个权威文件**（`SKILL.md` §一 权威归属表）。常用几条：H3 字段格式 → `h3-adapter.md`；H3 出片坑 → `h3-production-pitfalls.md`；H3 演绎 → `h3-performance-direction.md`；台词语感 → `dialogue-naturalization.md`；导演台规范 → `director-console.md`。

## scripts/ 脚本清单

### 机检与装配

| 脚本 | 用途 |
|---|---|
| `validate_prompt.py`（6109 行） | 稿件级投喂词机检门禁：**C1~C41**（Seedance）+ **H1~H15**（`--model h3`）。出稿只跑一次，FAIL 清零才交付 |
| `check_package.py` | 包级静态校验：SKILL frontmatter、references 清单、语义回归（模型口径残留 / 权威完整性 / 机检码一致性…）。改完规则跑一次 |
| `compile_feed.py` | P4 投喂自动装配（台账 → 七段式 + 接线单一键编译） |
| `sd_core.py` | 全包唯一公共解析内核 + `project_state.json` 跨阶段状态台账与对账 |
| `slice_context.py` | 阶段动态原文切片器（按 P0~P5 实时切权威原文，防长上下文注意力稀释） |
| `continuity.py` | 连续性台账校验（导演台「人物连续性」compile 的权威） |
| `audit_contract.py` / `audit_dialogue_attribution.py` | 出稿契约核销 / 对白归因审计 |

### H3 专线

| 脚本 | 用途 |
|---|---|
| `h3_spec.py` | 单段投喂包（`prompt.txt` + `refs.json`）→ Director schema-2 spec；单镜兜底 + I2VA 检测 + 三种 refs 格式兼容 |
| `build_h3_shots.py` | **H3 演绎引擎**：镜头表 v2 契约 → 六段/三段投喂稿 + refs.json；台词零演绎直接报错 |
| `build_h3_refs.py` | 从设定板派生一人一张单格参考图（角色裁正脸 / 场景取格糊字 / 道具 2×2） |
| `expression_motion.py` + `expression_motion_bank.json` | 表情/动作成品短语库（134KB 机读库 + 查询脚本） |

### 导演台

| 脚本 | 用途 |
|---|---|
| `director_server.py`（约 3800 行） | 导演台后端：/api/* 路由、两档出片、批量授权队列、QC 网格 + ASR、帧级批注、版本列表、ComfyUI 只读状态 |
| `director_ui.html`（约 240KB） | 导演台前端（/board）：暗色控制台、三联对比、情绪曲线、批量授权条、GPU 胶囊、快捷键 |
| `director_studio.html` | 「开场站位印张」独立浅色页面（/studio） |
| `install_director_console.py` | 把导演台 payload 同步进项目 `导演台/`（版本 1.7.0） |
| `check_director_data.py` | 导演台数据自检 |

### 其他

`build_asset_board.py`（资产板）· `build_board_lite.py`（轻量看板）· `build_upload_assets.py`（五平台封面）· `generate_emotion_curve.py`（情绪曲线）· `style-lock-ladder.py` / `style-lock-recommend.py`（画风锁）· `init_project_tree.py`（项目目录初始化）· `project_bundle.py` / `gen_asset_image_tables.py` / `gen_expression_motion_tables.py` / `sync_prompt_md.py` / `absorb_candidate.py` / `fix_reference_wiring.py` / `harden_background.py` / `check_asset_blocks.py` / `prompt_quality_audit.py`（辅助工具）。

## 导演台（导演台 1.7）

```bash
python scripts/install_director_console.py --root <项目根>   # 同步到项目 导演台/
# 项目根双击 启动导演台.bat（或 python 导演台/director_server.py --root .）
```

**改前端/后端后必须重跑安装器**——服务读的是项目里的 `导演台/` 副本，不是技能目录源文件。

功能：九个视图（总览 / 剧本概览 / 人物角色 / 道具场景 / 分集信息 / 平台发布 / 历史数据 / 生产看板 / 编辑工作区）+ 段级八页签（剧本 / 分镜 / 站位 / 提示词 / 参考图 / 媒体 / 审阅 / 节奏预演）。1.7 新增：

- **两档出片**：试片 0.4MP（≈1–2 分钟/段）· 成片档须 `confirm:true`（≈5–8 分钟/段）；
- **批量授权队列**：`authorized:true` + 理由 ≥4 字 + `h3.batch_cap` 上限 + 逐段预检 + 串行 worker + 可追溯记录；
- **抽帧 QC 网格 + 本地 ASR 复检**（ffmpeg 24 格时间轴；faster-whisper 只读本地模型、绝不自动下载）；
- **帧级批注**（点画面取时间码，重新出片不清）+ **版本列表** + **三联对比**（参考图 / 重生成版 / 正式版）+ **投喂规格预演**（干跑不占 GPU）；
- **GPU/队列只读胶囊**（ComfyUI `/queue` + `/system_stats`，绕代理）；
- 快捷键：`?` 帮助 · `←→` 换段 · `1–8` 切页签 · `Space` 播放 · `r` 重出 · `Shift+R` 成片档 · `g` QC · `p` 采用 · `n` 批注。

## 测试

全量 **244 项**（`scripts/` 下 14 个 `test_*.py`）：

```bash
cd scripts
python -m unittest discover -s . -p "test_*.py"
# 期望：Ran 244 tests ... OK
python ../scripts/check_package.py    # 包级静态校验
```

覆盖：机检 C/H 码稳定性、h3_spec（单镜/I2VA/三种 refs 格式）、build_h3_shots 演绎引擎、导演台服务端契约（41）、前端契约（20，Node 沙箱）、H3 特性（批量/QC/批注/两档）、站位印张契约、连续性、切片稳定性、项目包契约。

## 开发工作流（Git）

本仓库 2026-12-03 初始化 Git（此前无版本控制）。约定：

1. **改任何规则/脚本**：先跑相关测试，再跑 `check_package.py`；
2. **改导演台**（`director_server.py` / `director_ui.html` / `director_studio.html` / `h3_spec.py`）：测试通过后，对每个在用项目跑 `install_director_console.py --root <项目>` 重同步，并重启导演台服务；
3. **提交粒度**：一个功能一个 commit（feat/fix/test/docs 前缀），CHANGELOG 同步追加；
4. **机检码纪律**：C/H 码只增不重排（历史沿革见 CHANGELOG）；新增机检必须同时进 `validate_prompt.py` 与 `check_package.py` 的码一致性域；
5. **权威纪律**：一个规则域一个权威文件；改权威要在 `SKILL.md` §一 权威归属表同步；
6. 本地备份 `*.bak-*` 已 gitignore（保留在磁盘，不进仓库）。

提交历史从 V1.2.0 基线开始（2026-12-03）。

## 部署与安装

- **多技能目录平台**（OpenClaw 等）：`wumao-short-drama-director/` 与 10 个 `sd-*-engine/` **同级整体部署**，主入口 = `wumao-short-drama-director/SKILL.md`；
- **单技能导入平台**：以 `wumao-short-drama-director/SKILL.md` 为入口，子技能同级补齐（zip 根直接放 SKILL.md 不会被识别）；
- 跨模块引用一律「包根相对」写法（`<模块目录>/references/<文件>.md`）。

## 边界与合规

- 只做中文短剧（普通话对白 + 简体字幕 + 竖屏 9:16）；
- 默认不出图不出片；批量出片必须人授权且串行；不登录平台、不上传、不发布；
- 外部资料（GitHub / Hugging Face 等）**只抽方法论，不搬原文、不存成稿**（skill-evolution-protocol 六步闭环）；
- 平台发布规范以 `references/platform-publishing-specs.json` 为机读唯一数据源（红果单集 ≥120s 硬约束、五平台封面规格），来源逐条标注 `[官方]/[表单]/[实测]/[经验]/[未核实]`；
- 涉及真实武术流派、历史地点仅作创作参考；输出内容需自行遵守所在平台规范与版权要求；
- 本包是给 AI 助手执行的规则库，不是面向消费者的成品剧本。

## 目录结构

```
wumao-short-drama-director/
├── SKILL.md                  # 总控路由 + 工作法 + 模块清单（主入口）
├── README.md                 # 本文件
├── CHANGELOG.md              # 完整沿革（V1.2.0 现行）
├── LICENSE
├── references/               # 62 份专业规则库（h3-adapter / h3-performance-direction /
│                             #   h3-production-pitfalls / director-console / model-adapters /
│                             #   blocking-direction / asset-delivery-modes / facs-* / …）
└── scripts/                  # 机检 / H3 专线 / 导演台 / 装配 / 测试（test_*.py × 14）
```

> 套装根下并列 10 个 `sd-*-engine/` 子技能目录（与总控同级部署）。
