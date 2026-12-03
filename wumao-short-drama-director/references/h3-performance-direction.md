# H3 演绎导演法 · 对白情绪曲线与文武戏模板（v1.0 · 2026-12-02）

> **定位**：A 锁选 MiniMax-H3 时，所有「人物怎么演、台词怎么说、听者怎么接」的**唯一方法论权威**。
> 字段格式权威仍是 `h3-adapter.md`（§4.0 官方对白格式）；本文件只管**演绎内容**，不管字段。
> 数据落点：`04_feed/<ep>_shots.json`（由本文件 §十 的契约驱动 `scripts/build_h3_shots.py` 生成六段/三段投喂稿）。
> 机检：`validate_prompt.py --model h3` 的 H8~H13（§十二）。

---

## §〇 一句话原则

**导演定意图，AI 把意图翻译成模型「能演出来」的身体动作、面部变化和声音质感；凡是镜头里看不见、耳朵听不到的，一律不写。**

用户抱怨的「你一句我一句」根因只有一个：台词模板只有 `<Subject N> (S1) says, <d>…</d>`，**零演绎指令**。H3 是生成式表演模型，你不给身体和声音，它就默认两个人站着轮流念稿。

---

## §一 三个层级：意图 → 演绎 → 提示词

| 层级 | 谁负责 | 载体 | 例子 |
|---|---|---|---|
| 意图（为什么说） | **导演**（用户） | 一句话：「林默这句是在压着火，想让他知难而退」 | `arc: repressed_burst` |
| 演绎（怎么演） | AI（导演助理） | 五问 + 情绪曲线 + 三层演绎 + 听者回声 | §二~§五 |
| 提示词（模型读什么） | AI（投喂稿） | 英文身体/面部/声音句 + `<d>[Chinese] 台词</d>` | §十一模板 |

**AI 必须先写演绎层，再翻译成提示词**；禁止跳过演绎层直接套模板。导演只审演绎层（中文、可读），不用读英文提示词。

---

## §二 一句台词的五问（关系动作）

每句台词在写进提示词之前，AI 必须能回答：

1. **对谁说**（eyeline target）——视线落在谁身上、什么部位（眼睛 / 嘴 / 地面 / 道具）
2. **想从对方那里得到什么**（objective）——道歉？认输？逼他表态？让他闭嘴？
3. **对方怎么挡**（obstacle）——沉默？冷笑？转身？抬手打断？
4. **这句话之后什么变了**（shift）——权力关系 / 距离 / 音量 / 视线 / 谁握着道具
5. **说的人身体在干什么**（body）——手、重心、下颌、呼吸

五问答不出来 = 这句台词是「解说」，不是「戏」。解说是 Rule 14 Show-Don't-Tell 要禁的东西：禁止人物站着用嘴解释剧情（「我现在去立案」「我在扫描这个装置」），必须让动作真的发生。

**导演可以只给第 2 条**（意图），其余四条 AI 补，补完以中文回显给导演过目。

---

## §三 情绪曲线 = 转折点，不是标签

### 3.1 禁止「单情绪标签」

❌ `beat: "生气"` → 模型只会输出一种音量的怒吼 5 秒。
✅ `beat: {before: "压抑", trigger: "他提到女儿的名字", after: "失守"}` → 模型有「之前 / 触发 / 之后」三段可演。

一个 5 秒段**最多 1 个转折点**；15 秒段最多 2~3 个。转折点必须是**可感知事件**：一个词、一个眼神、一次触碰、一段沉默、一件道具被放下。不能是「她意识到……」这种内心活动——要翻译成「她的手停在杯沿上，没拿起来」。

### 3.2 对白弧线库（十型）

AI 从下表选一个 `arc`，按其曲线写演绎；导演可直接点名。

