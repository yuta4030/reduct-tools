#!/usr/bin/env python3
"""reduct: コミットメッセージに残したReductingの経緯を読む。"""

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
    """MEDの3章だけを取り出す。同じファイルのほかの章はMEDとして扱わない。

    チェックリストの印は進み具合なので、外した形にそろえる。
    """
    kept, inside, fenced = [], False, False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced and re.match(r"##? ", line):
            inside = bool(re.match(r"## (%s)\b" % "|".join(LAYERS), line, re.ASCII))
        if inside:
            if not fenced:
                line = re.sub(r"^(\s*[-*+] )\[[xX]\]", r"\1[ ]", line)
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


def guessed_text(body):
    """本文の Guessed: を取り出す。次の項目か空行まで続くものとして読む。"""
    m = re.search(r"^Guessed:[ \t]*(.*(?:\n(?![A-Z][\w-]*:).+)*)", body, re.M)
    return re.sub(r"\s*\n\s*", " ", m.group(1)).strip() if m else ""


def open_guesses(revs):
    """まだ人間が見ていない推測を {箇所: [コミット]} で返す。

    人間が見た記録は採用だけ。更新は、別の理由で箇所を書き換えただけかもしれないので、
    消さずに、更新したコミットを updated に添える。

    「あと」は日付や表示順ではなく、推測したコミットを祖先に持つこと。
    並行するブランチの採用は、その推測を見て採ったものではない。
    """
    log = git(
        "log", "--reverse", "--topo-order", "-z",
        "--format=%H%x01%P%x01%as%x01%s"
        "%x01%(trailers:key=Reduct-Guessed,valueonly)"
        "%x01%(trailers:key=Reduct-Adopted,valueonly)"
        "%x01%(trailers:key=Reduct-Updated,valueonly)%x01%B",
        revs, "--",
    )
    before = {}  # コミット -> そのコミットまでに出た推測
    places = {}
    for record in filter(None, log.split("\0")):
        commit, parents, date, subject, guessed, adopted, updated, body = record.split("\x01", 7)
        known = set().union(*(before.get(p, ()) for p in parents.split()))
        for place in filter(None, map(str.strip, adopted.splitlines())):
            places[place] = [c for c in places.get(place, []) if c["commit"] not in known]
        for place in filter(None, map(str.strip, updated.splitlines())):
            for c in places.get(place, []):
                if c["commit"] in known:
                    c["updated"].append(commit)
        for place in dict.fromkeys(filter(None, map(str.strip, guessed.splitlines()))):
            places.setdefault(place, []).append({
                "commit": commit, "date": date, "subject": subject,
                "text": guessed_text(body), "updated": [],
            })
            known.add(commit)
        before[commit] = known
    return {place: found for place, found in places.items() if found}


def layer_order(place):
    layer = place.split("/", 1)[0]
    return LAYERS.index(layer) if layer in LAYERS else len(LAYERS)


def guesses(revs):
    if git("rev-parse", "--is-shallow-repository").strip() == "true":
        print("reduct: 履歴が途中までしかない（shallow clone）。古い推測が抜けることがある",
              file=sys.stderr)
    places = open_guesses(revs)
    commits = {}
    # 上の層ほど、外れていたときに響く範囲が広いので先に出す
    for place in sorted(places, key=layer_order):
        print(place)
        for c in places[place]:
            print(f"  {c['commit'][:7]} {c['date']} {c['subject']}")
            if c["updated"]:
                print(f"          このあと箇所を更新: {' '.join(u[:7] for u in c['updated'])}")
            commits[c["commit"]] = c
        print()
    if commits:
        print("推測の中身")
        for c in commits.values():
            print(f"  {c['commit'][:7]} {c['text'] or '（本文に Guessed がない）'}")
        print()
    print(f"まだ人間が見ていない推測 {len(places)}か所、{len(commits)}コミット")
    return 0


def med_places(med):
    """MEDにある箇所の名前を、上から順に返す。見出しは「：」の前までを名前とする。"""
    places, layer, fenced = [], "", False
    for line in med.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced and (m := re.match(r"(#{2,6}) +(.+)", line)):
            name = m[2].split("：", 1)[0].strip()
            if m[1] == "##":
                layer = name
            else:
                places.append(f"{layer}/{name}")
    return places


