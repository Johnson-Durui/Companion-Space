# G4a 视觉素材提示词清单（老师房间 × 4 时段 / 学习地图 / 空状态插画）

> 适用工具：OpenAI Images 2.6（及其他支持高分辨率风格一致性的静图模型）。
> 产出用途：Companion Space G4b 今天页、候课大厅、陪伴自习室、学习地图与空状态插画。
> 通用硬规格：
> - **房间背景图**：全出血横版 `16:9`（桌面端 `1920x1080`）或竖版 `9:16`（手机端 `1080x1920`），导出 WebP 质量 `78-82`，**单张体积 ≤ 300 KB**；前端叠加轻微虚化与低饱和处理，保证前景卡片与文字清晰可读。
> - **禁止元素（所有提示词统一附加）**：`no people, no characters, no text, no letters, no numbers, no watermark, no logo, no signature, no frame border, no UI overlay. Original artwork only; do not imitate any existing franchise, studio, or copyrighted design.`
> - **许可登记**：所有者生成的静图导入 `assets/` 前，须逐一登记至 `assets/avatars/LICENSES.md`（或对应素材许可表）。

---

## 0. 通用四时段光照覆写模板（用于从每间房的默认图生成早/午/晚/夜四态）

在 Images 2.6 中，先用各老师的 **基础房间提示词** 生成默认底图（作为 `Image 1`），再严格从 **`Image 1`** 分别生成其余三个时段（不要连续套娃改图，以免物体漂移）：

- **清晨 (`morning`)**：
  ```text
  Use case: time-of-day relighting of an empty study room background for an educational app.
  Input images: Image 1 is the approved room interior.
  Change only: the lighting and outdoor sky tone to crisp early morning (07:30) — cool pale-blue sky outside the window, fresh diagonal morning sunlight beams across the desk, soft clean shadows, slightly lower contrast, indoor desk lamps switched off.
  Keep unchanged: exact room layout, camera angle, furniture placement, props, and illustration brushwork from Image 1.
  Avoid: people, characters, text, letters, watermark, UI elements.
  ```
- **午后 (`afternoon`)**：
  ```text
  Use case: time-of-day relighting of an empty study room background for an educational app.
  Input images: Image 1 is the approved room interior.
  Change only: the lighting and outdoor sky tone to clear bright afternoon (14:30) — sunlit airy daylight streaming steadily from the window, soft bounce light on books and walls, calm balanced saturation.
  Keep unchanged: exact room layout, camera angle, furniture placement, props, and illustration brushwork from Image 1.
  Avoid: people, characters, text, letters, watermark, UI elements.
  ```
- **傍晚 (`evening`)**：
  ```text
  Use case: time-of-day relighting of an empty study room background for an educational app.
  Input images: Image 1 is the approved room interior.
  Change only: the lighting and outdoor sky tone to golden hour early evening (18:15) — warm low-angle amber sunset light entering from the window, long gentle warm shadows, subtle cozy glow beginning to appear from the indoor desk lamp.
  Keep unchanged: exact room layout, camera angle, furniture placement, props, and illustration brushwork from Image 1.
  Avoid: people, characters, text, letters, watermark, UI elements.
  ```
- **夜晚 (`night`)**：
  ```text
  Use case: time-of-day relighting of an empty study room background for an educational app.
  Input images: Image 1 is the approved room interior.
  Change only: the lighting and outdoor sky tone to quiet late night (21:30) — deep indigo starry night sky outside the window, warm soft pool of amber light from the indoor desk lamp illuminating the study desk and nearby props, calm restful shadows around the room edges.
  Keep unchanged: exact room layout, camera angle, furniture placement, props, and illustration brushwork from Image 1.
  Avoid: people, characters, text, letters, watermark, UI elements.
  ```

---

## 1. 十六位老师的专属房间（基础场景提示词 + 四时段要点）

