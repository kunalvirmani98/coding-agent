"""The frontend agent loads a getdesign.md DESIGN.md on every run."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from coding_agent.agents.frontend import FrontendAgent
from coding_agent.coordinator import Coordinator
from coding_agent.getdesign import DesignError, guardrails, load_catalog
from coding_agent.models import Task

DESIGN_ROOT = ROOT / "vendor" / "getdesign" / "design-md"


class GetDesignTests(unittest.TestCase):
    def test_submodule_catalog_includes_known_systems(self) -> None:
        catalog = load_catalog()
        self.assertEqual(catalog.root, DESIGN_ROOT.resolve())
        slugs = set(catalog.slugs())
        self.assertIn("linear.app", slugs)
        self.assertIn("stripe", slugs)
        self.assertIn("mintlify", slugs)
        self.assertIn("apple", slugs)
        self.assertGreater(len(catalog.docs), 50)
        self.assertTrue((DESIGN_ROOT / "linear.app" / "DESIGN.md").is_file())

    def test_product_screen_uses_linear(self) -> None:
        result = FrontendAgent().run(Task("Add a signup form that stores users in Postgres"), ())
        ui = result.artifacts[0].body
        catalog = result.artifacts[1].body
        design = (DESIGN_ROOT / "linear.app" / "DESIGN.md").read_text(encoding="utf-8")
        self.assertEqual(result.artifacts[1].kind, "design")
        self.assertIn("System: Linear-design-analysis (linear.app)", ui)
        self.assertIn("Why: Operate", ui)
        self.assertIn("#5e6ad2", ui)
        self.assertIn(guardrails(design).splitlines()[0], ui)
        self.assertIn("vendor/getdesign/design-md", catalog)
        self.assertIn("Applied: linear.app", catalog)
        self.assertIn("stripe — vendor/getdesign/design-md/stripe/DESIGN.md", catalog)

    def test_named_system_wins_over_the_default(self) -> None:
        result = FrontendAgent().run(Task("Add a signup form styled like Stripe"), ())
        ui = result.artifacts[0].body
        self.assertIn("(stripe)", ui)
        self.assertIn("Why: named in the task", ui)
        self.assertNotIn("linear.app", ui)

    def test_longer_slug_wins_when_both_match(self) -> None:
        result = FrontendAgent().run(Task("Style the gallery like bmw-m"), ())
        ui = result.artifacts[0].body
        self.assertIn("(bmw-m)", ui)
        self.assertNotIn("(bmw)", ui)

    def test_landing_page_uses_stripe(self) -> None:
        result = FrontendAgent().run(Task("Add a pricing landing page"), ())
        self.assertIn("(stripe)", result.artifacts[0].body)
        self.assertIn("Why: Persuade", result.artifacts[0].body)

    def test_missing_submodule_stops_the_frontend_agent(self) -> None:
        with TemporaryDirectory() as directory:
            agent = FrontendAgent(design_root=Path(directory))
            with self.assertRaises(DesignError):
                agent.run(Task("Add a form"), ())

    def test_coordinator_frontend_result_includes_the_design_system(self) -> None:
        plan = Coordinator().run(Task("Add a signup form that stores users in Postgres"))
        frontend = next(result for result in plan.results if result.agent_id == "frontend")
        joined = "\n".join(artifact.body for artifact in frontend.artifacts)
        self.assertIn("Signup", joined)
        self.assertIn("linear.app", joined)
        self.assertIn("getdesign.md", result_title(frontend))


def result_title(result) -> str:
    return " ".join(artifact.title for artifact in result.artifacts)


if __name__ == "__main__":
    unittest.main()