def reason_records():
    """更新か採用の記録があるコミットを、新しい順に返す。"""
    log = git(
        "log", "--topo-order", "-z",
        "--format=%H%x01%P%x01%as%x01%s"
        "%x01%(trailers:key=Reduct-Updated,valueonly)"
        "%x01%(trailers:key=Reduct-Adopted,valueonly)%x01%b",
        "HEAD", "--",
    )
    records = []
    for record in filter(None, log.split("\0")):
        commit, parents, date, subject, updated, adopted, body = record.split("\x01", 6)
        kinds = {}
        for kind, values in (("更新", updated), ("採用", adopted)):
            for place in filter(None, map(str.strip, values.splitlines())):
                kinds.setdefault(place, []).append(kind)
        if kinds:
            # 最後の段落はトレーラーなので、理由の本文から外す
            text = re.split(r"\n\s*\n", body.strip())[:-1]
            records.append({
                "commit": commit, "parent": parents.split()[0] if parents else "",
                "date": date, "subject": subject, "kinds": kinds,
                "text": "\n\n".join(text),
            })
    return records


def find_place(asked, known):
    """箇所の名前を決める。見出しだけでも、1つに決まれば受け付ける。"""
    if asked in known:
        return asked
    found = [p for p in known if p.split("/", 1)[-1] == asked]
    if len(found) == 1:
        return found[0]
    near = found or [p for p in known if asked.split("/", 1)[-1] in p] or known
    reason = "が複数ある" if found else "という箇所は、MEDにも記録にもない"
    raise GitError(f"{asked} {reason}。候補:\n" + "\n".join(f"  {p}" for p in near))


def why(asked, med, show_all):
    current = med_places(med_at("HEAD", med))
    if not current:
        raise GitError(f"{med} にMEDの章（{'・'.join(LAYERS)}）が見つからない")
    records = reason_records()
    unseen = open_guesses("HEAD")
    recorded = [p for r in records for p in r["kinds"]]
    place = find_place(asked, list(dict.fromkeys([*current, *recorded, *unseen])))
    found = [r for r in records if place in r["kinds"]]
    guessed = {c["commit"]: c for c in unseen.get(place, [])}

    print(place)
    if place not in current:
        print("今のMEDに、この見出しはない。名前が変わったか、なくなった")
    print()
    full = found if show_all else found[:3]
    for r in full:
        mark = "（人間が見ていない推測を含む）" if r["commit"] in guessed else ""
        print(f"{r['commit'][:7]} {r['date']} {'・'.join(r['kinds'][place])} {r['subject']}{mark}")
        for line in r["text"].splitlines():
            print(f"  {line}".rstrip())
        print()
    if len(found) > len(full):
        print(f"ほかに{len(found) - len(full)}件（--all で中身も出す）")
        for r in found[len(full):]:
            print(f"  {r['commit'][:7]} {r['date']} {'・'.join(r['kinds'][place])} {r['subject']}")
        print()
    # 推測の中身は、上で全文を出したコミットの分は繰り返さない
    rest = [c for c in guessed.values() if c["commit"] not in {r["commit"] for r in full}]
    if rest:
        print("まだ人間が見ていない推測")
        for c in rest:
            print(f"  {c['commit'][:7]} {c['date']} {c['subject']}")
            print(f"    {c['text'] or '（本文に Guessed がない）'}")
        print()
    if git("rev-parse", "--is-shallow-repository").strip() == "true":
        print("途切れ: 履歴が途中までしかない（shallow clone）。古い記録が抜けることがある")
    if not found:
        print("途切れ: この名前では、更新も採用も記録がない")
        return 1
    first = found[-1]
    if first["parent"] and place in med_places(med_at(first["parent"], med)):
        print(f"途切れ: この見出しは {first['commit'][:7]} より前からあるが、それより前の理由は記録がない")
    else:
        print(f"途切れ: 記録は {first['commit'][:7]} から。その前に別の名前だったときの記録は、ここには出ない")
    return 0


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
    p = commands.add_parser("guesses", help="まだ人間が見ていない（採用の記録がない）推測を、箇所ごとに出す")
    p.add_argument("revs", nargs="?", default="HEAD",
                   help="調べる履歴（既定: %(default)s）。範囲で書くと、その中のコミットだけを見る")
    p = commands.add_parser("why", help="MEDの箇所が、なぜそうなったかを新しい順に出す")
    p.add_argument("place", help="MEDの箇所。<層>/<見出し> か、1つに決まるなら見出しだけ")
    p.add_argument("--med", default="docs/med.md",
                   help="MEDのファイル。リポジトリのルートから書く（既定: %(default)s）")
    p.add_argument("--all", action="store_true", help="古い記録の中身もすべて出す")
    args = parser.parse_args(argv)
    try:
        if args.command == "guesses":
            return guesses(args.revs)
        if args.command == "why":
            return why(args.place, args.med, args.all)
        return lint(args.revs, args.med, args.error)
    except GitError as e:
        print(f"reduct: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