> 01–12 严格对齐 `tools/tutorpack/tutors-data.json` 中的房间道具方位；13–16 对齐 G5 原创木偶形象设定。所有房间画面均为**无人空景**，中心留出柔和景深区供前端叠放老师形象与今天页卡片。

### 01 · 雪川 (`tutor-xuechuan`) · 淡蓝观星阅读室
- **默认底图时段**：`afternoon`（另出 `morning / evening / night`）
- **风格**：Bright translucent watercolor anime background with fine lavender-grey ink lines, soft atmospheric depth, muted low-saturation palette suitable for UI backdrop.
- **基础房间提示词 (16:9)**：
  ```text
  Empty pale-blue astronomy reading room interior, eye-level slightly wide background shot, center desk area kept calm and softly out of focus for foreground overlay. On the left side stands a delicate brass-and-ivory celestial globe beside tidy pale-wood shelves holding unlabelled star-chart scrolls and blank pale notebooks. On the right side stands a slim brass refractor telescope aimed toward a tall bright paned window with airy sheer curtains and distant soft clouds. Bright translucent watercolor anime illustration with fine lavender-grey line art, gentle high-key afternoon daylight, soft painterly shadows, serene quiet mood. No people, no characters, no text, no letters, no logos, no borders.
  ```

### 02 · 沈砚 (`tutor-shenyan`) · 胡桃木沉思书房
- **默认底图时段**：`evening`（另出 `morning / afternoon / night`）
- **基础房间提示词 (16:9)**：
  ```text
  Empty refined walnut-wood study room interior, eye-level wide background shot with calm uncluttered center depth. On the left side rise floor-to-ceiling dark walnut bookshelves lined with neat unlabelled leather-bound volumes and a small brass sandglass. An empty cognac brown leather armchair sits slightly off-center beside a tidy walnut desk. On the right side is a tall window showing warm golden-hour sunset glow beside a brushed-brass desk lamp with an emerald-green glass shade. Rich dark-toned anime background illustration with clean ink contours and painterly shading, restrained contrast, calm focused atmosphere. No people, no characters, no text, no letters, no logos, no borders.
  ```

### 03 · 岚玥 (`tutor-lanyue`) · 紫藤拱窗画室书斋
- **默认底图时段**：`afternoon`（另出 `morning / evening / night`）
- **基础房间提示词 (16:9)**：
  ```text
  Empty serene fantasy-classic literature study interior, eye-level wide background shot with soft depth of field in the center. Behind an ivory carved wooden writing chair rises a tall graceful arched window draped outside with cascading pale lilac wisteria blossoms filtering luminous soft daylight. On the left are ivory shelves with rolled blank parchment scrolls and a pearly ceramic vase; on the right rests a delicate glass lantern on a low side table. Delicate fine-lined anime background painting in pearly gouache tones, calm lilac and ivory palette. No people, no characters, no text, no letters, no logos, no borders.
  ```

### 04 · 初棠 (`tutor-chutang`) · 晴窗春日阅读角
- **默认底图时段**：`morning`（另出 `afternoon / evening / night`）
- **基础房间提示词 (16:9)**：
  ```text
  Empty sunlit cozy reading nook interior, eye-level wide background shot with airy soft-focus middle ground. On the left sits a light honey-oak bookshelf with pastel cloth-bound books, a glass bud vase holding a flowering pink begonia twig, and woven baskets. On the right is a bright spring window framed by soft cream linen curtains swaying gently, showing soft blossoms outside. Luminous hand-painted 2D anime background with delicate pink-lilac line art, warm fresh spring daylight, welcoming and uncluttered mood. No people, no characters, no text, no letters, no logos, no borders.
  ```

