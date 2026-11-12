"""make_previews.py's pieces, one job per module.

    settings  sizes and switches (from the environment)
    files     which files make up each asset, and which one it's shown by
    exif      location, camera and media types from a photo's metadata
    video     length, location, a still frame and a playable copy of a video (ffprobe / ffmpeg)
    jpegs     the preview and thumbnail
    media     everything read from an asset's files
    item      the item file that's uploaded for indexing
    process   one asset, start to finish
"""
