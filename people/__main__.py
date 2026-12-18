"""diablo-people: the people index from the shell, and the hub's way in over ssh.

Every command prints one JSON object on its last line; pictures in it are base64 JPEG. A problem is
{"error": ...} with exit status 1, and a name it does not know also gives the close ones.
"""

import argparse
import base64
import json
import sys

from . import index as indexlib
from . import sources


def b64(data):
    return base64.b64encode(data).decode("ascii") if data else ""


def run(args, index):
    if args.command == "status":
        return index.status()
    if args.command == "scan":
        if not index.models.ready():
            return {"error": "the face models are not installed; run deploy/people-install.sh"}
        wanted = ("pictures", "chat") if args.source == "all" else (args.source,)
        return sources.scan(index, wanted, limit=args.limit, budget_s=args.budget)
    if args.command == "people":
        return {"people": index.people(), "groups": index.unnamed_ids(),
                **{k: v for k, v in index.status().items() if k in ("unnamed", "photos", "last_scan")}}
    if args.command == "show":
        shown = index.show(args.name, args.count, args.side)
        return {"person": shown["person"], "photos": [dict({k: v for k, v in p.items() if k != "jpeg"}, jpeg=b64(p["jpeg"])) for p in shown["photos"]]}
    if args.command == "unnamed":
        groups = index.unnamed(args.count, args.least)
        return {"groups": [dict({k: v for k, v in g.items() if k != "sheet"}, sheet=b64(g["sheet"])) for g in groups],
                "unnamed": index.status()["unnamed"]}
    if args.command == "group":
        if index.described(args.group) is None:
            return {"error": f"no group {args.group}"}
        return {"group": index.described(args.group), "sheet": b64(index.montage(index.group_faces(args.group, args.count)))}
    if args.command == "name":
        return {"person": index.name(args.group, args.name, args.alias)}
    if args.command == "rename":
        return {"person": index.rename(args.name, args.new_name)}
    if args.command == "alias":
        cluster = index.person(args.name)
        index.add_aliases(cluster, args.alias)
        return {"person": index.described(cluster)}
    if args.command == "unalias":
        return {"removed": index.drop_alias(args.alias)}
    if args.command == "photo-is":
        data = sys.stdin.buffer.read() if args.file == "-" else open(args.file, "rb").read()
        if args.base64:
            data = base64.b64decode(data)
        if not data:
            return {"error": "no picture came in"}
        source = "chat" if args.ref.startswith("chat:") else "pictures"
        out = index.photo_is(data, args.name, source, args.ref or f"sent:{indexlib.photo_id(data)}", args.face, args.alias, args.taken)
        if out.get("ask"):
            out["sheet"] = b64(index.montage(index.faces_of_photo(out["photo"])))
        return out
    if args.command == "forget-person":
        return {"forgot": index.forget_person(args.name)}
    if args.command == "forget-photo":
        return {"forgot": index.forget_photo(args.photo)}
    return {"error": f"unknown command {args.command}"}


def parser():
    top = argparse.ArgumentParser(prog="diablo-people", description="The people index: faces in his photos and who they are.")
    sub = top.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="how big the index is and whether the models are in")
    scan = sub.add_parser("scan", help="index new photos")
    scan.add_argument("--source", choices=("all", "pictures", "chat"), default="all")
    scan.add_argument("--limit", type=int, default=0, help="stop after this many new pictures")
    scan.add_argument("--budget", type=float, default=0, help="stop after this many seconds")
    sub.add_parser("people", help="everyone with a name")
    show = sub.add_parser("show", help="a person's best photos")
    show.add_argument("name")
    show.add_argument("--count", type=int, default=4)
    show.add_argument("--side", type=int, default=indexlib.SHOW_SIDE)
    unnamed = sub.add_parser("unnamed", help="the biggest groups of faces with no name yet")
    unnamed.add_argument("--count", type=int, default=3)
    unnamed.add_argument("--least", type=int, default=2, help="only groups in at least this many photos")
    group = sub.add_parser("group", help="a group's faces, numbered")
    group.add_argument("group", type=int)
    group.add_argument("--count", type=int, default=12)
    name = sub.add_parser("name", help="give a group a name")
    name.add_argument("group", type=int)
    name.add_argument("name")
    name.add_argument("--alias", action="append", default=[])
    rename = sub.add_parser("rename", help="change a person's name, keeping the old one as another name")
    rename.add_argument("name")
    rename.add_argument("new_name")
    alias = sub.add_parser("alias", help="add other names for a person")
    alias.add_argument("name")
    alias.add_argument("alias", nargs="+")
    unalias = sub.add_parser("unalias", help="drop another name")
    unalias.add_argument("alias")
    photo = sub.add_parser("photo-is", help="this picture shows this person")
    photo.add_argument("name")
    photo.add_argument("--file", default="-", help="the picture, - for stdin")
    photo.add_argument("--base64", action="store_true", help="the picture comes as base64 text")
    photo.add_argument("--ref", default="", help="where it came from, like chat:<file id>")
    photo.add_argument("--taken", type=float, default=0.0, help="when it was taken or sent, as unix time")
    photo.add_argument("--face", type=int, help="which face, numbered left to right from 1")
    photo.add_argument("--alias", action="append", default=[])
    forget = sub.add_parser("forget-person", help="drop a person, their name and every face of theirs")
    forget.add_argument("name")
    forget_photo = sub.add_parser("forget-photo", help="drop a photo from the index for good")
    forget_photo.add_argument("photo", help="its id, its chat file id or its path")
    return top


def main(argv=None):
    args = parser().parse_args(argv)
    index = indexlib.Index()
    try:
        out = run(args, index)
    except indexlib.Unknown as unknown:
        out = {"error": f"nobody called {unknown.name}", "unknown": unknown.name, "close": unknown.close}
    except (LookupError, ValueError, OSError) as error:
        out = {"error": str(error)}
    finally:
        index.close()
    print(json.dumps(out, ensure_ascii=False))
    return 1 if "error" in out else 0


if __name__ == "__main__":
    sys.exit(main())
