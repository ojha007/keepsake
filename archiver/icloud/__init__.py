"""iCloud Photos through pyicloud: sign in, list every asset with its Apple asset ID, stream files to disk, and
delete by asset ID. Each asset also carries Apple's media types (`tags`), for the app's collections: screenshots and
bursts come from the asset record; panoramas, slo-mo and time-lapse from Apple's smart albums.

    assets     Asset and Version, and turning pyicloud's records into them
    client     ICloud: one signed-in account
    links      refreshing download links (they expire after a few minutes)
    streaming  downloading one file, checked and retried
    refusals   AuthNeeded / AuthFailed, and Apple's refusals in plain words
"""
from icloud.assets import Asset, Version, clean_name, to_asset, version_names
from icloud.client import ICloud
from icloud.refusals import TERMS, AuthFailed, AuthNeeded, PhotosUnavailable, cause_chain, explain, refusal

__all__ = ["TERMS", "Asset", "AuthFailed", "AuthNeeded", "ICloud", "PhotosUnavailable", "Version", "cause_chain",
           "clean_name", "explain", "refusal", "to_asset", "version_names"]