### 05 · 青衡 (`tutor-qingheng`) · 雾竹木格书斋
- **默认底图时段**：`afternoon`（另出 `morning / evening / night`）
- **基础房间提示词 (16:9)**：
  ```text
  Empty tranquil modern Chinese ink-and-color scholar study interior, eye-level wide background shot with calm breathing space at center. On the left sit pale-stone wooden shelves holding unlabelled thread-bound celadon books and a small celadon porcelain pot of slender bamboo shoots. On the right is a traditional wooden lattice window looking out onto misty green bamboo groves casting gentle soft shadows across the pale plaster wall. Refined modern Chinese ink-and-color anime background with precise line art and a muted jade and stone-white palette. No people, no characters, no calligraphy, no text, no letters, no seals, no borders.
  ```

### 06 · 澜音 (`tutor-lanyin`) · 蓝调声学工作室
- **默认底图时段**：`night`（另出 `morning / afternoon / evening`）
- **基础房间提示词 (16:9)**：
  ```text
  Empty contemporary blue-hour sound design studio interior, eye-level wide background shot with clean mid-frame depth. Acoustic wooden slat panels and sleek studio monitor speakers line the background wall softly out of focus. On the left sits a neat rack of minimalist audio gear with subtle cobalt indicator dots; on the right sits a warm amber architectural desk lamp beside a tall window overlooking a twilight indigo skyline. Graphic contemporary 2D anime background with clean shapes and balanced ultramarine-and-amber lighting. No people, no characters, no text, no numbers, no logos, no borders.
  ```

### 07 · 凌曜 (`tutor-lingyao`) · 落日天台社团书屋
- **默认底图时段**：`evening`（另出 `morning / afternoon / night`）
- **基础房间提示词 (16:9)**：
  ```text
  Empty sunlit rooftop clubroom study interior at late afternoon, eye-level wide background shot with open uncluttered center. On the left stand warm cedar wooden shelves holding neat blank notebooks and a gleaming brass armillary sphere. On the right stretches a wide glass clubroom window glowing with golden-rose sunset clouds and distant city rooftops. High-detail contemporary anime film background with crisp cel-painterly shading and warm atmospheric twilight rays. No people, no characters, no text, no chalkboard writing, no logos, no borders.
  ```

### 08 · 夏星野 (`tutor-xiaxingye`) · 晴夏绿植学习角
- **默认底图时段**：`afternoon`（另出 `morning / evening / night`）
- **基础房间提示词 (16:9)**：
  ```text
  Empty bright summer study corner interior, eye-level wide background shot with soft sunlit center space. On the left stand white-and-maple bookshelves decorated with healthy green potted plants, a ceramic sunflower pot, and neatly stacked blank notebooks. On the right is a large sunny window opening onto vivid blue summer sky and bright sunlit green leaves. Luminous Japanese youth anime film background with warm line art and airy cel-painterly shading, fresh and uplifting mood. No people, no characters, no text, no posters with words, no logos, no borders.
  ```

### 09 · 顾清晏 (`tutor-guqingyan`) · 玻璃花房阅览室
- **默认底图时段**：`morning`（另出 `afternoon / evening / night`）
- **基础房间提示词 (16:9)**：
  ```text
  Empty elegant glasshouse-style academic reading room interior, eye-level wide background shot with poised spacious center. On the left stand tall dark mahogany bookshelves with subtle brass trim and an ornate glass terrarium containing delicate ferns. On the right rises a luminous arched iron-and-glass conservatory window streaming pale-blue morning daylight across polished wooden floorboards. Exquisite contemporary anime background illustration with fine silver-ink contours and pearlescent painterly shading. No people, no characters, no text, no letters, no logos, no borders.
  ```

### 10 · 唐零 (`tutor-tangling`) · 暮色创客工作台
- **默认底图时段**：`night`（另出 `morning / afternoon / night`）
- **基础房间提示词 (16:9)**：
  ```text
  Empty cozy twilight maker studio interior, eye-level wide background shot with softly blurred center space. On the left sits a dark slate pegboard shelf softly lit by a warm lavender globe lamp, holding tidy mint-and-white storage boxes and geometric polyhedron ornaments. On the right sits a twilight window paired with a warm amber articulated desk lamp casting cozy rim light across a clean workbench. Vibrant modern Japanese anime studio background with crisp expressive linework and balanced teal, lavender, and amber lighting. No people, no characters, no screen text, no letters, no logos, no borders.
  ```

