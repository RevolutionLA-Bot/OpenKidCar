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
        for text in ("别停车", "不要刹车", "先别急刹", "不用停车", "不能停车",
                     "我说了不要立刻停车",      # 否定词离关键词 4 个字
                     "先别马上停车",
                     "妈妈说不要马上刹车"):
            self.assertIsNone(match_command(text), f"{text} 不应触发急刹")

    def test_second_occurrence_still_matches(self):
        """同一关键词第一次被否定、第二次没被否定 → 仍要触发（#25.2）。"""
        self.assertEqual(match_command("不要刹车，刹车"), ("ebrk", None))
        self.assertEqual(match_command("别停车，停车"), ("ebrk", None))
        self.assertEqual(match_command("不要开灯，开灯"), ("light", "on"))

    def test_bie_is_not_a_blanket_negation(self):
        """单字"别"不能误伤合法说法：特别 / 别人 / 能不能（#25.2）。"""
        self.assertEqual(match_command("特别想停车"), ("ebrk", None))
        self.assertEqual(match_command("别人让我停车"), ("ebrk", None))
        self.assertEqual(match_command("能不能停车"), ("ebrk", None))
        # 对照：真正的"别+动词"仍是否定
        self.assertIsNone(match_command("别停车"))
        self.assertIsNone(match_command("不能停车"))

    def test_negation_is_clause_scoped(self):
        """否定只影响它所在的分句：'不要开灯，停车' 里的'停车'仍应触发。"""
        # 第一分句的"开灯"被否定 → 跳过；第二分句的"停车"未被否定 → 触发急刹
        self.assertEqual(match_command("不要开灯，停车"), ("ebrk", None))
        # 反过来：第一分句的"开灯"正常匹配（返回 light），不会落到被否定的"停车"上
        self.assertNotEqual(match_command("开灯，不要停车"), ("ebrk", None))

    def test_awake_window_is_three_seconds(self):
        """唤醒窗口默认 3 秒（#25.2：从 8 秒收紧）。"""
        import inspect

        from car_brain.voice import VoiceController
        sig = inspect.signature(VoiceController.__init__)
        self.assertEqual(sig.parameters["awake_timeout"].default, 3.0)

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
