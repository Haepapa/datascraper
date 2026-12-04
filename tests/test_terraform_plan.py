import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PLAN_SCRIPT = ROOT / ".github" / "scripts" / "terraform-plan.sh"
SECRET = "sensitive-plan-fixture"

FAKE_TERRAFORM = """\
#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

secret = os.environ["TEST_SECRET"]
failure = os.environ.get("TEST_FAILURE")
if os.environ.get("TEST_ARGS_FILE"):
    with open(os.environ["TEST_ARGS_FILE"], "a") as args:
        args.write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[1] == "plan":
    Path(next(arg.removeprefix("-out=") for arg in sys.argv if arg.startswith("-out="))).write_text(secret)
    print(secret)
    print(secret, file=sys.stderr)
    sys.exit(1 if failure == "plan" else 0)
if sys.argv[1] == "show":
    if failure == "show":
        print(secret, file=sys.stderr)
        sys.exit(1)
    print(json.dumps({
        "resource_drift": [
            {"address": f"example.drifted[{secret}]", "type": "example", "change": {"actions": ["update"], "before": secret}},
        ],
        "resource_changes": [
            {"address": "example.unchanged", "type": "example", "change": {"actions": ["no-op"], "before": secret}},
            {"address": f"example.replaced[{secret}]", "type": "example", "change": {"actions": ["delete", "create"], "after": secret}},
        ],
        "prior_state": secret,
    }))
    sys.exit(0)
sys.exit(2)
"""


class TerraformPlanOutputTests(unittest.TestCase):
    def run_plan(self, failure=None, extra_env=None, inspect=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "terraform"
            executable.write_text(FAKE_TERRAFORM)
            executable.chmod(0o755)
            env = os.environ.copy()
            env.update({
                "PATH": f"{root}{os.pathsep}{env['PATH']}",
                "RUNNER_TEMP": directory,
                "TEST_SECRET": SECRET,
                "TEST_FAILURE": failure or "",
            })
            env.update({k: v.format(dir=directory) for k, v in (extra_env or {}).items()})
            result = subprocess.run(
                ["bash", str(PLAN_SCRIPT)], env=env, capture_output=True, text=True
            )
            self.assertNotIn(SECRET, result.stdout + result.stderr)
            for name in ("prod.tfplan", "prod-plan.log", "prod-plan.json", "prod-show.log"):
                self.assertFalse((root / name).exists(), name)
            if inspect:
                inspect(root)
            return result

    def test_saved_plan_is_kept_and_reported_for_apply(self):
        def inspect(root):
            self.assertTrue((root / "saved.tfplan").exists())
            self.assertEqual((root / "output").read_text(), "changes=true\n")
            summary = (root / "summary").read_text()
            self.assertIn("example: delete -> create", summary)
            self.assertNotIn(SECRET, summary)
            self.assertIn("-lock=false", (root / "args").read_text())

        result = self.run_plan(
            extra_env={
                "TF_PLAN_FILE": "{dir}/saved.tfplan",
                "TF_PLAN_LOCK": "false",
                "GITHUB_OUTPUT": "{dir}/output",
                "GITHUB_STEP_SUMMARY": "{dir}/summary",
                "TEST_ARGS_FILE": "{dir}/args",
            },
            inspect=inspect,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_failed_plan_removes_saved_plan(self):
        result = self.run_plan(
            "plan",
            extra_env={"TF_PLAN_FILE": "{dir}/saved.tfplan"},
            inspect=lambda root: self.assertFalse((root / "saved.tfplan").exists()),
        )
        self.assertNotEqual(result.returncode, 0)

    def test_summary_excludes_values_and_unchanged_resources(self):
        result = self.run_plan()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout.strip(),
            "Detected drift since the last state snapshot:\n"
            "example: update\n"
            "Planned changes:\n"
            "example: delete -> create",
        )

    def test_plan_failure_hides_diagnostics(self):
        result = self.run_plan("plan")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Terraform plan failed", result.stdout)

    def test_show_failure_hides_diagnostics(self):
        result = self.run_plan("show")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unable to summarize", result.stdout)

    def test_real_plan_hides_unmarked_values(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "main.tf").write_text(
                f'resource "terraform_data" "example" {{ input = "{SECRET}" }}\n'
            )
            subprocess.run(
                ["terraform", "init", "-backend=false", "-input=false", "-no-color"],
                cwd=root,
                capture_output=True,
                text=True,
                check=True,
            )
            env = os.environ.copy()
            env["RUNNER_TEMP"] = directory
            result = subprocess.run(
                ["bash", str(PLAN_SCRIPT)],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                result.stdout.strip(),
                "Detected drift since the last state snapshot:\n"
                "none\n"
                "Planned changes:\n"
                "terraform_data: create",
            )
            self.assertNotIn(SECRET, result.stdout + result.stderr)
            for name in ("prod.tfplan", "prod-plan.log", "prod-plan.json", "prod-show.log"):
                self.assertFalse((root / name).exists(), name)


if __name__ == "__main__":
    unittest.main()
