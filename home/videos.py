"""Own uploaded video files and validate their presentation duration."""
import hashlib
import struct
import uuid
from fractions import Fraction
from pathlib import PurePath

from django import forms
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from wagtail.admin.forms import WagtailAdminModelForm
from wagtail.admin.panels import FieldPanel
from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.chooser import SnippetChooserViewSet
from wagtail.snippets.views.snippets import SnippetViewSet


PRIVATE_VIDEO_DIRECTORY = "private-videos"
MAX_VIDEO_SECONDS = 600


def video_upload_path(instance, filename):
    return f"{PRIVATE_VIDEO_DIRECTORY}/{uuid.uuid4().hex}.mp4"


def mp4_boxes(source, start, end):
    """Read MP4 box headers without loading the media payload."""
    cursor = start
    while cursor < end:
        source.seek(cursor)
        size, kind = struct.unpack(">I4s", source.read(8))
        header_size = 8
        if size == 1:
            size, = struct.unpack(">Q", source.read(8))
            header_size = 16
        elif size == 0:
            size = end - cursor
        if size < header_size or cursor + size > end:
            raise ValueError("Invalid MP4 box size")
        yield kind, cursor + header_size, cursor + size
        cursor += size


def box_contents(source, box, offset, length):
    start, end = box
    if start + offset + length > end:
        raise ValueError("Truncated MP4 header")
    source.seek(start + offset)
    return source.read(length)


def mp4_duration(source, box):
    version = box_contents(source, box, 0, 1)
    if version == b"\x00":
        timescale, duration = struct.unpack(">II", box_contents(source, box, 12, 8))
        unknown_duration = 0xFFFFFFFF
    elif version == b"\x01":
        timescale, duration = struct.unpack(">IQ", box_contents(source, box, 20, 12))
        unknown_duration = 0xFFFFFFFFFFFFFFFF
    else:
        raise ValueError("Unknown MP4 duration format")
    if duration == unknown_duration:
        raise ValueError("Unknown MP4 duration")
    return Fraction(duration, timescale)


def validate_uploaded_video(upload):
    if PurePath(upload.name).suffix.lower() != ".mp4":
        raise ValidationError("Upload an MP4 video.", code="invalid_video_type")
    position = upload.tell()
    try:
        top = {kind: (start, end) for kind, start, end in mp4_boxes(upload, 0, upload.size)}
        if b"moof" in top:
            raise ValidationError(
                "The full duration of this fragmented MP4 cannot be verified. Export it as a standard MP4 and upload it again.",
                code="fragmented_video",
            )
        if top[b"ftyp"][1] - top[b"ftyp"][0] < 8 or top[b"mdat"][1] <= top[b"mdat"][0]:
            raise ValueError("Missing MP4 file or media data")
        movie = list(mp4_boxes(upload, *top[b"moov"]))
        duration_boxes = {kind: (start, end) for kind, start, end in movie}
        duration = mp4_duration(upload, duration_boxes[b"mvhd"])
        video_tracks = []
        track_durations = []
        for kind, start, end in movie:
            if kind != b"trak":
                continue
            track = {kind: (start, end) for kind, start, end in mp4_boxes(upload, start, end)}
            media = {kind: (start, end) for kind, start, end in mp4_boxes(upload, *track[b"mdia"])}
            track_duration = mp4_duration(upload, media[b"mdhd"])
            track_durations.append(track_duration)
            if box_contents(upload, media[b"hdlr"], 8, 4) == b"vide":
                video_tracks.append(track_duration)
        if not video_tracks or duration <= 0 or any(seconds <= 0 for seconds in video_tracks):
            raise ValueError("No timed video track")
    except (KeyError, OSError, ValueError, ZeroDivisionError, struct.error) as error:
        raise ValidationError(
            "The duration could not be read. Upload a complete MP4 video file.",
            code="invalid_video",
        ) from error
    finally:
        upload.seek(position)
    if max(duration, *track_durations) > MAX_VIDEO_SECONDS:
        raise ValidationError("Upload a video that is 10 minutes or shorter.", code="video_too_long")


class UploadedVideoForm(WagtailAdminModelForm):
    class Meta:
        widgets = {"file": forms.FileInput(attrs={"accept": "video/mp4,.mp4"})}


class UploadedVideo(models.Model):
    title = models.CharField(max_length=180)
    file = models.FileField(
        upload_to=video_upload_path, max_length=160,
        help_text="MP4 video up to 10 minutes. An H.264 MP4 plays on the widest range of devices.",
    )
    file_hash = models.CharField(max_length=64, editable=False)

    base_form_class = UploadedVideoForm
    panels = [FieldPanel("title"), FieldPanel("file")]

    class Meta:
        ordering = ["title", "pk"]
        verbose_name = "uploaded video"
        verbose_name_plural = "uploaded videos"

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.file and not self.file._committed:
            try:
                validate_uploaded_video(self.file)
            except ValidationError as error:
                raise ValidationError({"file": error}) from error

    def save(self, *args, **kwargs):
        previous = None
        if self.file and not self.file._committed:
            self.clean()
            self.file.seek(0)
            self.file_hash = hashlib.file_digest(self.file, "sha256").hexdigest()
            self.file.seek(0)
            if self.pk:
                previous = type(self).objects.filter(pk=self.pk).values_list("file", flat=True).first()
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "file_hash"}
        super().save(*args, **kwargs)
        if previous and previous != self.file.name:
            remove_video_file(self.file.storage, previous, self._state.db)


def remove_video_file(storage, name, using):
    transaction.on_commit(lambda: storage.delete(name), using=using, robust=True)


@receiver(post_delete, sender=UploadedVideo)
def remove_deleted_video(sender, instance, using, **kwargs):
    if instance.file:
        remove_video_file(instance.file.storage, instance.file.name, using)


class UploadedVideoChooserViewSet(SnippetChooserViewSet):
    form_fields = ["title", "file"]
    choose_one_text = "Choose or upload a video"
    create_action_label = "Upload"
    creation_tab_label = "Upload MP4"


class UploadedVideoViewSet(SnippetViewSet):
    icon = "media"
    chooser_viewset_class = UploadedVideoChooserViewSet


register_snippet(UploadedVideo, viewset=UploadedVideoViewSet)
