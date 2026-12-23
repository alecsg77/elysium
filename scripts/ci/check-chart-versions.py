#!/usr/bin/env python3
"""Check local chart versions in the proposed merge against the PR base."""

import argparse
import subprocess

import semver
import yaml


def git(*args):
    return subprocess.check_output(["git", *args])


def version(ref, chart):
    return yaml.safe_load(git("show", f"{ref}:{chart}/Chart.yaml"))["version"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="Base commit of the proposed merge")
    args = parser.parse_args()
    base = git("rev-parse", "--verify", "--end-of-options", args.base + "^{commit}").decode().strip()
    for chart in ("charts/onechart", "charts/cron-job"):
        # Both .helmignore files exclude the top-level unit test directory.
        changes = git("diff", "--no-renames", "--name-only", "-z", base, "HEAD", "--",
                      chart, f":(exclude){chart}/tests/")
        if not changes:
            continue
        old, new = version(base, chart), version("HEAD", chart)
        if semver.compare(new, old) <= 0:
            raise SystemExit(f"{chart}/Chart.yaml: increase version above {old} for changed chart inputs")


if __name__ == "__main__":
    main()