### 11 · 鹿眠 (`tutor-lumian`) · 秋阳木质阁楼书角
- **默认底图时段**：`afternoon`（另出 `morning / evening / night`）
- **基础房间提示词 (16:9)**：
  ```text
  Empty heartwarming wooden attic study nook interior, eye-level wide background shot with cozy uncluttered center depth. On the left sit warm honey-pine shelves decorated with cream ceramic jars holding golden autumn dried flowers, daisies, and knitted coasters. On the right is a charming slanted wooden attic skylight window streaming soft golden-autumn sunlight onto a cream woven rug and tidy wooden desk. Heartwarming hand-painted healing 2D anime background with warm-sepia line art and soft golden watercolor shading. No people, no characters, no text, no letters, no logos, no borders.
  ```

### 12 · 苏绯羽 (`tutor-sufeiyu`) · 夕阳落地窗研习室
- **默认底图时段**：`evening`（另出 `morning / afternoon / night`）
- **基础房间提示词 (16:9)**：
  ```text
  Empty crisp late-afternoon academy council study interior, eye-level wide background shot with calm centered negative space. On the left stand tall dark-timber bookcases with neatly aligned ivory and midnight-navy folders and a small brass feather stand. On the right rises a tall floor-to-ceiling window bathed in crisp golden-amber late-afternoon sunlight casting long clean geometric light bars across the desk. Polished modern 2D anime background with crisp dark-burgundy ink lines and radiant golden-hour painterly shading. No people, no characters, no text, no letters, no logos, no borders.
  ```

### 13 · 团团 (`tutor-panda`) · 竹林阳光毛绒书屋
- **默认底图时段**：`morning`（另出 `afternoon / evening / night`）
- **基础房间提示词 (16:9)**：
  ```text
  Empty cozy children's picture-book bamboo study playroom interior, eye-level wide background shot with calm soft center space. Rounded natural blond-wood shelves on the left hold woven bamboo baskets, colorful blank picture books, and a small potted bamboo shoot. On the right is a wide rounded cottage window framed by soft sage curtains, overlooking a sunlit misty green bamboo grove with gentle floating sunbeams. Soft pastel gouache storybook illustration style with rounded cozy shapes, warm cream and bamboo-green palette. No people, no animals, no characters, no text, no letters, no borders.
  ```

### 14 · 绒绒 (`tutor-rabbit`) · 暖阳毛绒树屋书角
- **默认底图时段**：`afternoon`（另出 `morning / evening / night`）
- **基础房间提示词 (16:9)**：
  ```text
  Empty heartwarming storybook treehouse reading corner interior, eye-level wide background shot with clean soft-focus center. Curved birchwood walls hold pastel knit cushions, a woven basket of fresh clover leaves, and a cute mushroom-shaped ceramic desk lamp on the left. On the right is a round hobbit-like wooden window draped in soft cream lace looking out onto a sunny meadow of daisies and fluffy clouds. Cozy hand-painted picture-book gouache illustration in warm cream, peach, and meadow-green tones. No people, no animals, no characters, no text, no letters, no borders.
  ```

### 15 · 星盾侠 (`tutor-hero`) · 星盾六边形观测基地
- **默认底图时段**：`afternoon`（另出 `morning / evening / night`）
- **原创合规约束**：严禁出现银红配色、胸口圆形指示灯、奥特曼基地或圆谷风元素；坚持**钴蓝 + 暖金 + 六边形几何星盾**原创美术语言。
- **基础房间提示词 (16:9)**：
  ```text
  Empty bright futuristic-friendly hero observatory study base interior, eye-level wide background shot with open calm center space. Architectural walls feature clean matte pearl-white and cobalt-blue hexagonal geometric panels accented with warm brushed-gold light strips. On the left stands a tidy display alcove holding a hexagonal geometric prism compass and blank tactical notebooks; on the right rises a panoramic slanted observatory window overlooking a bright blue sky with soft white clouds and sunlit mountain peaks. Clean modern sci-fi storybook anime background, uplifting cobalt-blue and warm-gold palette. No people, no characters, no red-and-silver patterns, no text, no numbers, no logos, no borders.
  ```