| # | arc | 曲线 | 身体/面部/声音三层要点 | 听者回声 | 5 秒拆段建议 |
|---|---|---|---|---|---|
| 1 | `probe_wall` 试探→碰壁 | 柔→硬 | 试探方：身体前倾、手指绞衣角、声音轻快带尾音上扬；碰壁方：下颌收紧、答案短促、不看对方 | 试探方笑容停在脸上，手指松开 | 段A 试探句 + 回声；段B 碰壁句 + 试探方僵住 |
| 2 | `repressed_burst` 压抑→爆发 | 平→炸 | 前 3 秒：手握道具指节发白、呼吸刻意放慢、声音压低匀速；触发后：一个词顶出来、音量陡增、道具被放下或推出去 | 听者身体后仰半寸，或反而前倾 | 段A 压抑两短句；段B 触发 + 爆发一句（≤6 字） |
| 3 | `dominant_crack` 强势→失守 | 高→低 | 开头：声音大、步子逼人、手指点向对方；触发：对方一个词落地；之后：声音掉到几乎听不见、手垂下 | 听者不退反进，或低头 | 段A 强势逼问；段B 失守一句（气声） |
| 4 | `cold_thaw` 冷淡→松动 | 冷→暖 | 冷：短句、平调、视线偏向窗外/道具；松动：一次停顿、视线回到对方、句尾变软 | 对方先沉默等，不追问 | 段A 两句冷淡；段B 停顿 + 软化一句 |
| 5 | `plead_resolve` 哀求→决绝 | 低→稳 | 哀求：手伸出去又收回、声音发颤带乞求尾音；决绝：手握成拳、站直、声音变稳变慢 | 对方始终不动 | 段A 哀求；段B 对方沉默 + 决绝句 |
| 6 | `misread_truth` 误会→真相 | 急→静 | 误会：指责、语速快、音量高；证据出现后：沉默、重读、视线从对方移到证据 | 出示证据方不说话 | 段A 指责；段B 证据插入镜 3s；段C 沉默后一句 |
| 7 | `interrupt_suppress` 插话→压制 | 争→静 | 一方插话 stepping in，另一方提高音量压过去；然后双方同时静下来，最后一句话音量很低但落地 | 插话方先闭嘴 | 段A 插话与压制（可叠话）；段B 静场 + 低音一句 |
| 8 | `silence_confess` 沉默→告白 | 静→轻 | 沉默期必须有身体事做（擦杯、系扣、看雨）；告白句：不看对方、声音轻、句尾几乎消失 | 听者停下手里的动作 | 段A 纯沉默身体事（无台词）；段B 一句告白 |
| 9 | `tease_serious` 调侃→认真 | 轻→沉 | 调侃：嘴角带笑、语速快、身体放松；对方不笑；调侃方笑容收掉、音调下沉 | 对方不接茬，只看 | 段A 调侃；段B 对方不笑 + 调侃方收笑认真一句 |
| 10 | `fear_composure` 恐惧→镇定 | 抖→稳 | 恐惧：呼吸浅快、手指抖、视线乱扫；镇定：一次深呼吸、放慢语速、一句短句 | 威胁源不动（或画外） | 段A 恐惧（无台词，喘息）；段B 深呼吸 + 镇定一句 |

**规则**：
- 同一集里同一对角色的 `arc` 不要连用两次以上；
- `arc` 写进 `<ep>_shots.json` 只为台账与审阅，**不进提示词**（模型不认中文标签）；
- 导演台「审阅」面板显示 arc + 五问答案，导演在这里拍板。

---

## §四 演绎三层：身体 / 面板 / 声音 + 余韵

每句台词的演绎写成**三句英文 + 一句余韵**，顺序固定：身体 → 面部 → 声音 → `says, <d>…</d>` → 余韵。

### 4.1 身体（Body）——大动作向量，模型最稳

写重心、手、道具、步子。一个明确动作胜过五个微表情。
- `her hand tightens around the cup until the knuckles whiten`
- `he takes one step closer and stops, his weight on the front foot`
- `she sets the chopsticks down parallel, precisely, and does not look up`

### 4.2 面部（Face）——一个部位，不堆叠

Rule 58 的教训：微表情写得越多越细，模型越容易崩成夸张戏剧脸。**每句台词只写一个面部部位**：眼睛 / 下颌 / 嘴 / 眉，择一。
- 眼：`her eyes stay on the cup, then flick up to him for the first time and back down`
- 下颌：`his jaw tightens and releases`
- 嘴：`she presses her lips together, then lets the words out through her teeth`

禁用词：`subtle`, `micro-expression`, `nuanced`, `complex emotion`——模型会把它们演成舞台剧。

### 4.3 声音（Voice）——四选三

声音用**音高 / 语速 / 音量 / 呼吸或断裂**四个维度里至少写三个，禁止 `with emotion` / `emotionally`：
- `voice low and even, each word clipped, a breath before the last word`
- `quieter than before, slower, almost a whisper`
- `voice rises and cracks on the last word, then drops to a flat tone`
- `speaks fast and loud, breath audible between words`

