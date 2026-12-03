"""Serve only authorized video files, with byte ranges for browser seeking."""
import re
from pathlib import Path

from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_safe
from django.views.static import serve as serve_media_file
from wagtail.models import Page

from .videos import PRIVATE_VIDEO_DIRECTORY, UploadedVideo


def can_preview_uploaded_video(request):
    user = getattr(request, "user", None)
    return user is not None and user.has_perm("home.change_uploadedvideo")


def can_watch_page(request, page):
    return page.live and not page.get_ancestors().filter(live=False).exists() and all(
        restriction.accept_request(request) for restriction in page.get_view_restrictions()
    )


def page_uses_video(page, video_id):
    fields = ("sections", "after_body") if page.content_type.model == "homepage" else ("body", "sections", "after_body")
    for field in fields:
        stream = getattr(page, field, None)
        if stream is None:
            continue
        for block in stream.raw_data:
            if block["type"] == "uploaded_video":
                value = block["value"]
                if value.get("is_visible", True) and str(value.get("video")) == str(video_id):
                    return True
    return False


def byte_range(header, size):
    if not header:
        return None
    match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", header)
    if not match:
        # A normal full response is valid when the requested range unit or
        # multipart format is unsupported.
        return None
    first, last = match.groups()
    if size == 0 or not (first or last):
        raise ValueError("Unsatisfiable range")
    if first:
        start = int(first)
        end = min(int(last), size - 1) if last else size - 1
    else:
        start = size - min(int(last), size)
        end = size - 1
    if start > end:
        raise ValueError("Unsatisfiable range")
    return start, end


class VideoSlice:
    def __init__(self, file, start, length):
        file.seek(start)
        self.file = file
        self.remaining = length

    def read(self, size):
        data = self.file.read(min(size, self.remaining))
        self.remaining -= len(data)
        return data

    def close(self):
        self.file.close()


def stream_video(request, video):
    if not video.file:
        raise Http404
    try:
        size = video.file.size
    except OSError as error:
        raise Http404 from error
    headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    header = request.headers.get("Range") if request.method == "GET" and not request.headers.get("If-Range") else None
    try:
        requested = byte_range(header, size)
    except ValueError:
        headers["Content-Range"] = f"bytes */{size}"
        return HttpResponse(status=416, headers=headers)
    status = 200
    length = size
    if requested:
        start, end = requested
        length = end - start + 1
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        status = 206
    headers["Content-Length"] = str(length)
    if request.method == "HEAD":
        return HttpResponse(status=status, headers=headers, content_type="video/mp4")
    try:
        source = video.file.open("rb")
        if requested:
            source = VideoSlice(source, start, length)
    except OSError as error:
        raise Http404 from error
    return FileResponse(source, status=status, headers=headers, content_type="video/mp4")


@require_safe
def watch_video(request, page_id, video_id):
    page = get_object_or_404(Page.objects.live(), pk=page_id).specific
    if not can_watch_page(request, page) or not page_uses_video(page, video_id):
        raise Http404
    return stream_video(request, get_object_or_404(UploadedVideo, pk=video_id))


@require_safe
def preview_video(request, video_id):
    if not can_preview_uploaded_video(request):
        raise Http404
    return stream_video(request, get_object_or_404(UploadedVideo, pk=video_id))


def serve_debug_media(request, path, document_root):
    root = Path(document_root).resolve()
    private = (root / PRIVATE_VIDEO_DIRECTORY).resolve()
    if (root / path.lstrip("/")).resolve().is_relative_to(private):
        raise Http404
    return serve_media_file(request, path, document_root=document_root)
