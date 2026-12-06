"""Shared AWS clients and data access for the Keepsake API, indexer and jobs.

Everything belongs to a *household*. A self-hosted Keepsake has one household; the same model lets one
deployment serve many households later (open sign-up), with every read and write scoped by household.

DynamoDB single-table layout (table = $TABLE):
  HH#<hid>       / META                  household (name, created)
  HH#<hid>       / MEMBER#<email>        who can sign in, and their role (owner | admin | member)
  USER#<email>   / HH#<hid>              reverse lookup: which household an email belongs to
  HH#<hid>       / ACCOUNT#<aid>         a linked iCloud account; gsi2 = ACCOUNTS / <hid>#<aid> (for the monthly run)
  SESSION#h:<sha256 of cookie> / META    signed-in browser session (expires via TTL); only the hash is stored
  USERSESS#<email> / SESSION#h:...       a person's sessions, for "Sign out everywhere"
  AUTH#<state>   / META                  in-flight sign-in (expires via TTL)
  ITEM#<id>      / META                  one photo/video; gsi1 = TL#<hid>#<aid> / <taken_at>#<id> (timeline)
  PERSON#<pid>   / META                  a face cluster ("person"); gsi2 = PEOPLE#<hid> / <pid>
  PERSON#<pid>   / ITEM#<taken>#<id>     link person -> item
  FACESUGG#<hid> / LIST                  "Same person?" suggestions (NOTSAME#<hid> / <pid>#<pid>: answered no)
  DUPS#<hid>     / INFO, PAGE#<n>        possible duplicates (DUPOK#<hid> / <hash>: not duplicates)
  PERSON#<pid>   / FACE#<face_id>        link person -> face (for merges)
  FACE#<fid>     / META                  one detected face (person_id, item_id, box)

The code is split by what it's about; everything is used as store.<name>:
    settings    where things are          clients   AWS clients       rows      reading/writing rows
    households  households, members       accounts  iCloud accounts   photos    items and people
    vectors     S3 Vectors                embeddings  text embeddings for search
"""
# ruff: noqa: F401, I001 - this file only gathers the package's names
from store.settings import (ARCHIVE_BUCKET, DEFAULT_HOUSEHOLD, EMBED_MODEL, FACES_INDEX, MODELS_DIR, PROJECT, REGION,
                            TABLE, VECTOR_BUCKET, VECTOR_INDEX)
from store.clients import client, table
from store.rows import add_count, chunks, claim_once, from_dynamo, get, now, query_all, set_fields, to_dynamo
from store.households import (delete_member, ensure_household, get_household, get_member, household_of, list_members,
                              put_member)
from store.accounts import (all_accounts, get_account, household_prefix, list_accounts, password_param,
                            update_account)
from store.photos import batch_get_items, get_item, get_person, list_people, person_item_ids, person_links
from store.vectors import cosine, get_vectors, household_filter, household_vector_pages, query_vectors
from store.embeddings import embed_text