### 4.4 余韵（Aftermath）——说完之后那 1 秒

台词说完，身体要落回一个可描述的状态，否则模型会让嘴继续动（咕哝）：
- `she does not look up`
- `he closes his mouth into a thin line and holds it`
- `her hand releases the cup slowly`

### 4.5 情绪 → 身体翻译表（节选，AI 必用）

| 中文意图 | ❌ 不要写 | ✅ 写成身体 | ✅ 写成声音 |
|---|---|---|---|
| 压抑怒 | angry but controlling | jaw tightens; knuckles white; breath slow and deliberate | voice low, flat, slower than natural |
| 委屈 | sad / wronged | lips pressed, chin slightly down, eyes wet but not falling | voice thin, a catch on the second word |
| 冷漠 | indifferent | body turned a quarter away, attention on a prop | short sentences, flat intonation, no rising endings |
| 恐惧 | scared | shoulders raised, breath shallow and quick, fingers trembling on an object | whisper, words spaced unevenly |
| 喜悦（克制） | happy | eyes crinkle before the mouth, a hand comes up to cover the smile | voice lighter and a little faster, breath laugh |
| 决绝 | determined | stands straighter, hands into fists at her sides | steady, slow, each word a full stop |
| 调侃 | teasing | head tilted, one eyebrow up, weight on one hip | quick, lilting, ends up |
| 羞耻 | ashamed | gaze on the floor, one hand at the neck | almost inaudible, sentences trail off |
| 哀求 | begging | one hand reaches out then curls back | trembling, rising at the end of every phrase |
| 疲惫 | tired | shoulders drop, a slow exhale, hand rubs the eye | low, slow, pauses mid-sentence |

---

## §五 听者回声与非说话者护栏

### 5.1 听者回声（Listener Echo）

**每一句台词，听者身上必须发生一件可感知的变化**：视线 / 呼吸 / 手里的道具 / 身体朝向 / 行动路径——五选一。没有回声 = 两个人各念各的。

回声写在说话句之后、下一句之前，用听者的 Subject 编号：
- `<Subject 2>'s smile falters; he shifts his weight to the back foot.`
- `<Subject 1> stops wiping the counter. Her hand stays where it is.`

### 5.2 非说话者护栏（防咕哝 / 串词，H3 头号音轨风险）

H3 会让画面里任何张嘴的角色念出台词，甚至让不开口的人咕哝。**每个有台词的段，所有不说话的在场人物必须显式写闭嘴**：
- 单人不说话：`<Subject 2> remains completely silent with his mouth closed, speaking no dialogue.`
- 两人都不说话（纯动作段）：`Neither character speaks; both mouths stay closed.`
- 画外音段里，画内人物必须闭嘴：`… while her lips remain completely closed.`（官方句式，见 §十一）

护栏每段必写一次，放在台词之后、段尾 guard 之前。

### 5.3 人数护栏

多角色段必须写 `Exactly two people in frame.`（按 cast 数）。防止参考图里的四格板漏出第四个人、或模型自己加人。

---

## §六 5 秒段预算与 AIRLOCK / LAND SETTLED

### 6.1 124 帧（5.17 s）怎么切

| 时间 | 内容 | 禁止 |
|---|---|---|
| 0.0 ~ 1.0 s | AIRLOCK：**没人说话**，身体事一件（呼吸、重心转移、手里道具动一下）——不是冻住 | 台词从第 0 帧开始（丢首音节） |
| 1.0 ~ 4.0 s | 台词 1~2 句 + 句间听者回声 | 第 3 句（必乱念） |
| 4.0 ~ 5.17 s | LAND SETTLED：台词说完、身体落回、回声完成 | 台词在段尾被截断 |

- 台词总字数 ≤ 16 个汉字（普通话约 3.5~4 字/秒），单句 ≤ 10 字；
- 一句台词**绝不跨段**；
- 3 秒插入镜（73 帧）不放台词，只放动作结果或证据；
- I2VA 段首帧已经把站位定住，AIRLOCK 可以缩到 0.5 s，但仍不能第 0 帧开口。

### 6.2 连续段的接缝

