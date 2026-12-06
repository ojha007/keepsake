"""The API's routes, one module per area. Importing this package registers them all on web.router.router.
Every route declares its access (Access.PUBLIC / MEMBER / ADMIN) and goes through web.middleware."""
from routes import (  # noqa: F401 - imported to register their routes
    accounts,
    albums,
    collections,
    duplicates,
    items,
    library,
    members,
    people,
    photos,
    session,
    shares,
    storage,
    trips,
)
