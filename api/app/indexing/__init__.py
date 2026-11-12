"""The indexer's pieces (indexer.py is the Lambda handler).

    items        indexing a new item file, refreshing one seen before
    faces        faces: which person each belongs to, and the rows that link them
    collections  Apple's Media Types: which collections an item is in, and their rows and counts
    tags         Apple's media types of items already indexed (apple.tags.json)
    months       photos per month (the year rail, Years and Months) and each month's cover
    geo          the map index
"""