跨段连续（同机位同光位动作未断）用 AddGuide 接上一段末帧时，下一段开头的「保持上一段结束排布」描述必须**正向复现人数 / 位置 / 姿态 / 朝向**，不写「不得出现谁」这种缺席性描述——模型会把它画出来。

---

## §七 Quiet Acting 校准（吸收自 H3 社区实测）

| 演绎档位 | 适用 | 写法要点 | 常见崩法 → 对策 |
|---|---|---|---|
| **Quiet** | 对视、克制、告白、冷戏 | 一个明确小动作 + 一个面部部位 + 声音三维；给时长锚点 `holds for a breath` | 微笑→夸张咧嘴：删掉 smile 改写 eyes；停顿→蜡像：停顿期加手部动作；克制台词→肥皂剧腔：声音写 low / flat / clipped |
| **Mid** | 日常争吵、调侃、试探 | 身体前倾/后仰 + 音量变化 + 道具交互 | 情绪跳变：加一个可感知触发词 |
| **Big** | 爆发、追逐、打斗 | 大动作向量（步子、挥手、摔物）+ 大音量 + 喘息 | 过曝：单段只允许一次 Big，前后段回落 |

**一段一档**，不要在 5 秒里从 Quiet 跳 Big 而不给触发事件。

**导演心态 = 多 take + 策展**：生成式表演每次不同，同一提示词出 2~3 个 take，导演在台里挑。AI 不承诺「一次到位」。

---

## §八 文戏模板

### 8.1 镜头与运镜选择

| 场景类型 | 景别 | 运镜 | 理由 |
|---|---|---|---|
| 克制对白 / 冷幽默 | 中景双人同侧 | **locked-off** | 微表情 + 慢推会放大成舞台剧 |
| 认知 / 怀疑 / 情绪压力 | 近景 | slow push-in, small amplitude | 让压力落在脸上 |
| 关系变化（靠近 / 疏远） | 过肩正反打 | static，靠切镜 | 轴线纪律 |
| 情绪反转 | 特写反应镜（1~2 s，可独立 73 帧段） | static | 比台词更有力 |
| 沉默戏 | 中景 + 道具 | 极慢 truck 或 static | 身体事要可见 |

禁止叠加：pan + zoom + orbit + rack focus + 演员走动，一段最多一种运镜。

### 8.2 对话场的空间纪律

- 说话前确立：谁对谁说、互视 eyeline、身体朝向、180° 轴；
- 每句回复**可见地朝向前一说话人**（身体或视线至少一个转回来）；
- 拒绝朝镜头说话；
- 双人对话优先同侧 master 反复回归，reverse angle 只在对方反应本身就是戏时用。

### 8.3 沉默戏（无台词段）

- `lines: []`，但 **`action` 必须 ≥ 2 件身体事**（擦、系、看、放），每件带结果态；
- 护栏写 `Neither character speaks; both mouths stay closed.`；
- soundscape 写呼吸 / 布料 / 道具声；music 可以进（这是配乐发挥的地方）。

### 8.4 哭戏 / 颤抖

- 不写 `crying`，写 `eyes glisten, one tear reaches the jaw before she wipes it with the back of her hand`；
- 不写 `trembling voice`，写 `voice catches on the second word, then she finishes the sentence slower and flatter`；
- 不写 `sobbing`——模型会演成嚎。

### 8.5 争吵戏

- 允许叠话：`(S1,S2)` 合唱形式只用于两人同时喊同一句；真正的插话用两句相邻 + `cutting in before <Subject 1> finishes`；
- 争吵后必留一个静场段（73 帧）：两人都不说话，只有呼吸——这是观众消化点。

---

## §九 武戏模板

### 9.1 单步动作链

H3 一段只能可靠完成**一个动作结果**。动作链 `冲→跳→踢→落地` 拆成两段：段 A「冲 + 起跳」，段 B「踢中 + 落地」。每段只写**最后一格动作和结果态**，不写过程：
- ✅ `his boot connects with the man's chest; the man leaves the ground and lands on his back two meters away`
- ❌ `he runs, jumps, kicks, and the man falls`

否定护栏三连（照 h3-adapter.md）：`does not repeat the kick / does not swing a second time / does not stand back up in this shot`。

### 9.2 打击感

- 打击瞬间**无台词**，只有 soundscape 的 impact；
- 接触写成结果 + 身体反应方向：`head snaps to the left`，不写 `gets punched`；
- 肢体数量护栏：`Exactly two people in frame, two arms each, no extra limbs.`

