"""Static files with byte ranges, which browsers need to seek audio and video."""

from __future__ import annotations

import re
from pathlib import Path

from starlette.datastructures import Headers
from starlette.responses import FileResponse, Response, StreamingResponse
from starlette.staticfiles import StaticFiles

RANGE_PATTERN = re.compile(r"bytes=(\d*)-(\d*)")
BLOCK_SIZE = 64 * 1024


class RangeStaticFiles(StaticFiles):
    """The pinned Starlette release ignores Range headers, so handle single ranges here."""

    def file_response(self, full_path, stat_result, scope, status_code=200) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        if not isinstance(response, FileResponse):
            return response
        response.headers["accept-ranges"] = "bytes"
        request_headers = Headers(scope=scope)
        match = RANGE_PATTERN.fullmatch(request_headers.get("range", "").strip())
        if status_code != 200 or not match or match.groups() == ("", ""):
            return response
        validator = request_headers.get("if-range")
        if validator and validator not in (
            response.headers.get("etag"),
            response.headers.get("last-modified"),
        ):
            return response

        size = stat_result.st_size
        first, last = match.groups()
        start = int(first) if first else max(0, size - int(last))
        end = min(int(last), size - 1) if first and last else size - 1
        if first and last and int(last) < start:
            return response
        if start >= size:
            return Response(status_code=416, headers={"content-range": f"bytes */{size}"})

        headers = dict(response.headers)
        headers["content-range"] = f"bytes {start}-{end}/{size}"
        headers["content-length"] = str(end - start + 1)
        body = iter(()) if scope["method"] == "HEAD" else _read_range(full_path, start, end)
        return StreamingResponse(body, status_code=206, headers=headers)


def _read_range(path: str | Path, start: int, end: int):
    remaining = end - start + 1
    with open(path, "rb") as handle:
        handle.seek(start)
        while remaining > 0:
            block = handle.read(min(BLOCK_SIZE, remaining))
            if not block:
                return
            remaining -= len(block)
            yield block
