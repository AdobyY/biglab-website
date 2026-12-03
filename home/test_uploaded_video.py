import struct
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse
from wagtail.models import Locale, Page, PageViewRestriction, Site

from .content_snapshot import export_bundle, import_bundle
from .models import ContentPage, ProjectPage
from .video_views import serve_debug_media
from .videos import UploadedVideo, validate_uploaded_video


def box(kind, payload):
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


def duration_box(kind, milliseconds):
    return box(kind, b"\x00" * 12 + struct.pack(">II", 1000, milliseconds))


def video_track(kind, milliseconds):
    return box(b"trak", box(b"mdia", duration_box(b"mdhd", milliseconds) + box(b"hdlr", b"\x00" * 8 + kind)))


def video_upload(milliseconds=5000, *, audio_milliseconds=None, fragmented=False, name="example.mp4"):
    movie = duration_box(b"mvhd", milliseconds) + video_track(b"vide", milliseconds)
    if audio_milliseconds is not None:
        movie += video_track(b"soun", audio_milliseconds)
    content = box(b"ftyp", b"isom\x00\x00\x00\x01") + box(b"moov", movie)
    if fragmented:
        content += box(b"moof", b"")
    return SimpleUploadedFile(name, content + box(b"mdat", bytes(range(100))), content_type="video/mp4")


class UploadedVideoValidationTests(SimpleTestCase):
    def test_limit_is_inclusive_and_applies_to_timed_tracks(self):
        validate_uploaded_video(video_upload(600000))
        with self.assertRaisesMessage(ValidationError, "10 minutes or shorter"):
            validate_uploaded_video(video_upload(600001))
        with self.assertRaisesMessage(ValidationError, "10 minutes or shorter"):
            validate_uploaded_video(video_upload(599000, audio_milliseconds=600001))

    def test_invalid_or_unverifiable_files_are_rejected(self):
        with self.assertRaisesMessage(ValidationError, "Upload an MP4 video"):
            validate_uploaded_video(video_upload(name="video.mov"))
        with self.assertRaisesMessage(ValidationError, "complete MP4 video file"):
            validate_uploaded_video(SimpleUploadedFile("not-video.mp4", b"text", content_type="video/mp4"))
        with self.assertRaisesMessage(ValidationError, "fragmented MP4"):
            validate_uploaded_video(video_upload(fragmented=True))


