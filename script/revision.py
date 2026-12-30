#! /usr/bin/env python3

import common, os, re, subprocess, sys

def revision(*, dry_run=False):
  """Use a local commit label only when explicitly packaging without deployment."""
  os.chdir(common.root)
  command = ["git", "describe", "--tags", "--first-parent", "--match", "*.*.0"]
  if dry_run:
    command.append("--always")
  desc = subprocess.check_output(command, cwd=common.root).decode("utf-8").strip()
  match = re.fullmatch(r"([0-9]+[.][0-9]+)[.]0(?:-([0-9]+)-g[0-9a-f]+)?", desc)
  if match:
    return match.group(1) + "." + (match.group(2) or "0")
  if dry_run and re.fullmatch(r"[0-9a-f]+", desc):
    # Resolve the complete object name, even with a short core.abbrev setting.
    head = subprocess.check_output(["git", "rev-parse", "--verify", "HEAD"],
                                   cwd=common.root).decode("ascii").strip()
    if head.startswith(desc) and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", head):
      return "0.0.0-local.g" + head
  raise ValueError("Expected a numeric major.minor.0 first-parent tag")

if __name__ == '__main__':
  print(revision())
  sys.exit(0)