### 9.3 运镜

| 动作类型 | 运镜 | 备注 |
|---|---|---|
| 追逐 | tracking, same speed as runner, slight shake | 背景运动向量足够大 |
| 对峙 | static 或极慢 arc | 武戏里的文戏，按 §八 |
| 打击 | static 中景 | 慢推会糊 |
| 倒地结果 | locked-off 全景 | 留 1 s 结果态 |

### 9.4 声音

- 武戏 soundscape 必写：呼吸（`breathing hard` / `panting`）、布料、鞋底、撞击、环境；
- 非语言人声写进 soundscape：`a short grunt from <Subject 1> on impact`——**不要**用 `<d>` 包裹叹词；
- 台词只在打击前后 ≥ 1 s 处出现，≤ 6 字。

### 9.5 武戏里的情绪

武戏不是没情绪：出手前的 1 秒决定人物。写 `his shoulders drop half an inch before he swings`（疲惫 / 决绝）、`her chin lifts`（挑衅）。这是 Quiet 校准在武戏里的用法。

---

## §十 数据契约：`04_feed/<ep>_shots.json`（v2）

`build_h3_shots.py` 读以下字段。**加粗为 v2 新增**，旧字段保持兼容（`lines` 仍接受 `[[S1, "台词"]]`）。

```json
{
  "id": "S03",
  "seconds": 5.17,
  "mode": "ref2va",
  "first_frame": null,
  "place": "kitchen_night",
  "cast_ids": ["lin", "zhou"],
  "prop_ids": ["cup"],
  "camera": "A locked-off medium two-shot at eye level, <Subject 1> frame left seated, <Subject 2> frame right standing",
  "casting": "<Subject 1> sits at the table with her back half-turned to <Subject 2>; her right hand rests on the cup. <Subject 2> stands a step behind her, hands at his sides.",
  "arc": "repressed_burst",
  "beat": {"before": "压抑", "trigger": "周提到女儿的名字", "after": "失守"},
  "action": "For the first second nobody speaks: <Subject 1> turns the cup a quarter turn on the table; <Subject 2>'s weight shifts to his front foot.",
  "lines": [
    {"speaker": "S1", "text": "你走吧。",
     "body": "her hand tightens around the cup until the knuckles whiten",
     "face": "her eyes stay on the cup",
     "delivery": "voice low and even, each word clipped, a breath before the last word",
     "after": "she does not look up",
     "echo": "<Subject 2>'s smile falters; he shifts his weight to the back foot"}
  ],
  "listener_echo": {"S2": "<Subject 2> stops smiling"},
  "silence_before": 1.0,
  "silence_after": 1.2,
  "offscreen": [{"speaker": "S1", "text": "...", "delivery": "..."}],
  "guard": "No subtitles, no on-screen text.",
  "sound": "A refrigerator hums; the cup scrapes once on the wood; his breath is audible.",
  "music": "N/A"
}
```

字段说明：
- `mode`：`ref2va`（默认，六段）| `i2va`（三段，需 `first_frame` 指向 `02_assets/h3_frames/*.png`）；
- `lines[].delivery` **必填**（声音三维），缺则 build 报错；`body` / `face` / `after` 至少填一个；
- `lines[].echo`：这句说完后听者的变化（也可用段级 `listener_echo` 按 speaker 给）；
- `beat`：中文，只进台账和审阅面板，不进提示词；
- `silence_before / after`：秒数，只用于预算校验（AIRLOCK / LAND SETTLED），不进提示词；
- `guard`：否定护栏（字幕 / 画内字 / 多余肢体等）。

---

## §十一 输出模板（`build_h3_shots.py` 产出）

### 11.1 Ref2VA 六段（有参考图）

