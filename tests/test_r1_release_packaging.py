"""Release guide and candidate notes must ship in both portable builds."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class R1ReleasePackagingTests(unittest.TestCase):
    def test_user_documents_exist_and_are_actionable(self):
        guide = (ROOT/"docs/r1-user-guide-zh.md").read_text(encoding="utf-8")
        release = (ROOT/"docs/r1-release-candidate.md").read_text(encoding="utf-8")
        for term in ("多角色陪伴","我的房间","快速适配","单次屏幕分析",
                     "本地 AI 模型","数据保护","当前版本边界"):
            self.assertIn(term,guide)
        for term in ("不是正式稳定版","性能验收证据","Windows 便携包",
                     "Linux x86_64 便携包","未完成的实机验收","主干整合状态"):
            self.assertIn(term,release)

    def test_both_portable_builders_copy_both_documents(self):
        windows = (ROOT/"tools/build_windows_portable.ps1").read_text(encoding="utf-8")
        linux = (ROOT/"tools/build_linux_portable.sh").read_text(encoding="utf-8")
        for script in (windows,linux):
            self.assertIn("r1-user-guide-zh.md",script)
            self.assertIn("r1-release-candidate.md",script)
            self.assertIn("R1_USER_GUIDE_ZH.md",script)
            self.assertIn("R1_RELEASE_CANDIDATE.md",script)

    def test_user_guide_preserves_known_runtime_boundaries(self):
        guide=(ROOT/"docs/r1-user-guide-zh.md").read_text(encoding="utf-8")
        for term in ("最多两位轻量陪伴角色","独立 Live2D","默认关闭",
                     "本机回环地址","不开放任意 Shell","虚拟机",
                     "~/.config/DyberPet/data/","%APPDATA%/DyberPet/assistant.json"):
            self.assertIn(term,guide)


if __name__ == "__main__":
    unittest.main()
