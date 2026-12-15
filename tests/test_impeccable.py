"""The frontend agent loads Impeccable on every run."""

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
from coding_agent.impeccable import ImpeccableError, load_skills
from coding_agent.models import Task

SKILL_ROOT = ROOT / "vendor" / "impeccable" / ".cursor" / "skills" / "impeccable"


class ImpeccableSkillTests(unittest.TestCase):
    def test_submodule_catalog_includes_the_core_playbooks(self) -> None:
        bundle = load_skills()
        self.assertEqual(
            bundle.root,
            SKILL_ROOT.resolve(),
        )
        names = set(bundle.names())
        self.assertIn("impeccable", names)
        self.assertIn("craft-floor", names)
        self.assertIn("new-work", names)
        self.assertIn("critique", names)
        self.assertGreater(len(bundle.skills), 20)
        self.assertTrue((SKILL_ROOT / "SKILL.md").is_file())

    def test_frontend_run_applies_impeccable_for_a_new_screen(self) -> None:
        result = FrontendAgent().run(Task("Add a signup form that stores users in Postgres"), ())
        ui = result.artifacts[0].body
        catalog = result.artifacts[1].body
        self.assertEqual(result.artifacts[1].kind, "impeccable")
        self.assertIn("Applied: impeccable, craft-floor, new-work", ui)
        self.assertIn("**Operate:**", ui)
        craft = (SKILL_ROOT / "reference" / "craft-floor.md").read_text(encoding="utf-8")
        contrast = next(line for line in craft.splitlines() if line.startswith("- **Contrast:**"))
        self.assertIn(contrast, ui)
        self.assertIn("vendor/impeccable/.cursor/skills/impeccable", catalog)
        self.assertIn("critique — reference/critique.md", catalog)
        self.assertIn("new-work — reference/new-work.md", catalog)

    def test_named_command_is_the_playbook(self) -> None:
        result = FrontendAgent().run(Task("Critique the signup form"), ())
        ui = result.artifacts[0].body
        self.assertIn("Applied: impeccable, craft-floor, critique", ui)
        self.assertNotIn("new-work", ui.split("Craft floor")[0])

    def test_missing_submodule_stops_the_frontend_agent(self) -> None:
        with TemporaryDirectory() as directory:
            agent = FrontendAgent(skill_root=Path(directory))
            with self.assertRaises(ImpeccableError):
                agent.run(Task("Add a form"), ())

    def test_coordinator_frontend_result_includes_impeccable(self) -> None:
        plan = Coordinator().run(Task("Add a signup form that stores users in Postgres"))
        frontend = next(result for result in plan.results if result.agent_id == "frontend")
        joined = "\n".join(artifact.body for artifact in frontend.artifacts)
        self.assertIn("Signup", joined)
        self.assertIn("impeccable, craft-floor, new-work", joined)


if __name__ == "__main__":
    unittest.main()
