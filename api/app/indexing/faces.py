"""Faces: which person each new face belongs to (the household's most similar known faces, or a new person), and
the rows that link a face, its photo and its person."""
from __future__ import annotations

import os
import time
import uuid

import boto3
from botocore.exceptions import ClientError

import store

FACE_MATCH_THRESHOLD = float(os.environ.get("FACE_MATCH_THRESHOLD", "0.5"))  # cosine similarity (ArcFace)
NEIGHBOURS = 10


def add_faces(item: dict, raw_faces: list[dict]) -> list[dict]:
    """Store each detected face (vector, person, links) and return them as the item keeps them."""
    hid = item["household"]
    faces = []
    for i, f in enumerate(raw_faces):
        face_id = f"{item['id']}-{i:02d}"
        person_id = match_person(hid, f["embedding"])
        store.client("s3vectors").put_vectors(
            vectorBucketName=store.VECTOR_BUCKET, indexName=store.FACES_INDEX,
            vectors=[{"key": face_id, "data": {"float32": f["embedding"]}, "metadata": {"household": hid, "item": item["id"]}}],
        )
        face = {"face_id": face_id, "person_id": person_id, "box": f["box"], "confidence": round(f.get("score", 1.0) * 100, 1)}
        save_face(item, face)
        faces.append(face)
    return faces


def match_person(hid: str, embedding: list[float]) -> str:
    """Person (in this household) of the most similar known faces, or a new unnamed person."""
    matches = [(k, sim) for k, sim in store.query_vectors(embedding, NEIGHBOURS, store.household_filter(hid), index=store.FACES_INDEX)
               if sim >= FACE_MATCH_THRESHOLD]
    if matches:
        known = _face_people([k for k, _ in matches])
        votes: dict[str, float] = {}
        for k, sim in matches:
            pid = known.get(k)
            if pid:
                votes[pid] = votes.get(pid, 0.0) + sim
        if votes:
            return max(votes, key=votes.get)
    return _new_person(hid)


def _new_person(hid: str) -> str:
    pid = uuid.uuid4().hex[:12]
    store.table().put_item(
        Item={"pk": f"PERSON#{pid}", "sk": "META", "gsi2pk": f"PEOPLE#{hid}", "gsi2sk": pid, "id": pid, "household": hid,
              "name": "", "aliases": [], "me_for": [], "hidden": False, "face_count": 0, "created": int(time.time())},
        ConditionExpression="attribute_not_exists(pk)",
    )
    return pid


def _face_people(face_ids: list[str]) -> dict[str, str]:
    """face_id -> person_id, following merges (a merged person points to its new id)."""
    ddb = boto3.resource("dynamodb", region_name=store.REGION)
    out: dict[str, str] = {}
    for group in store.chunks(face_ids, 100):
        r = ddb.batch_get_item(RequestItems={store.TABLE: {"Keys": [{"pk": f"FACE#{i}", "sk": "META"} for i in group]}})
        for it in r["Responses"].get(store.TABLE, []):
            out[it["face_id"]] = it["person_id"]
    for fid, pid in list(out.items()):
        p = store.get_person(pid)
        if p and p.get("merged_into"):
            out[fid] = p["merged_into"]
    return out


def save_face(item: dict, face: dict) -> None:
    """The face's own row, its links from the person (to the face and to the photo), and the person's count."""
    pid, fid = face["person_id"], face["face_id"]
    t = store.table()
    t.put_item(Item=store.to_dynamo({"pk": f"FACE#{fid}", "sk": "META", **face, "item_id": item["id"], "taken_at": item["taken_at"]}))
    t.put_item(Item=store.to_dynamo({"pk": f"PERSON#{pid}", "sk": f"FACE#{fid}", "item_id": item["id"]}))
    t.put_item(Item={"pk": f"PERSON#{pid}", "sk": f"ITEM#{item['taken_at']}#{item['id']}", "item_id": item["id"]})
    t.update_item(Key={"pk": f"PERSON#{pid}", "sk": "META"}, UpdateExpression="ADD face_count :one",
                  ExpressionAttributeValues={":one": 1})
    _maybe_cover(item, face)


def _maybe_cover(item: dict, face: dict) -> None:
    """Keep the largest, clearest face as the person's cover photo."""
    score = store.to_dynamo(round(face["box"]["width"] * face["box"]["height"] * face["confidence"], 4))
    try:
        store.table().update_item(
            Key={"pk": f"PERSON#{face['person_id']}", "sk": "META"},
            UpdateExpression="SET cover = :c, cover_score = :s",
            ConditionExpression="attribute_not_exists(cover_score) OR cover_score < :s",
            ExpressionAttributeValues={":c": store.to_dynamo({"item_id": item["id"], "thumb": item["thumb"], "box": face["box"]}), ":s": score},
        )
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