```
subject_definitions: Characters and wardrobe, keep identical in every shot: <Subject 1> is Lin, a 32-year-old woman with shoulder-length black hair, wearing a grey wool cardigan over a white shirt and dark trousers; <Subject 2> is Zhou, a 38-year-old man with short cropped hair, wearing a black bomber jacket over a dark tee and jeans. <Subject 1> is Lin, whose face, hair, build and age come from <Picture 1>; Lin wears a grey wool cardigan over a white shirt and dark trousers. <Subject 2> is Zhou, whose face, hair, build and age come from <Picture 2>; Zhou wears a black bomber jacket over a dark tee and jeans. <Subject 1> and <Subject 2> are not separate people from any other reference. [可选：<Subject 3> is the location defined by <Picture 3>: a small kitchen at night, …]

summary: [reference generation] The target video is a 5.17-second single continuous shot, no cuts, of <Subject 1> and <Subject 2> in the kitchen at night. Exactly two people in frame.

retention_analysis: <Subject 1> (appears in [Shot 1]): fully_preserved - the same face, hair, age and clothes as <Picture 1>, no restyling, no re-casting. <Subject 2> (appears in [Shot 1]): fully_preserved - the same face, hair, age and clothes as <Picture 2>, no restyling, no re-casting.

detailed_description: [Shot 1] Live-action, cinematic. A locked-off medium two-shot at eye level, <Subject 1> frame left seated, <Subject 2> frame right standing. The place is a small kitchen at night: a single warm bulb over the table, a refrigerator frame right, a window with rain frame left. <Subject 1> sits at the table with her back half-turned to <Subject 2>; her right hand rests on the cup. <Subject 2> stands a step behind her, hands at his sides. For the first second nobody speaks: <Subject 1> turns the cup a quarter turn on the table; <Subject 2>'s weight shifts to his front foot. <Subject 1>, her hand tightening around the cup until the knuckles whiten, her eyes staying on the cup, voice low and even, each word clipped, a breath before the last word, says, <d>[Chinese] 你走吧。</d> She does not look up. <Subject 2>'s smile falters; he shifts his weight to the back foot. <Subject 2>, one step closer and stopping, his jaw tightening, voice quieter than before, slower, almost a whisper, says, <d>[Chinese] 我不会走。</d> He closes his mouth into a thin line and holds it. Neither character speaks again; both mouths stay closed through the final frame. No subtitles, no on-screen text.

overall_soundscape: A refrigerator hums steadily; the cup scrapes once on the wood; his breath is audible when he steps closer; rain ticks against the window throughout.

non_diegetic_music: N/A
```

### 11.2 I2VA 三段（首帧锁脸）

```
For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.

integrated_multimodal_description: [Shot 1] Live-action, cinematic. The first frame is <Picture 1>: a medium close-up of Lin, a 32-year-old woman with shoulder-length black hair, wearing a grey wool cardigan over a white shirt, seated frame left at a kitchen table at night, a white cup under her right hand, a single warm bulb overhead, exactly one person in frame. From the first frame onward, she turns the cup a quarter turn without looking at it, then lifts her eyes toward the camera-left edge where an off-screen man stands. Lin (S1), her hand tightening until the knuckles whiten, voice low and even, each word clipped, says, <d>[Chinese] 你走吧。</d> She does not look away. Her lips close and stay closed through the final frame. The man (S2) says in an off-screen voiceover, <d>[Chinese] 我不会走。</d> while her lips remain completely closed. No subtitles, no on-screen text.

overall_soundscape: A refrigerator hums steadily; the cup scrapes once on the wood; rain ticks against the window throughout.

non_diegetic_music: N/A
```

### 11.3 画外音官方句式（替换旧写法）

- 旧：`a man's voice from off-screen, close and natural (S1) says, <d>…</d>`
- **官方**：`The man (S2) says in an off-screen voiceover, <d>[Chinese] 我不会走。</d> while her lips remain completely closed.`
- 画外音说话人不定义 Subject、不喂参考图；身份用一句英文短語（`The man` / `A woman` / `A child's voice`）。

### 11.4 配乐

- 无配乐一律 `N/A`（不是 `None.`）；
- 有配乐写乐器 + 速度 + 动态：`A solo cello enters on the second line, slow, and swells once after the door closes.`

---

## §十二 机检 H8~H15（`validate_prompt.py --model h3`）

