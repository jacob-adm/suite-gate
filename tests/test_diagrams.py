import json
import re
import unittest
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
DIAGRAMS = ROOT / "docs" / "diagrams"
# Each trust-path pattern of the default rules, and how gate.mmd words it.
TRUST_PATH_WORDS = {
    r"^\.github/workflows/": ".github/workflows/",
    r"^\.gitea/workflows/": ".gitea/workflows/",
    r"^\.forgejo/workflows/": ".forgejo/workflows/",
    r"(^|/)action\.ya?ml$": "action.yml or action.yaml in any folder",
}


class DiagramsTest(unittest.TestCase):
    def test_every_source_has_a_rendered_image_any_viewer_can_draw(self):
        sources = sorted(DIAGRAMS.glob("*.mmd"))
        self.assertTrue(sources)
        for source in sources:
            svg = source.with_suffix(".svg").read_text()
            root = ElementTree.fromstring(svg)
            self.assertTrue(root.tag.endswith("svg"), source.name)
            # HTML labels are dropped by many image viewers; the labels must be SVG text.
            self.assertNotIn("foreignObject", svg, source.name)
            self.assertIn('fill="#ffffff"', svg, source.name)

    def test_pages_show_images_not_mermaid_code(self):
        pages = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
        shown = set()
        for page in pages:
            text = page.read_text()
            self.assertNotIn("```mermaid", text, page.name)
            shown.update(re.findall(r"diagrams/(\w+)\.svg", text))
        self.assertEqual(shown, {p.stem for p in DIAGRAMS.glob("*.mmd")})

    def test_gate_diagram_says_when_trust_path_runs(self):
        rules = json.loads((ROOT / "suite_gate" / "rules" / "default.json").read_text())
        patterns = [p for c in rules["checks"] if c["tool"] == "trust-path" for p in c["when_changed"]]
        self.assertEqual(sorted(patterns), sorted(TRUST_PATH_WORDS),
                         "the trust-path patterns changed: update docs/diagrams/gate.mmd, render it "
                         "with scripts/diagrams.py, then update TRUST_PATH_WORDS")
        label = re.search(r'Q1\{"(.*?)"\}', (DIAGRAMS / "gate.mmd").read_text()).group(1)
        label = label.replace("<br/>", " ")
        for words in TRUST_PATH_WORDS.values():
            self.assertIn(words, label, "docs/diagrams/gate.mmd")
        # The image splits a label into pieces, so compare without spaces.
        drawn = "".join(ElementTree.parse(DIAGRAMS / "gate.svg").getroot().itertext())
        self.assertIn("".join(label.split()), "".join(drawn.split()),
                      "docs/diagrams/gate.svg is older than gate.mmd: run scripts/diagrams.py gate")


if __name__ == "__main__":
    unittest.main()
