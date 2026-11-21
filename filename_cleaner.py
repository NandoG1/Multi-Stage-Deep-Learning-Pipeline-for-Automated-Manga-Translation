#!/usr/bin/env python3
"""
Remove characters that Kaggle rejects (default: the apostrophe) from the file and folder
names in the Manga109 dataset folders, so the data can be uploaded.

Why this is more than a rename
------------------------------
RawManga109Dataset reads the book name from <book title="..."> inside each XML and builds the
image path as  <images_dir>/<title>/<page>.jpg  and matches Dialog <-> annotations by that same
title.  If only the folder / file names change, those lookups silently fail (pages are skipped).
So this script also rewrites the title attribute in every XML to the cleaned name.

Usage (dry run is the default and changes nothing):
    python sanitize_filenames.py --root datasets/Manga109
    python sanitize_filenames.py --root datasets/Manga109 --apply
    python sanitize_filenames.py --root datasets/Manga109 --apply --zip Manga109_withdialog_v2021.zip

Run it on a copy of the data if you want to keep the originals untouched.
"""
import argparse
import html
import json
import os
import re
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

DEFAULT_FOLDERS = ["annotations.v2021.12.30", "annotations_Manga109Dialog", "images"]

# <book title="...">  (matched on raw bytes so encoding and line endings are preserved)
BOOK_TITLE_RE = re.compile(rb'(<book\b[^>]*?\btitle=")([^"]*)(")')


def make_sanitizer(forbidden: str):
    def sanitize(name: str) -> str:
        return "".join(ch for ch in name if ch not in forbidden)
    return sanitize


def read_title(xml_path: Path):
    """Return the (unescaped) book title of an XML file, or None."""
    m = BOOK_TITLE_RE.search(xml_path.read_bytes())
    return html.unescape(m.group(2).decode("utf-8")) if m else None


def plan_changes(root: Path, folders, sanitize):
    """Collect every XML title edit and every rename, and check for name collisions."""
    title_edits, renames, problems = [], [], []

    for folder in folders:
        base = root / folder
        if not base.is_dir():
            problems.append(f"folder not found: {base}")
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            names = dirnames + filenames
            cleaned = {}
            for name in names:
                new = sanitize(name)
                if new in cleaned and cleaned[new] != name:
                    problems.append(f"collision in {dirpath}: '{cleaned[new]}' and '{name}' both become '{new}'")
                cleaned[new] = name
                if new != name:
                    if new in names:
                        problems.append(f"target already exists in {dirpath}: '{new}' (from '{name}')")
                    renames.append((Path(dirpath) / name, Path(dirpath) / new))
            for name in filenames:
                if name.lower().endswith(".xml"):
                    path = Path(dirpath) / name
                    title = read_title(path)
                    if title is not None and sanitize(title) != title:
                        title_edits.append((path, title, sanitize(title)))
    return title_edits, renames, problems


def apply_changes(root: Path, folders, sanitize, title_edits):
    log = {"title_edits": [], "renames": []}

    # 1) XML titles first (paths still have their original names)
    for path, old, new in title_edits:
        data = path.read_bytes()
        new_attr = escape(new, {'"': "&quot;"}).encode("utf-8")
        data = BOOK_TITLE_RE.sub(lambda m: m.group(1) + new_attr + m.group(3), data, count=1)
        path.write_bytes(data)
        log["title_edits"].append({"file": str(path), "old": old, "new": new})

    # 2) renames, deepest first so parent paths stay valid while we work
    for folder in folders:
        base = root / folder
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base, topdown=False):
            for name in filenames + dirnames:
                new = sanitize(name)
                if new != name:
                    src, dst = Path(dirpath) / name, Path(dirpath) / new
                    src.rename(dst)
                    log["renames"].append({"from": str(src), "to": str(dst)})
    return log


def verify(root: Path, folders, sanitize):
    """Final consistency checks. Returns a list of problems (empty means all good)."""
    problems = []
    xml_titles = {}
    for folder in folders:
        base = root / folder
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            for name in dirnames + filenames:
                if sanitize(name) != name:
                    problems.append(f"still contains a forbidden character: {Path(dirpath) / name}")
            for name in filenames:
                if name.lower().endswith(".xml"):
                    path = Path(dirpath) / name
                    title = read_title(path)
                    xml_titles[path] = title
                    if title is not None and title != path.stem:
                        problems.append(f"title '{title}' != file name '{path.stem}': {path}")

    images = root / "images"
    if images.is_dir():
        for path, title in xml_titles.items():
            if title and not (images / title).is_dir():
                problems.append(f"no images/{title}/ folder for {path.name}")
    return problems


def make_zip(root: Path, folders, zip_path: Path):
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for folder in folders:
            base = root / folder
            for dirpath, _, filenames in os.walk(base):
                for name in filenames:
                    full = Path(dirpath) / name
                    zf.write(full, full.relative_to(root).as_posix())
    print(f"Wrote {zip_path} ({zip_path.stat().st_size / 1e6:.1f} MB)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default="datasets/Manga109", help="folder that contains the dataset folders")
    ap.add_argument("--folders", nargs="+", default=DEFAULT_FOLDERS, help="folders (relative to --root) to clean")
    ap.add_argument("--chars", default="'", help="characters to remove from names (default: the apostrophe)")
    ap.add_argument("--apply", action="store_true", help="actually make the changes (default is a dry run)")
    ap.add_argument("--zip", metavar="PATH", help="after applying, write the cleaned folders into this zip")
    args = ap.parse_args()

    root = Path(args.root)
    if not root.is_dir():
        sys.exit(f"--root does not exist: {root}")
    sanitize = make_sanitizer(args.chars)

    title_edits, renames, problems = plan_changes(root, args.folders, sanitize)

    print(f"Characters removed: {args.chars!r}")
    print(f"\n{len(renames)} rename(s):")
    for src, dst in renames[:20]:
        print(f"  {src}\n    -> {dst.name}")
    if len(renames) > 20:
        print(f"  ... and {len(renames) - 20} more")
    print(f"\n{len(title_edits)} XML title edit(s):")
    for path, old, new in title_edits:
        print(f"  {path}: title '{old}' -> '{new}'")

    if problems:
        print("\nProblems (nothing was changed):")
        for p in problems:
            print("  -", p)
        sys.exit(1)

    if not args.apply:
        print("\nDry run only. Re-run with --apply to make these changes.")
        return

    log = apply_changes(root, args.folders, sanitize, title_edits)
    log_path = root / "sanitize_log.json"
    log_path.write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nApplied {len(log['renames'])} rename(s) and {len(log['title_edits'])} title edit(s). Log: {log_path}")

    leftovers = verify(root, args.folders, sanitize)
    if leftovers:
        print("\nVerification found problems:")
        for p in leftovers:
            print("  -", p)
        sys.exit(1)
    print("Verification passed: no forbidden characters left, every XML title matches its file name and images folder.")

    if args.zip:
        make_zip(root, args.folders, Path(args.zip))


if __name__ == "__main__":
    main()