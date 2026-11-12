"""Merging two people (the same person found twice by face grouping)."""
from __future__ import annotations

import time

import store


def merge_people(job: dict) -> None:
    """Move every face and photo link of one person (job["from"]) to another (job["into"])."""
    src, dst = job["from"], job["into"]
    t = store.table()
    src_p, dst_p = store.get_person(src) or {}, store.get_person(dst) or {}
    links = store.person_links(src, "")
    with t.batch_writer() as bw:
        for link in links:
            if link["sk"] == "META":
                continue
            bw.put_item(Item=store.to_dynamo({**link, "pk": f"PERSON#{dst}"}))
            bw.delete_item(Key={"pk": link["pk"], "sk": link["sk"]})
    for link in links:
        if link["sk"].startswith("FACE#"):
            store.set_fields(link["sk"], "META", person_id=dst)
        elif link["sk"].startswith("ITEM#"):
            it = store.get_item(link["item_id"])
            if it:
                faces = [{**f, "person_id": dst if f["person_id"] == src else f["person_id"]} for f in it.get("faces", [])]
                store.set_fields(f"ITEM#{it['id']}", "META", faces=faces, people=sorted({f["person_id"] for f in faces}))
    extra = [src_p["name"]] if src_p.get("name") and src_p.get("name") != dst_p.get("name") else []
    store.set_fields(f"PERSON#{dst}", "META",
                     aliases=sorted(set(dst_p.get("aliases", []) + src_p.get("aliases", []) + extra)),
                     me_for=sorted(set(dst_p.get("me_for", []) + src_p.get("me_for", []))),
                     name=dst_p.get("name") or src_p.get("name", ""))
    store.add_count(f"PERSON#{dst}", "META", int(src_p.get("face_count", 0)), attr="face_count")
    store.set_fields(f"PERSON#{src}", "META", face_count=0, merged_at=int(time.time()))
