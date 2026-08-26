#!/usr/bin/env python3

"""Build a maps-only PDF whose area numbers link into the linked book.

`avlink` appends the maps to the book and links the area numbers on them, but
those links navigate within the same window, so following one takes the map off
screen. This builds a separate maps PDF using "remote go-to" (GoToR) links
instead, which readers open in a *different* window: keep the maps in one and
the book in another, and clicking an area on a map moves only the book window.

Tested with macOS Preview. The link stores a relative filename, so the
companion and the linked book must sit in the same directory, and the linked
book must keep the name recorded in the links.
"""

import argparse
import sys
from pathlib import Path

import fitz

import avlink


def build(book_path, maps_path, target_name, out_path, link_entities):
    doc = fitz.open(book_path)
    maps = fitz.open(maps_path)

    link_targets = avlink.get_link_targets(doc, link_entities)
    if not link_targets:
        sys.exit(f"No table of contents found in {book_path}")
    map_links = avlink.parse_map_links(avlink.resource_path("map_links.txt"))
    if not map_links:
        sys.exit("map_links.txt not found -- run this from a checkout of avlink")

    # The maps go at the end of the linked book, so body page numbers there are
    # the same as in the unlinked book these targets came from.
    ref_scale = 6000 / max(info[2] for info in maps.get_page_images(3))
    src_page_nos = sorted(
        set(map_links.keys()) | {p - 1 for p in avlink.EXTRA_MAP_PAGES}
    )

    out = fitz.open()
    for pno in src_page_nos:
        out.insert_pdf(maps, from_page=pno, to_page=pno)

    # Carry the maps book's own bookmarks over to the new page numbers.
    index = {p: i for i, p in enumerate(src_page_nos)}
    toc = [
        [level, title, index[page - 1] + 1]
        for level, title, page, *_ in maps.get_toc()
        if page - 1 in index
    ]
    if toc:
        out.set_toc(toc)

    added = unresolved = 0
    for i, page in enumerate(out):
        entries = map_links.get(src_page_nos[i])
        if not entries:
            continue
        infos = page.get_image_info()
        if not infos:
            continue

        img_info = max(infos, key=lambda inf: fitz.Rect(inf["bbox"]).get_area())
        bbox = fitz.Rect(img_info["bbox"])
        ref_w = img_info["width"] * ref_scale
        ref_h = img_info["height"] * ref_scale

        page_area_prefix = entries[0][0]
        page_dx, page_dy = avlink.MAP_PAGE_OFFSETS.get(page_area_prefix, (0.0, 0.0))
        if src_page_nos[i] == 28:
            page_dx, page_dy = (15.0, 0.0)
        if page_area_prefix == "4" and ref_scale == 1.0:
            page_dx, page_dy = (0.0, 62.0)

        for area_prefix, label, link_rect in entries:
            full_name = label if "-" in label else f"{area_prefix}-{label}"
            target = link_targets.get(full_name.lower())
            if target is None:
                unresolved += 1
                continue

            rect = fitz.Rect(
                bbox.x0 + link_rect.x0 / ref_w * bbox.width,
                bbox.y0 + link_rect.y0 / ref_h * bbox.height,
                bbox.x0 + link_rect.x1 / ref_w * bbox.width,
                bbox.y0 + link_rect.y1 / ref_h * bbox.height,
            )
            rect.x0 += page_dx
            rect.x1 += page_dx
            rect.y0 += page_dy
            rect.y1 += page_dy

            page.insert_link({
                "kind": fitz.LINK_GOTOR,
                "from": rect,
                "file": target_name,
                "page": target,
                "to": fitz.Point(0, 0),
            })
            added += 1

    out.save(out_path, deflate=True, garbage=2, use_objstms=True)
    print(f"{out.page_count} map pages, {len(toc)} bookmarks")
    print(f"Added {added} links, {unresolved} labels had no target")
    print(f"Saved to '{out_path}'")


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("book", help="The unlinked 'Halls of Arden Vul' PDF")
    parser.add_argument("maps", help="The 'Maps of Arden Vul' PDF")
    parser.add_argument(
        "--target",
        help="Filename the links should point at. Must name a file sitting "
        + "next to the output. Defaults to the name avlink gives its output.",
    )
    parser.add_argument("-o", "--output", help="Output filename")
    parser.add_argument(
        "--no-entities",
        dest="link_entities",
        action="store_false",
        help="Match a book linked by 'avlink --no-entities'",
    )
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv[1:])

    book = Path(args.book)
    target = args.target or f"{book.stem}_linked.pdf"
    out = Path(args.output or book.with_name(f"{book.stem}_maps_linked.pdf"))
    if out.exists() and not args.overwrite:
        sys.exit(f"Output file {out} already exists. Use --overwrite to replace it.")

    build(book, Path(args.maps), target, out, args.link_entities)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
