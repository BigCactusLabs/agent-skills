#!/usr/bin/env python3
"""Checks on gravity-orchestrator docs: frontmatter, size budget, local links, anchors, and path hygiene."""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parent.parent


def slug(heading):
    heading = re.sub(r"[`*]", "", heading.strip().lower())
    return re.sub(r"[^\w\- ]", "", heading).replace(" ", "-")


class SkillDocsTests(unittest.TestCase):
    def setUp(self):
        self.docs = {path: path.read_text(encoding="utf-8") for path in ROOT.rglob("*.md")}

    def test_frontmatter_names_the_skill(self):
        text = self.docs[ROOT / "SKILL.md"]
        self.assertTrue(text.startswith("---\n"))
        frontmatter = text.removeprefix("---\n").split("\n---\n", 1)[0]
        self.assertIn("name: gravity-orchestrator", frontmatter)
        self.assertIn("description:", frontmatter)

    def test_skill_md_stays_compact(self):
        text = self.docs[ROOT / "SKILL.md"]
        self.assertLess(len(text), 12000, f"SKILL.md is {len(text)} chars (budget <12,000)")

    def test_reference_doc_count_stays_focused(self):
        refs = sorted((ROOT / "references").glob("*.md"))
        self.assertGreaterEqual(len(refs), 1)
        self.assertLessEqual(
            len(refs),
            3,
            f"references/ has {len(refs)} docs ({[p.name for p in refs]}), budget <= 3",
        )

    def test_no_hardcoded_user_home_paths(self):
        leaks = []
        for path, text in self.docs.items():
            for match in re.finditer(r"/(?:Users|home)/[^/\s\"'`]+", text):
                leaks.append(f"{path.relative_to(ROOT)}: {match.group(0)}")
        self.assertEqual(leaks, [])

    def test_local_links_and_anchors_resolve(self):
        anchors = {
            path: {slug(match) for match in re.findall(r"(?m)^#{1,6} (.+)$", text)}
            for path, text in self.docs.items()
        }
        broken = []
        for path, text in self.docs.items():
            for target in re.findall(r"\[[^\]]+\]\(([^)\s]+)\)", text):
                if re.match(r"[a-z]+:", target) or target.startswith("/"):
                    continue
                name, _, fragment = target.partition("#")
                linked = (path.parent / name).resolve() if name else path
                if not linked.exists() or (fragment and linked in anchors and fragment not in anchors[linked]):
                    broken.append(f"{path.relative_to(ROOT)}: {target}")
        self.assertEqual(broken, [])


if __name__ == "__main__":
    unittest.main()