| 码 | 级别 | 判据 | 修法 |
|---|---|---|---|
| H8 零演绎 | **FAIL** | 任一 `<d>` 前 160 字符内无声音词（voice / tone / pace / whisper / quiet / loud / breath / trembl / steady / clipped / slow / fast / soft / low / flat / sharp / calm / cold / warm / shak / almost / laugh / sigh / sob / swallow / pause …） | 补 §4.3 声音三维 |
| H9 无听者回声 | WARN | 两句 `<d>` 之间（间隔 >12 字符）无回声词（silent / remains / still / watch / look / gaze / turn / shift / jaw / breath / hand / falters / stops / eyes / lips / fingers / grip / shoulders） | 在下一句前插 §5.1 回声句 |
| H10 乒乓球 | **FAIL** | ≥3 个 `<d>`，且 (a) 彼此间无任何身体/面部句，或 (b) 所有 delivery 词完全相同 | 改 `arc`，至少一处转折 + 回声 |
| H11 服装锁缺失 | WARN | 六段 `subject_definitions` 前 900 字符（三段前 600）内无 `wears` 或 `wardrobe`+`identical/same` | 补 §11.1 开头句 |
| H12 画外音句式 | **FAIL** / WARN | 出现 `from off-screen` 旧句式 → FAIL；`off-screen voiceover` 后 220 字符内缺 `lips remain completely closed` → WARN | 改 §11.3 官方句式 |
| H13 咕哝护栏 | WARN | 有 `<d>` 且画面 ≥2 人（`Exactly N people` 或 ≥2 个 `<Subject>`），但全文无 `silent / mouth closed / lips stay closed / speaks again` | 补 §5.2 护栏 |
| H14 配乐写法 | WARN | `non_diegetic_music` 为 `None.`/`none`/空 | 改 `N/A` 或写乐器句 |
| H15 中文泄漏 | **FAIL** | `<d>…</d>` 之外任何行含汉字（含中文标点）——模型会把它念成台词（`h3-production-pitfalls.md` 坑 A） | 工程指令/备注全部改英文，中文只留在 `<d>[Chinese] …</d>` 内 |

H8 / H10 / H12 / H15 为 FAIL，出稿前必须清零。H3（音频段非空）同时放行 `N/A`；H5 时长 3~15s，<4s 仅允许无台词插入镜。

---

## §十三 常见错误对照

| 症状 | 根因 | 处方 |
|---|---|---|
| 两人轮流念稿，语气一样 | 模板零演绎 | `delivery` 三维 + `arc` + `echo` |
| 不说话的人嘴在动 / 念出台词 | 没写闭嘴护栏 | §5.2 每段必写 |
| 画面多出第三个人 | 人数护栏缺失 / 四格板漏格 | `Exactly N people in frame` + 用 `h3_refs/` 单图 |
| 微笑变成咧嘴 | 面部堆叠 / 写了 smile | 只写 eyes，删 smile |
| 停顿变蜡像 | 停顿期无身体事 | AIRLOCK 期加手部动作 |
| 台词第一字被吃 | 第 0 帧开口 | `silence_before ≥ 1.0` |
| 第三句被念成别的 | 5 秒段塞 3 句 | ≤2 句 / ≤16 字 |
| 台词被读成"念提示词" | 提示词里有裸中文 | 全英文，中文只在 `<d>` 内 |
| 武戏手脚穿模 | 动作链多步 / 无肢体护栏 | §9.1 单步 + 三连否定 |
| 哭戏嚎啕 | 写了 sobbing / crying | §8.4 写身体结果 |

---

## §十四 来源与法律边界

- **官方格式**：以本机 `h3-prompt-writing` 技能 `references/base-en.txt` / `ref-en.txt` 为准（MiniMax 官方 VIDEO_PROMPT_WRITING_GUIDE 的本地镜像）。本文件所有英文提示词样例均为按官方格式**自行撰写**。
- **方法论吸收（只取概念，不搬原文）**：
  - H3 社区制作指南（malcolmrey/various · h3-center，v2.10）——Rule 14 Show-Don't-Tell、Rule 58 Quiet Acting 崩法与多 take 策展心态；
  - joeygambino/MiniMax-H3-Multishot-Workflow README——AIRLOCK / LAND SETTLED 边界预算、台词不跨镜；
  - Songssx/ComfyUI-MiniMaxH3-TimelineDirector Agent 规范——正向人物清单复现、不堆缺席性描述；
  - 中文表演提示词社区（biaoqing-yanyi-skill、wan3-emotion-shotlist）——「每句台词是关系动作」「对手回声」两个概念。
- **禁止**：复制上述任何仓库的提示词原文、代码、示例库进本技能；引用真人姓名 / 真人肖像作为表演参考；按特定演员的音色或形象写 `delivery`。
- 本文件不涉及平台发布规则；AI 标识等合规要求以上架时平台规则为准（见 `platform-publishing` 相关文件）。