### 16 · 滴答 (`tutor-robot`) · 青琥珀像素创意工坊
- **默认底图时段**：`morning`（另出 `afternoon / evening / night`）
- **基础房间提示词 (16:9)**：
  ```text
  Empty playful rounded retro-futuristic study workshop interior, eye-level wide background shot with clean uncluttered center space. Smooth rounded matte-cream and soft-teal curved shelves on the left hold colorful geometric wooden blocks, a cute glowing amber-pixel desk clock without readable digits, and tidy stationery trays. On the right is a wide rounded-corner window letting bright cheerful daylight spill onto a clean pale desk with subtle teal-and-amber accents. Clean friendly 2D vector-painterly storybook background, bright joyful teal, cream, and warm-amber palette. No people, no robots, no characters, no readable digits, no text, no logos, no borders.
  ```

---

## 2. 学习地图分龄视觉主题（Journey Map 背景插画 · 3 套主题）

> 地图底图仅提供地形、海域/纸面与章节群岛氛围；所有章节节点、掌握度颜色（红→琥珀→翠绿）与阶段关卡徽标由前端 SVG/DOM 数据驱动叠绘，**底图中绝对不要画文字、数字或固定路线点**。输出 `16:9` WebP ≤ 260 KB。

### 2.1 `primary` · 童趣主题：阳光浮岛群岛图 (`map-theme-primary.webp`)
```text
Top-down angled illustrated storybook archipelago map background for a friendly learning journey, wide 16:9 canvas. Calm pastel turquoise shallow sea dotted with five gentle grassy floating islands featuring tiny cozy landmarks: a wooden treehouse hill, a bamboo bridge pond, a windmill meadow, a stone lighthouse cove, and a sunlit observatory peak. Soft fluffy cream clouds drift near the far edges. Warm gouache children's picture-book illustration style, generous smooth sea and meadow negative space so UI nodes stay legible, low-contrast calm saturation. No characters, no paths with arrows, no numbers, no text, no letters, no UI pins, no borders.
```

### 2.2 `teen` · 青春主题：手绘学园星海航图 (`map-theme-teen.webp`)
```text
Atmospheric hand-painted anime watercolor academy campus and coastal hills map background, wide 16:9 canvas. Viewed from a gentle elevated three-quarter perspective: warm cream paper texture blended with soft indigo bay water, stepped botanical terraces, a sunlit rooftop observatory, a clocktower courtyard, a glass conservatory garden, and subtle golden dotted constellation arcs in the upper corner. Crisp delicate ink lines with airy translucent watercolor washes, balanced low-to-medium saturation so colored progress nodes stand out clearly. No characters, no text, no labels, no numbers, no UI badges, no borders.
```

### 2.3 `adult` · 沉静主题：建筑等高线与静谧书案蓝图 (`map-theme-adult.webp`)
```text
Minimalist refined editorial desk-map background, wide 16:9 canvas. Subtle warm-alabaster cotton paper surface overlaid with delicate architectural topographic contour lines, fine muted-teal and warm-slate elevation grids, faint compass rose hairlines at the bottom-left corner, and soft directional daylight shadow from a window mullion across the upper right. Ultra-clean modern Japanese editorial illustration style, calm low-contrast neutral palette maximizing legibility for progress markers and high-leverage topic cards. No text, no numbers, no labels, no characters, no heavy clutter, no borders.
```

---

## 3. 空状态与“老师探头”配套静图（Empty States & Tutor Peek · ≤ 150 KB/张）