class UploadedVideoEditorTests(TestCase):
    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        settings = self.settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)
        Site.clear_site_root_paths_cache()
        self.addCleanup(Site.clear_site_root_paths_cache)
        home = Site.objects.get(is_default_site=True).root_page.specific
        self.project = ProjectPage.objects.child_of(home).get(slug="parta")
        self.editor = get_user_model().objects.create_user("video-editor", password="test-password")
        self.editor.groups.add(Group.objects.get(name="Editors"))
        self.client.force_login(self.editor)
        self.video = UploadedVideo.objects.create(title="Project introduction", file=video_upload())

    def watch_url(self, page=None):
        return reverse("watch_uploaded_video", args=[(page or self.project).pk, self.video.pk])

    def test_editor_uploads_via_chooser_and_publishes_to_existing_parta(self):
        chooser = UploadedVideo.snippet_viewset.chooser_viewset.url_namespace
        chooser_response = self.client.get(reverse(f"{chooser}:choose"))
        self.assertContains(chooser_response, "Upload MP4")
        invalid = self.client.post(reverse(f"{chooser}:create"), {
            "title": "Over limit", "file": video_upload(600001),
        })
        self.assertContains(invalid, "10 minutes or shorter")
        self.assertFalse(UploadedVideo.objects.filter(title="Over limit").exists())
        response = self.client.post(reverse(f"{chooser}:create"), {
            "title": "Uploaded from the chooser", "file": video_upload(),
        })
        self.assertEqual(response.status_code, 200)
        self.video = UploadedVideo.objects.get(title="Uploaded from the chooser")
        self.assertContains(response, str(self.video.pk))
        published = self.client.post(f"/admin/pages/{self.project.pk}/edit/", {
            "title": self.project.title, "slug": self.project.slug,
            "body-count": "1", "body-0-type": "uploaded_video", "body-0-order": "0", "body-0-deleted": "",
            "body-0-value-video": str(self.video.pk), "body-0-value-caption": "Welcome to PARTA",
            "sections-count": "0", "after_body-count": "0", "action-publish": "Publish",
        })
        self.assertEqual(published.status_code, 302)
        self.project.refresh_from_db()
        self.client.logout()
        public = self.client.get(self.project.url)
        self.assertContains(public, f'<source src="{self.watch_url()}" type="video/mp4">', html=True)
        self.assertContains(public, "Welcome to PARTA")
        self.assertEqual(self.client.head(self.watch_url()).status_code, 200)

    def test_library_form_validates_file_type_and_duration_as_well(self):
        url = "/admin/snippets/home/uploadedvideo/add/"
        bad = self.client.post(url, {"title": "Wrong file", "file": video_upload(name="video.mov")})
        self.assertContains(bad, "Upload an MP4 video")
        self.assertFalse(UploadedVideo.objects.filter(title="Wrong file").exists())
        good = self.client.post(url, {"title": "Valid file", "file": video_upload(600000)})
        self.assertEqual(good.status_code, 302)
        self.assertTrue(UploadedVideo.objects.filter(title="Valid file").exists())

    def test_draft_preview_and_published_restrictions_cannot_be_bypassed(self):
        audience = self.project.add_child(instance=ContentPage(title="For families", slug="for-families"))
        audience.body = [("uploaded_video", {"video": self.video})]
        draft = audience.save_revision()
        preview = reverse("preview_uploaded_video", args=[self.video.pk])
        self.assertEqual(self.client.head(preview).status_code, 200)
        self.assertEqual(self.client.head(self.watch_url(audience)).status_code, 404)
        draft.publish()
        self.client.logout()
        self.assertEqual(self.client.head(preview).status_code, 404)
        self.assertEqual(self.client.head(self.watch_url(audience)).status_code, 200)
        restriction = PageViewRestriction.objects.create(page=self.project, restriction_type=PageViewRestriction.LOGIN)
        self.assertEqual(self.client.head(self.watch_url(audience)).status_code, 404)
        self.client.force_login(self.editor)
        self.assertEqual(self.client.head(self.watch_url(audience)).status_code, 200)
        restriction.delete()
        Page.objects.filter(pk=self.project.pk).update(live=False)
        self.assertEqual(self.client.head(self.watch_url(audience)).status_code, 404)

    def test_hidden_sections_and_normal_media_url_do_not_serve_files(self):
        self.project.sections = [("uploaded_video", {"video": self.video, "is_visible": False})]
        self.project.save_revision().publish()
        self.assertNotContains(self.client.get(self.project.url), self.watch_url())
        self.assertEqual(self.client.head(self.watch_url()).status_code, 404)
        request = RequestFactory().get(self.video.file.url)
        with self.assertRaises(Http404):
            serve_debug_media(request, self.video.file.name, Path(self.video.file.path).parent.parent)

    def test_public_range_responses_and_czech_alias_reuse_uploaded_file(self):
        self.project.body = [("uploaded_video", {"video": self.video})]
        self.project.save_revision().publish()
        cs, _ = Locale.objects.get_or_create(language_code="cs")
        root = self.project.get_parent()
        if not root.has_translation(cs):
            root.copy_for_translation(cs).save_revision().publish()
        translated = self.project.get_translation_or_none(cs)
        if translated is None:
            translated = self.project.copy_for_translation(cs)
            translated.save_revision().publish()
        else:
            translated = translated.specific
            translated.body = self.project.body
            translated.save_revision().publish()

        with self.video.file.open("rb") as source:
            expected = source.read()
        self.client.logout()
        for owner in (self.project, translated):
            with self.subTest(owner=owner.pk):
                url = self.watch_url(owner)
                self.assertContains(self.client.get(owner.url), f'<source src="{url}" type="video/mp4">', html=True)
                head = self.client.head(url)
                self.assertEqual(head.status_code, 200)
                self.assertEqual(int(head["Content-Length"]), len(expected))
                self.assertEqual(head["Accept-Ranges"], "bytes")
                partial = self.client.get(url, headers={"Range": "bytes=3-9"})
                self.assertEqual(partial.status_code, 206)
                self.assertEqual(partial["Content-Range"], f"bytes 3-9/{len(expected)}")
                self.assertEqual(int(partial["Content-Length"]), 7)
                self.assertEqual(b"".join(partial.streaming_content), expected[3:10])
                partial.close()
                suffix = self.client.get(url, headers={"Range": "bytes=-5"})
                self.assertEqual(b"".join(suffix.streaming_content), expected[-5:])
                suffix.close()
                invalid = self.client.get(url, headers={"Range": f"bytes={len(expected)}-"})
                self.assertEqual(invalid.status_code, 416)
                self.assertEqual(invalid["Content-Range"], f"bytes */{len(expected)}")

    def test_snapshot_round_trip_keeps_video_and_chooser_reference(self):
        self.project.body = [("uploaded_video", {"video": self.video})]
        self.project.save_revision().publish()
        with TemporaryDirectory() as bundle:
            data = export_bundle(bundle)
            entry = next(item for item in data["assets"] if item["model"] == "home.uploadedvideo")
            self.assertEqual(entry["sha256"], self.video.file_hash)
            self.project.body = []
            self.project.save_revision().publish()
            self.video.delete()
            import_bundle(bundle)
        self.project.refresh_from_db()
        self.video = UploadedVideo.objects.get(title="Project introduction")
        self.assertEqual(self.project.body[0].value["video"], self.video)
        self.assertEqual(self.client.head(self.watch_url()).status_code, 200)
