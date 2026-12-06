# 渲染指南

渲染脚本使用 Python 3、FFmpeg（含 libass 和 libx264）及 ffprobe。Windows 默认使用 Microsoft YaHei。其他系统可在时间线的 `font` 中填入已安装的中文字体，如 Noto Sans CJK SC。默认输出 1920×1080 和 30 fps，可按素材调整 `fps`，例如为 15 fps 的录屏设为 15。先转写和确定剪点，再填写时间线。

```text
python <skill目录>/scripts/render.py <时间线.json> <成片.mp4>
```

[时间线样例](../assets/timeline.example.json)中的文件名、剪点与裁切应换成当前素材。主级的 `source` 可为绝对路径，也可相对于时间线文件。素材不同的镜头可单独填 `source`。镜头按数组顺序拼接。

| 镜头 `layout` | 用途 | 字段 |
| --- | --- | --- |
| `sidebar` | 左边放要点，右边放实录，这是默认版式 | `heading` 为一两行要点，`detail` 可补一行说明，`label` 可注明场景，`crop` 可放大主体 |
| `focus` | 全宽显示流程图、复杂界面或代码 | 可填 `crop` 和 `highlights`，随口播强调当前区域 |
| `compare` | 左侧界面和右侧底层消息同时出现 | `left`、`right` 各包含 `crop`，可加 `label`、`note` |
| `end` | 深绿总结卡、结束语或交流邀请 | 填 `duration` 和 `heading`，按需填 1–3 条 `steps`、`invitation`、`invitation_start` 或 `narration` |

- 实录镜头的 `start` 与 `end` 是原素材秒数。用多个保留段实现跳剪或去等待。口播进行中切换版式时保持相邻源时间连续。
- `chapter` 同时用于顶栏和 MP4 章节。给连续属于同一节的镜头写同一个章节名。
- `crop` 用原始画面像素写成 `[x, y, width, height]`，省略时使用整幅画面。按源文件截图取值，画面按比例缩放。
- `captions` 每条为 `{"start": 0.15, "end": 2.5, "text": "字幕"}`。时间相对镜头起点。长句优先拆成两条，确需换行时在 JSON 字符串中用 `\n`。同一镜头内的字幕按顺序排列。
- `highlights` 每条为 `{"start": 0.5, "end": 2.8, "box": [0.05, 0.1, 0.35, 0.5]}`。时间相对镜头，盒子按裁切后画面的宽高比例填写，左上为 `[0, 0]`。收尾总结卡的 `steps` 可分别填相对的 `start`、`end`，副标题用 `detail`。
- 总结卡可用 `narration: {"source": "片尾录音.wav", "offset": 0.2}`，也可以用 `start` 指定从录音中的某处开始。字幕对齐加偏移后的声音，`duration` 覆盖整句及句后的停留。

先用代表性镜头确认字号和取景，再渲染全片。左栏标题以两行以内为宜，说明和字幕按实际渲染宽度检查。字幕区占画面底部约 12%。图表上的小字和消息字段尽可能裁近后再摆进画面。
