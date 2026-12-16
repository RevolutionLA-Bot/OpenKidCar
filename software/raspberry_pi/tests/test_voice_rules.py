"""语音指令规则单测（issue #9 / #25.2）。

- 档位指令已从语音移除（档位控制权归家长端）；
- 否定句式不再触发高危动作："别停车""不要刹车"不能把载人车急刹掉。

match_command 是纯函数，不需要 vosk / 麦克风即可测试。
"""

import unittest

from car_brain.voice import match_command


class TestVoiceRules(unittest.TestCase):
    def test_gear_commands_removed(self):
        """语音不能再挂档（#9）。"""
        for text in ("一档", "二档", "三档", "四档", "1档", "4档"):
            self.assertIsNone(match_command(text), f"{text} 不应再触发档位")

    def test_negated_ebrake_not_triggered(self):
        """否定句式不触发急刹（#25.2）。"""
        for text in ("别停车", "不要刹车", "先别急刹", "不用停车", "不能停车"):
            self.assertIsNone(match_command(text), f"{text} 不应触发急刹")

    def test_plain_ebrake_still_triggers(self):
        """正常急刹口令仍然有效（安全方向的指令不能被误伤）。"""
        self.assertEqual(match_command("停车"), ("ebrk", None))
        self.assertEqual(match_command("紧急刹车"), ("ebrk", None))
        self.assertEqual(match_command("急刹"), ("ebrk", None))

    def test_negation_applies_to_other_commands_too(self):
        self.assertIsNone(match_command("别开灯"))
        self.assertIsNone(match_command("不要关灯"))
        self.assertEqual(match_command("打开大灯"), ("light", "on"))

    def test_longer_keyword_wins(self):
        """长关键词优先：'打开灯带' 不能被 '开灯' 抢走。"""
        self.assertEqual(match_command("打开灯带"), ("strip", "on"))


if __name__ == "__main__":
    unittest.main()
