"""Explicit migration bridge; imports no legacy modules and registers no API on import."""
from fastapi import APIRouter
from fastapi.routing import APIRoute
import re


def build_media_io_router(*, poster: APIRouter, project_download: APIRouter,
                          raspi: APIRouter | None = None,
                          share: APIRouter | None = None,
                          share_reviewed: bool = False) -> APIRouter:
    """Use existing router objects, with no additional prefix.

    Review original global order and include_router options before replacing calls.
    Share acknowledgement is not authentication or a security audit.
    """
    if share is not None and share_reviewed is not True:
        raise ValueError('Share boundary must be reviewed explicitly')
    entries = [r for r in (poster, raspi, project_download, share) if r is not None]
    if len({id(r) for r in entries}) != len(entries):
        raise ValueError('Duplicate router object')
    hub = APIRouter()
    seen = set()
    for router in entries:
        if not isinstance(router, APIRouter) or not router.routes:
            raise ValueError('Expected nonempty APIRouter')
        for route in router.routes:
            if not isinstance(route, APIRoute):
                raise ValueError('Non-HTTP routes require separate review')
            if route.path in {'/api/system/apply-route-code', '/api/system/rollback-route-code', '/api/system/tests/run', '/api/system/tests/discover'}:
                raise ValueError('Local-only operation')
            shape = re.sub(r'\{[^}]+\}', '{}', route.path_format)
            for method in route.methods or ():
                key = (method, shape)
                if key in seen:
                    raise ValueError('Duplicate API in media_io')
                seen.add(key)
        hub.include_router(router)
    return hub
