#!/usr/bin/env python3
"""Validate GitHub Actions workflow files before they reach the default branch.

Catches the failure mode that has already cost this repository dozens of
instant-failing runs: a workflow file that GitHub rejects at push time, which
turns every pipeline in the repo red within zero seconds.

Checks:
  * YAML parses, with duplicate keys rejected
  * top-level `on:` is a mapping (or a valid trigger list)
  * every job is a mapping and declares either `uses` (reusable workflow) or
    a non-empty `steps` list
  * every step declares exactly one of `run` / `uses`
  * jobs with `steps` declare `runs-on`

Usage:
    python3 .github/scripts/validate_workflows.py [dir-or-file ...]
"""

import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("PyYAML is required: pip install pyyaml")


class UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys instead of silently keeping the last."""

    def construct_mapping(self, node, deep=False):
        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in mapping:
                raise yaml.constructor.ConstructorError(
                    None, None,
                    f"duplicate key {key!r}",
                    key_node.start_mark,
                )
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


def check_file(path: Path) -> list[str]:
    errors: list[str] = []
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        return [f"not valid UTF-8: {exc}"]

    try:
        doc = yaml.load(text, Loader=UniqueKeyLoader)
    except yaml.YAMLError as exc:
        return [f"YAML parse error: {exc}"]

    if not isinstance(doc, dict):
        return ["document root is not a mapping"]

    # YAML 1.1 turns the bare key `on` into boolean True.
    triggers = doc.get(True, doc.get("on"))
    if triggers is None:
        errors.append("missing `on:` trigger block")
    elif not isinstance(triggers, (dict, list, str)):
        errors.append(f"`on:` has unexpected type {type(triggers).__name__}")

    jobs = doc.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        errors.append("missing or empty `jobs:` mapping")
        return errors

    for job_name, job in jobs.items():
        where = f"job `{job_name}`"
        if not isinstance(job, dict):
            errors.append(f"{where}: not a mapping")
            continue
        if "uses" in job:
            if "steps" in job:
                errors.append(f"{where}: declares both `uses` and `steps`")
            continue
        steps = job.get("steps")
        if not isinstance(steps, list) or not steps:
            errors.append(f"{where}: missing or empty `steps`")
            continue
        if "runs-on" not in job:
            errors.append(f"{where}: missing `runs-on`")
        for index, step in enumerate(steps):
            label = f"{where} step #{index + 1}"
            if not isinstance(step, dict):
                errors.append(f"{label}: not a mapping")
                continue
            if step.get("name"):
                label += f" ({str(step['name'])[:32]})"
            has_run = "run" in step
            has_uses = "uses" in step
            if has_run and has_uses:
                errors.append(f"{label}: declares both `run` and `uses`")
            elif not has_run and not has_uses:
                errors.append(f"{label}: declares neither `run` nor `uses`")
    return errors


def iter_files(targets: list[str]):
    for target in targets:
        path = Path(target)
        if path.is_dir():
            yield from sorted(path.glob("*.yml")) + sorted(path.glob("*.yaml"))
        elif path.exists():
            yield path
        else:
            print(f"::error::no such path: {target}")
            yield path


def main(argv: list[str]) -> int:
    targets = argv or [".github/workflows"]
    failed = 0
    for path in iter_files(targets):
        if not path.exists():
            failed += 1
            continue
        errors = check_file(path)
        if errors:
            failed += 1
            print(f"::error file={path}::workflow validation failed")
            for err in errors:
                print(f"  [BAD] {path.name}: {err}")
        else:
            print(f"  [OK ] {path.name}")
    if failed:
        print(f"\n{failed} workflow file(s) failed validation")
        return 1
    print("\nall workflow files passed validation")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