> 用于无课程、无到期复习卡、今日任务全清、陪伴自习室待机与弱网降级提示。所有画面保持柔和留白与透明/暖白底融合感，不画人物正脸（人物由既有 `expr_*` 探头裁切叠加，确保与当前选定老师实时一致）。

### 3.1 空书架：还没有导入课程 (`empty-no-courses.webp`, 4:3)
```text
Minimalist warm editorial spot illustration on a pure soft-alabaster (#F6F5F2) background: an inviting light-oak desktop bookstand with two neatly standing pastel blank notebooks, a sharpened pencil, and a small potted green sprout waiting beside an open empty space ready for a new book. Soft hand-painted watercolor anime prop style, delicate clean line art, gentle warm daylight shadow, generous surrounding margin. No people, no text, no letters, no borders.
```

### 3.2 复习清零：今日卡片全部完成 (`empty-review-cleared.webp`, 4:3)
```text
Minimalist cheerful editorial spot illustration on a pure soft-alabaster (#F6F5F2) background: a neatly closed wooden flashcard index box tied with a soft emerald ribbon, resting beside a warm ceramic teacup with a gentle curl of steam and three small golden star stickers resting on the desk. Warm hand-painted watercolor illustration, crisp peaceful mood, generous blank margin. No people, no text, no letters, no borders.
```

### 3.3 今日任务全清：收工小确幸 (`empty-today-complete.webp`, 4:3)
```text
Minimalist heartwarming editorial spot illustration on a pure soft-alabaster (#F6F5F2) background: a closed cloth-bound journal with a gold bookmark ribbon peeking out, a tiny brass bell, and a glass jar glowing gently with five warm firefly-like light dots beside a sprig of blossom. Soft translucent gouache anime prop style, calm triumphant mood, generous whitespace. No people, no text, no letters, no borders.
```

### 3.4 自习室准备就绪 (`empty-study-room-ready.webp`, 4:3)
```text
Minimalist cozy editorial spot illustration on a pure soft-alabaster (#F6F5F2) background: a clean wooden study desk corner holding a warm glowing brass desk lamp, a minimalist analog hourglass, a folded blanket corner, and an open blank checklist pad with a wooden pen. Soft hand-painted anime prop style, quiet inviting atmosphere, generous clean margin. No people, no text, no numbers, no letters, no borders.
```

### 3.5 服务降级或离线温和提示 (`empty-service-degraded.webp`, 4:3)
```text
Minimalist gentle editorial spot illustration on a pure soft-alabaster (#F6F5F2) background: a tiny paper boat resting calmly on still pale-teal water beside a miniature glowing brass lantern and a neatly coiled twine rope, evoking calm pause and safe local shelter rather than alarm. Soft watercolor anime prop style, soothing neutral palette, generous whitespace. No people, no text, no warning triangles, no letters, no borders.
```

---

## 4. 验收与体积预算自检表

| 类别 | 目标数量 | 画幅与尺寸 | 导出格式与体积上限 | 验收要点 |
|---|---|---|---|---|
| 老师房间背景 | 16 位 × 4 时段 = 64 张 | `16:9` (`1920x1080`) + 可选 `9:16` 裁切 | WebP ≤ 300 KB / 张 | 无人空景；四时段家具零漂移；画面无文字；前景叠加白字/深字卡片不花眼 |
| 学习地图主题 | 3 套 (`primary` / `teen` / `adult`) | `16:9` (`1920x1080`) | WebP ≤ 260 KB / 张 | 无文字无数字无预设箭头；留白充足，红/黄/绿掌握度节点对比度清晰 |
| 空状态插画 | 5 张 | `4:3` (`960x720`) | WebP ≤ 150 KB / 张 | 浅暖白底无缝融合；无文字无人物正脸（配合老师探头组件使用） |
| 原创与许可 | 全部素材 | — | 登记 `LICENSES.md` | 零第三方版权元素；`tutor-hero` 基地零银红/圆灯/奥特曼视觉元素 |
