#!/usr/bin/env python3
"""reduct: Reductingの経緯がコミットメッセージに残っているかを確かめる。"""

import argparse
import re
import subprocess
import sys

LAYERS = ("Motivating", "Envisioning", "Deciding")
RES = ("Reflecting", "Realizing", "Redirecting")
RULES = {
    "med-without-updated": "MEDを変えたコミットに Reduct-Updated がある",
    "updated-without-res": "Reduct-Updated があれば3つのReがそろっている",
}


class GitError(Exception):
    pass


def git(*args):
    result = subprocess.run(["git", *args], capture_output=True)
    if result.returncode != 0:
        raise GitError(result.stderr.decode("utf-8", "replace").strip())
    return result.stdout.decode("utf-8", "replace")


def med_sections(text):
    """MEDの3章だけを取り出す。同じファイルのほかの章はMEDとして扱わない。"""
    kept, inside, fenced = [], False, False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced and re.match(r"##? ", line):
            inside = bool(re.match(r"## (%s)\b" % "|".join(LAYERS), line, re.ASCII))
        if inside:
            kept.append(line.rstrip())
    return "\n".join(kept).strip()


def med_at(commit, path):
    # ls-treeで有無を見て、「ファイルがない」とgitの失敗を区別する
    if not git("ls-tree", "--full-tree", commit, "--", path):
        return ""
    return med_sections(git("show", f"{commit}:{path}"))


def check(med_changed, updated, body):
    """1コミットの問題を (ルール, 説明) の一覧で返す。"""
    problems = []
    if med_changed and not updated:
        problems.append((
            "med-without-updated",
            "MEDを変えているが、最後の段落に Reduct-Updated がない",
        ))
    if updated:
        missing = [r for r in RES if not re.search(rf"^{r}:[ \t]*\S", body, re.M)]
        if missing:
            problems.append((
                "updated-without-res",
                f"Reduct-Updated があるが、{'・'.join(missing)} がない",
            ))
    return problems


def lint(revs, med, errors):
    commits = git("rev-list", "--reverse", "--no-merges", revs, "--").split()
    head = git("rev-list", "--max-count=1", revs, "--").strip()
    if head and not med_at(head, med):
        raise GitError(f"{med} にMEDの章（{'・'.join(LAYERS)}）が見つからない")

    failed = found = 0
    for commit in commits:
        parent, subject, updated, body = git(
            "show", "-s",
            "--format=%P%x00%s%x00%(trailers:key=Reduct-Updated,valueonly)%x00%B",
            commit,
        ).split("\0", 3)
        before = med_at(parent, med) if parent else ""
        for rule, message in check(before != med_at(commit, med), updated.strip(), body):
            level = "error" if rule in errors else "warn"
            print(f"{commit[:7]} {level} {rule}: {message}（{subject}）")
            found += 1
            failed += level == "error"
    print(f"{len(commits)}コミットを確かめた。指摘 {found}件")
    return 1 if failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="reduct", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("lint", help="コミットメッセージを確かめる")
    p.add_argument("revs", nargs="?", default="origin/main..HEAD",
                   help="確かめるコミットの範囲（既定: %(default)s）")
    p.add_argument("--med", default="docs/med.md",
                   help="MEDのファイル。リポジトリのルートから書く（既定: %(default)s）")
    p.add_argument("--error", action="append", default=[], choices=RULES,
                   help="指摘があれば失敗させるルール。既定では知らせるだけ")
    args = parser.parse_args(argv)
    try:
        return lint(args.revs, args.med, args.error)
    except GitError as e:
        print(f"reduct: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
