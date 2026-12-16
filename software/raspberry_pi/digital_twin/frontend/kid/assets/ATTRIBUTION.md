# 音频素材来源与许可

| 文件 | 用途 | 声称来源 | 许可 |
|---|---|---|---|
| `engine.mp3` | 小车端引擎轰鸣（按油门调音量/变速） | Creazilla（engine） | Public Domain / CC0 |
| `horn.mp3` | 小车端鸣笛 | BigSoundBank（Car honking） | CC0 |

## 状态与待办（issue #24.5）

- 早期文档三处口径不一致：`README.md` 写"CC0 录音"、`docs/development_notes.md` 写"CC BY 汽车鸣笛"、
  另一处写"鸣笛暂为合成"。**当前实现播放的是 `horn.mp3`**（见 `kid/app.js` 的 `honk()`），
  "暂为合成"的说法已作废。
- ⚠️ **上述来源与许可是按代码注释与文档转述整理的，没有做音频指纹或原始下载页核验。**
  若实际是 CC BY，需要在本仓库补署名；落地前请按原始下载页核对一次，并把核对结果写回本文件。
- 音频文件随仓库分发（`kid/assets/`），若核对结果与上表不符，需要替换素材或补署名。
