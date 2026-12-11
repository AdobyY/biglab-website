import re

from django import forms
from django.http import Http404, HttpResponsePermanentRedirect, HttpResponseRedirect, QueryDict
from django.urls import reverse
from django.template import Context
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Prefetch, Q
from django.utils import timezone

from modelcluster.fields import ParentalManyToManyField
from modelcluster.models import ClusterableModel
from wagtail.admin.panels import FieldPanel, HelpPanel, MultiFieldPanel, TitleFieldPanel
from wagtail.contrib.settings.models import BaseSiteSetting, register_setting
from wagtail.contrib.routable_page.models import RoutablePageMixin, path
from wagtail.fields import RichTextField, StreamField
from wagtail.models import Page, TranslatableMixin
from wagtail.snippets.models import register_snippet

from .blocks import ABOUT_SECTION_BLOCKS, CONTENT_BLOCKS, HOME_SECTION_BLOCKS
from .editorial import EditorialPageForm
from .admin_forms import PublicationAdminForm, contrast_ratio
from .newsletter.models import NewsCategory
from .ui import UI_LABELS
from .videos import UploadedVideo


def editorial_panels():
    return [
        HelpPanel(template="home/admin/page_guide.html"),
        MultiFieldPanel([FieldPanel("intro")], heading="Page header"),
        MultiFieldPanel([FieldPanel("body"), FieldPanel("sections")], heading="Page sections"),
        MultiFieldPanel([FieldPanel("after_body")], heading="Content at the bottom", classname="collapsed"),
    ]


class BaseContentPage(Page):
    """Shared content fields used by editable BIG Lab pages."""

    base_form_class = EditorialPageForm

    intro = RichTextField(
        blank=True, features=["bold", "italic", "link"], verbose_name="Header introduction",
        help_text="Short introduction in the page header, above the sections.",
    )
    body = StreamField(
        CONTENT_BLOCKS, blank=True, use_json_field=True, verbose_name="Content before the sections",
        help_text="Text, images and links shown BEFORE your sections or the automatic list. Existing content stays visible when you use the section builder.",
    )
    after_body = StreamField(
        CONTENT_BLOCKS, blank=True, use_json_field=True,
        verbose_name="Content after the sections",
        help_text="Text, images and links shown AFTER all sections or the automatic list. On People, this appears below the team.",
    )
    sections = StreamField(
        HOME_SECTION_BLOCKS, blank=True, use_json_field=True, verbose_name="Page section builder",
        help_text="Sections appear in the order shown here. An empty builder uses the page's automatic layout. Adding any section replaces the AUTOMATIC LISTS, but keeps the header and content before/after the sections. Keep a list block if you want that list to remain visible.",
    )

    content_panels = Page.content_panels + editorial_panels()

    def indexable_paths(self, request):
        parts = self.get_url_parts(request=request)
        return {None: parts[2]} if parts and parts[2] else {}

    def serve_password_required_response(self, request, form, action_url):
        response = super().serve_password_required_response(request, form, action_url)
        response["X-Robots-Tag"] = "noindex"
        return response

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        home = HomePage.objects.ancestor_of(self, inclusive=True).filter(locale=self.locale).first()
        scope = Page.objects.descendant_of(home, inclusive=True) if home else Page.objects.none()

        def index(model):
            if isinstance(self, model):
                return self
            if (model is PeopleIndexPage and isinstance(self, PersonPage)) or (
                model is NewsIndexPage and isinstance(self, NewsPage)
            ):
                parent = self.get_parent()
                return parent.specific if parent and parent.live else None
            return model.objects.filter(pk__in=scope.values("pk")).live().first()

        science = index(SciencePage)
        people_index = index(PeopleIndexPage)
        news_index = index(NewsIndexPage)
        projects_index = index(ProjectsIndexPage)
        projects = ProjectPage.objects.filter(pk__in=scope.values("pk")).live().order_by("-start_date", "path")
        news = NewsPage.objects.child_of(news_index).live().order_by("-date", "-first_published_at", "path") if news_index else NewsPage.objects.none()
        today = timezone.localdate()
        context.update({
            "site_home": home,
            "science_page": science,
            "research_areas": science.research_topics() if science else ContentPage.objects.none(),
            "people_index": people_index,
            "people": PersonPage.objects.child_of(people_index).live().order_by("path") if people_index else PersonPage.objects.none(),
            "news_index": news_index,
            "news_items": news,
            "latest_news": news.first(),
            "projects_index": projects_index,
            "projects": projects,
            "current_projects": projects.filter(Q(end_date__isnull=True) | Q(end_date__gte=today)),
            "finished_projects": projects.filter(end_date__lt=today),
            "featured_projects": projects.filter(is_featured=True),
            "publications": Publication.objects.filter(locale=self.locale),
        })
        return context

    class Meta:
        abstract = True

    @property
    def editorial_guide(self):
        return {
            "homepage": "Edit the opening and the sections below it on this page. The lab introduction pairs with the research network unless you place that block separately. Edit contact content on the Contact page.",
            "sciencepage": "Edit each research topic on its child page. Link related publications from the Publication snippets.",
            "peopleindexpage": "Recommended: People. Add a child Person page for a new member; use Content after the sections for text below the team.",
            "personpage": "Edit the role, portrait and contact details here. Use Content before the sections for the biography; extra sections are optional.",
            "newsindexpage": "Recommended: News — full list. Add a child News page to publish a news item.",
            "newspage": "Set the publication date and write the article in Content before the sections. Extra sections are optional.",
            "projectsindexpage": "Recommended: Projects — full list, once for Current and once for Finished. Add a child Project page for a new project.",
            "projectpage": "Set project details here. Child pages can appear inline through Child pages — inline sections.",
            "contentpage": "Write the page in Content before the sections, or build it with text, image and media sections. Published child pages marked Show in menus appear automatically in In this section, unless a visible Child pages block already displays them.",
        }.get(self._meta.model_name, "")


class HomePage(RoutablePageMixin, BaseContentPage):
    """The site's opening and lab overview share one editorial record."""

    hero_title = models.CharField(max_length=160, default="About BIG Lab")
    hero_summary = models.TextField(blank=True, verbose_name="Hero summary")
    hero_image = models.ForeignKey(
        "wagtailimages.Image", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        help_text="Optional hero image; select the Image hero layout to display it.",
    )
    hero_layout = models.CharField(
        max_length=20, default="constellation",
        choices=[("constellation", "Constellation"), ("image", "Image"), ("text", "Text only")],
        verbose_name="Hero layout",
    )
    about_financing = RichTextField(
        blank=True, verbose_name="About / financing information",
        help_text="Shared funding text for Financing blocks on other pages that have no text of their own.",
    )
    sections = StreamField(
        ABOUT_SECTION_BLOCKS,
        blank=True,
        use_json_field=True,
        block_counts={"topic_network": {"max_num": 1}},
        verbose_name="Homepage sections",
        help_text="Arrange the sections beneath the homepage opening. The research network sits beside the introduction unless you place it separately.",
    )

    content_panels = Page.content_panels + [
        HelpPanel(template="home/admin/page_guide.html"),
        MultiFieldPanel(
            [FieldPanel("hero_title"), FieldPanel("hero_summary"), FieldPanel("hero_layout"), FieldPanel("hero_image")],
            heading="Hero",
        ),
        MultiFieldPanel([FieldPanel("sections")], heading="Page sections"),
        MultiFieldPanel(
            [FieldPanel("after_body"), FieldPanel("about_financing")],
            heading="Content at the bottom", classname="collapsed",
        ),
    ]

    subpage_types = [
        "home.ContentPage",
        "home.SciencePage",
        "home.PeopleIndexPage",
        "home.NewsIndexPage",
        "home.ProjectsIndexPage",
        "home.ProjectPage",
    ]

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        sections = [block for block in self.sections if block.value.get("is_visible")
                    and not (block.block_type == "callout" and block.value.get("anchor") == "collaborate")]
        has_network = any(block.block_type == "topic_network" for block in self.sections)
        introduction = next((block for block in sections if block.block_type == "about" and block.value.get("anchor") != "methods"), None)
        context.update({
            "homepage_sections": sections,
            "network_introduction": None if has_network else introduction,
            "standalone_network": not has_network and introduction is None,
        })
        return context

    def public_home_url(self, request=None):
        url = self.get_url(request=request)
        return reverse("english_homepage") if url == "/" else url

    def indexable_paths(self, request):
        paths = super().indexable_paths(request)
        if paths.get(None) == "/":
            paths[None] = self.public_home_url(request)
        return paths

    @path("about/", name="about")
    def about_page(self, request):
        url = self.public_home_url(request)
        query = request.GET.urlencode()
        return HttpResponsePermanentRedirect(f"{url}{'?' + query if query else ''}#home-sections")


class ContentPage(BaseContentPage):
    """A flexible information page, including Parta's future sub-pages."""

    cover_image = models.ForeignKey(
        "wagtailimages.Image", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    content_panels = Page.content_panels + [
        MultiFieldPanel([FieldPanel("cover_image")], heading="Page image"),
    ] + editorial_panels()

    show_in_menus_default = True
    parent_page_types = ["home.HomePage", "home.ContentPage", "home.ProjectPage", "home.SciencePage"]
    subpage_types = ["home.ContentPage"]

    def research_topic_parent(self):
        research = SciencePage.objects.parent_of(self).live().first()
        if research and research.research_topics().filter(pk=self.pk).exists():
            return research
        return None

    def indexable_paths(self, request):
        if self.research_topic_parent():
            return {}
        return super().indexable_paths(request)

    def serve(self, request, *args, **kwargs):
        if self.live and not getattr(request, "is_preview", False):
            research = self.research_topic_parent()
            if research and (url := research.topic_url(self, request=request)):
                return HttpResponseRedirect(url)
        return super().serve(request, *args, **kwargs)


class PeopleIndexPage(BaseContentPage):
    show_in_menus_default = True
    parent_page_types = ["home.HomePage"]
    subpage_types = ["home.PersonPage"]

    @property
    def directory_section(self):
        return next((
            block.value for block in self.sections
            if block.block_type == "people" and block.value.get("is_visible")
        ), None)


class PersonPage(BaseContentPage):
    role = models.CharField(max_length=120)
    portrait = models.ForeignKey(
        "wagtailimages.Image", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    card_summary = RichTextField(
        blank=True, features=["bold", "italic", "link"], verbose_name="Profile summary",
        help_text="Optional summary displayed on this person's profile.",
    )
    show_portrait = models.BooleanField(default=True)
    portrait_size = models.CharField(
        max_length=12,
        choices=[("small", "Small"), ("standard", "Standard"), ("large", "Large")],
        default="standard",
    )
    portrait_format = models.CharField(
        max_length=12,
        choices=[("portrait", "Portrait"), ("square", "Square"), ("original", "Original ratio")],
        default="portrait",
    )
    portrait_fit = models.CharField(
        max_length=12,
        choices=[("cover", "Crop to fill"), ("contain", "Show whole image")],
        default="cover",
    )
    email = models.EmailField(blank=True)
    profile_url = models.URLField(blank=True, help_text="Optional external profile URL.")

    content_panels = [
        TitleFieldPanel(
            "title", heading="Name",
            help_text="Enter the name as it should appear in the directory. Add academic titles to the biography.",
        ),
        MultiFieldPanel(
            [
                FieldPanel("role"),
                FieldPanel("card_summary"),
                FieldPanel("portrait"),
                FieldPanel("show_portrait"),
                FieldPanel("portrait_size"),
                FieldPanel("portrait_format"),
                FieldPanel("portrait_fit"),
            ],
            heading="Profile and portrait display",
        ),
        MultiFieldPanel([FieldPanel("email"), FieldPanel("profile_url")], heading="Contact"),
    ] + editorial_panels()

    parent_page_types = ["home.PeopleIndexPage"]
    subpage_types = []


class NewsIndexPage(BaseContentPage):
    show_in_menus_default = True
    parent_page_types = ["home.HomePage"]
    subpage_types = ["home.NewsPage"]

    def get_context(self, request, *args, newsletter_form=None, **kwargs):
        from .newsletter.views import signup_context

        context = super().get_context(request, *args, **kwargs)
        context.update(signup_context(self, request, newsletter_form))
        return context

    def serve(self, request, *args, **kwargs):
        if request.method == "POST":
            from .newsletter.views import subscribe

            return subscribe(self, request)
        return super().serve(request, *args, **kwargs)


class NewsPage(BaseContentPage):
    date = models.DateField("publication date")
    newsletter_category = models.CharField(
        max_length=11, choices=NewsCategory, default=NewsCategory.GENERAL,
        help_text="Select Publication announcement to also email subscribers who chose publications only. "
                  "Each language version is emailed the first time it is published.",
    )
    cover_image = models.ForeignKey(
        "wagtailimages.Image", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    content_panels = Page.content_panels + [
        MultiFieldPanel([
            FieldPanel("date"), FieldPanel("cover_image"), FieldPanel("newsletter_category"),
        ], heading="News details"),
    ] + editorial_panels()

    parent_page_types = ["home.NewsIndexPage"]
    subpage_types = []


class ProjectsIndexPage(BaseContentPage):
    show_in_menus_default = True
    parent_page_types = ["home.HomePage"]
    subpage_types = ["home.ProjectPage"]

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        projects = ProjectPage.objects.child_of(self).live().order_by("-start_date", "path")
        today = timezone.localdate()
        context["projects"] = projects
        context["current_projects"] = projects.filter(Q(end_date__isnull=True) | Q(end_date__gte=today))
        context["finished_projects"] = projects.filter(end_date__lt=today)
        return context


class ProjectPage(BaseContentPage):
    start_date = models.DateField(blank=True, null=True)
    end_date = models.DateField(blank=True, null=True)
    funder = models.CharField(max_length=255, blank=True)
    external_url = models.URLField(blank=True)
    is_featured = models.BooleanField(default=False)

    content_panels = Page.content_panels + [
        MultiFieldPanel(
            [
                FieldPanel("start_date"),
                FieldPanel("end_date"),
                FieldPanel("funder"),
                FieldPanel("external_url"),
                FieldPanel("is_featured"),
            ],
            heading="Project details",
        ),
    ] + editorial_panels()

    show_in_menus_default = True
    parent_page_types = ["home.HomePage", "home.ProjectsIndexPage"]
    subpage_types = ["home.ContentPage"]

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date must be on or after the start date."})

    @property
    def is_completed(self):
        return self.end_date is not None and self.end_date < timezone.localdate()

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        context["project_sections"] = self.get_children().live().specific()
        return context


class SciencePage(RoutablePageMixin, BaseContentPage):
    show_in_menus_default = True
    parent_page_types = ["home.HomePage"]
    subpage_types = ["home.ContentPage"]

    # These views reuse this page's editable sections and shared snippet collections.
    collection_types = {
        "publications": ("publications", None),
        "finished_projects": ("project_list", "finished"),
    }

    def research_topics(self):
        return ContentPage.objects.child_of(self).filter(locale_id=self.locale_id).live().public().order_by("path")

    @classmethod
    def topics_for_locale(cls, locale_id):
        branches = cls.objects.filter(locale_id=locale_id).live().public()
        topics = ContentPage.objects.filter(locale_id=locale_id).live().public().order_by("path")
        query = Q()
        for science in branches:
            query |= topics.child_of_q(science)
        return topics.filter(query) if query else topics.none()

    def topic_url(self, topic, *, request=None):
        url = self.get_url(request=request)
        if not url:
            return ""
        query = request.GET.copy() if request is not None else QueryDict(mutable=True)
        query["topic"] = topic.slug
        return f"{url}?{query.urlencode()}#section-{topic.pk}"

    def translated_topic_urls(self, topics):
        source_anchors = {topic.translation_key: f"section-{topic.pk}" for topic in topics}
        if not source_anchors:
            return {}
        urls = {}
        for research in self.get_translations().type(SciencePage).live().public().specific():
            language = research.locale.language_code
            for topic in research.research_topics().filter(translation_key__in=source_anchors):
                url = research.topic_url(topic)
                if url:
                    urls.setdefault(source_anchors[topic.translation_key], {})[language] = url
        return urls

    def finished_research_projects(self):
        index = ProjectsIndexPage.objects.sibling_of(self).filter(locale=self.locale).live().public().first()
        if not index:
            return ProjectPage.objects.none()
        return ProjectPage.objects.child_of(index).live().public().filter(
            end_date__lt=timezone.localdate(),
        ).order_by("-end_date", "path")

    def collection_sections(self, *, base_url=None):
        sections = list(self.sections)
        if not sections:
            from home.editorial import defaults_for_page
            sections = list(defaults_for_page(self))
        result = []
        for section in sections:
            for name, (kind, status) in self.collection_types.items():
                if (section.block_type == kind and section.value.get("is_visible")
                        and (status is None or section.value.get("status") == status)):
                    if name == "finished_projects" and not self.finished_research_projects().exists():
                        continue
                    if base_url is None:
                        base_url = self.url or ""
                    result.append({"name": name, "section": section,
                                   "url": base_url + self.reverse_subpage(name)})
                    break
        return result

    def collection_url(self, name):
        return next((item["url"] for item in self.collection_sections() if item["name"] == name), "")

    def indexable_paths(self, request):
        paths = super().indexable_paths(request)
        if url := paths.get(None):
            paths.update((item["name"], item["url"]) for item in self.collection_sections(base_url=url))
        return paths

    def get_context(self, request, *args, research_collection_name=None, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        context["research_collections"] = self.collection_sections()
        context["research_overview_sections"] = [
            section for section in self.sections
            if section.block_type not in {"child_sections", "collaborations", "project_list", "publications"}
            and section.value.get("anchor") != "collaborate"
        ]
        if research_collection_name:
            from home.templatetags.ui_tags import ui
            item = next((item for item in context["research_collections"] if item["name"] == research_collection_name), None)
            if item is None:
                raise Http404
            context.update(research_collection_name=research_collection_name, collection_section=item["section"],
                           collection_title=item["section"].value.get("title") or ui(Context(context), research_collection_name))
            if research_collection_name == "publications":
                context["publications"] = context["publications"].newest_first()
            if research_collection_name == "finished_projects":
                context["finished_projects"] = self.finished_research_projects()
        else:
            topics = list(context["research_areas"].prefetch_related(
                Prefetch("related_publications", queryset=context["publications"], to_attr="topic_publications"),
            ))
            topic_slug = request.GET.get("topic")
            expanded = next((topic for topic in topics if topic.slug == topic_slug), None)
            translation_urls = self.translated_topic_urls(topics)
            context.update(
                research_areas=topics,
                expanded_topic_slug=topic_slug,
                research_topic_translation_urls=translation_urls,
                expanded_research_topic_urls=translation_urls.get(f"section-{expanded.pk}", {}) if expanded else {},
            )
        return context

    def serve_collection(self, request, name):
        return self.render(request, research_collection_name=name, template="home/research_collection_page.html")

    @path("publications/", name="publications")
    def publications_page(self, request):
        return self.serve_collection(request, "publications")

    @path("finished-projects/", name="finished_projects")
    def finished_projects_page(self, request):
        return self.serve_collection(request, "finished_projects")


class PublicationQuerySet(models.QuerySet):
    def newest_first(self):
        return self.order_by("-year", models.F("published_on").desc(nulls_last=True), "title", "pk")


@register_snippet
class Publication(TranslatableMixin, ClusterableModel):
    base_form_class = PublicationAdminForm
    objects = PublicationQuerySet.as_manager()
    title = models.CharField(max_length=500)
    authors = models.TextField(help_text="List authors in the desired display order.")
    year = models.PositiveSmallIntegerField(validators=[MinValueValidator(1000), MaxValueValidator(9999)], help_text="Four-digit publication year. A future year is allowed for forthcoming work.")
    published_on = models.DateField(
        blank=True, null=True, verbose_name="First published on",
        help_text="Optional. Enter the first publication date to order articles with the same citation year in the bibliography.",
    )
    publication_type = models.CharField(max_length=120, blank=True)
    journal_or_publisher = models.CharField(max_length=255, blank=True)
    journal_details = models.CharField(
        max_length=120, blank=True, verbose_name="Volume, issue and pages",
        help_text="Optional citation details shown with this publication under linked research topics.",
    )
    doi_or_url = models.URLField(blank=True)
    research_summary = models.TextField(
        blank=True, help_text="A short summary in this publication entry’s language, shown under linked research topics.",
    )
    research_topics = ParentalManyToManyField(
        ContentPage, blank=True, related_name="related_publications",
        help_text="Select the research topics where this publication belongs. These selections are only visible in the editor.",
    )

    panels = [
        HelpPanel(template="home/admin/shared_content_notice.html"),
        FieldPanel("title"),
        FieldPanel("authors"),
        MultiFieldPanel([FieldPanel("year"), FieldPanel("published_on"), FieldPanel("publication_type")], heading="Details"),
        FieldPanel("journal_or_publisher"),
        FieldPanel("journal_details"),
        FieldPanel("doi_or_url"),
        MultiFieldPanel([FieldPanel("research_topics"), FieldPanel("research_summary")], heading="Related research"),
    ]

    def copy_for_translation(self, locale, exclude_fields=None):
        translated = super().copy_for_translation(locale, exclude_fields=exclude_fields)
        if "research_topics" not in (exclude_fields or []):
            topic_keys = self.research_topics.values_list("translation_key", flat=True)
            translated.research_topics.set(
                SciencePage.topics_for_locale(locale.pk).filter(translation_key__in=topic_keys),
            )
        return translated

    class Meta(TranslatableMixin.Meta):
        verbose_name = "publication"
        verbose_name_plural = "publications"
        ordering = ["-year", "title"]

    def __str__(self):
        return self.title


class Collaboration(TranslatableMixin, ClusterableModel):
    """Previously published editorial records retained for historical snapshots."""

    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    website = models.URLField(blank=True)
    logo = models.ForeignKey(
        "wagtailimages.Image", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    sort_order = models.PositiveIntegerField(default=0)

    panels = [
        HelpPanel(template="home/admin/shared_content_notice.html"),
        FieldPanel("name"),
        FieldPanel("description"),
        FieldPanel("website"),
        FieldPanel("logo"),
        FieldPanel("sort_order"),
    ]

    class Meta(TranslatableMixin.Meta):
        verbose_name = "collaboration"
        verbose_name_plural = "collaborations"
        ordering = ["sort_order", "name"]

    def __str__(self):
        return self.name


@register_snippet
class InterfaceText(TranslatableMixin, ClusterableModel):
    key = models.CharField(
        max_length=100, choices=list(UI_LABELS["en"].items()), verbose_name="Interface label to translate",
        help_text="Choose the built-in label to override in this language. Select the same label for each translation.",
    )
    text = models.CharField(max_length=500, verbose_name="Translated label", help_text="Plain text shown instead of the built-in label in this language.")

    panels = [HelpPanel(template="home/admin/shared_content_notice.html"), FieldPanel("key"), FieldPanel("text")]

    class Meta(TranslatableMixin.Meta):
        verbose_name = "interface text"
        verbose_name_plural = "interface texts"
        ordering = ["key"]
        constraints = [models.UniqueConstraint(fields=["locale", "key"], name="home_interface_text_locale_key")]

    def __str__(self):
        return f"{self.key}: {self.text}"


@register_setting
class ContactSettings(BaseSiteSetting):
    site_name = models.CharField(max_length=160, default="BIG Lab", verbose_name="Site / footer brand name")
    tagline = models.CharField(max_length=255, blank=True, help_text="Optional footer tagline. Leave blank to use the translated interface label.")
    copyright_text = models.CharField(max_length=255, blank=True, help_text="Optional custom copyright line.")
    logo = models.ForeignKey(
        "wagtailimages.Image", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        help_text="Shared logo for the website header, footer, browser icon and CMS. Change it here once to update every location. Leave blank to use the default BIG Lab logo.",
    )
    show_social_links = models.BooleanField(
        default=True, verbose_name="Show institute social links",
        help_text="Use verified INPSY institute accounts below, not invented BIG Lab accounts. Turn off to hide all social links.",
    )
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=50, blank=True)
    address = models.TextField(blank=True)
    linkedin_url = models.URLField(blank=True)
    instagram_url = models.URLField(blank=True)
    facebook_url = models.URLField(blank=True)

    @property
    def social_links(self):
        if not self.show_social_links:
            return []
        accounts = [("LinkedIn", self.linkedin_url), ("Instagram", self.instagram_url), ("Facebook", self.facebook_url)]
        return [(name, url) for name, url in accounts if url]

    panels = [
        MultiFieldPanel(
            [FieldPanel("site_name"), FieldPanel("tagline"), FieldPanel("copyright_text"), FieldPanel("logo")],
            heading="Site and footer brand",
        ),
        MultiFieldPanel([FieldPanel("email"), FieldPanel("phone"), FieldPanel("address")], heading="Verified contact details"),
        MultiFieldPanel(
            [FieldPanel("show_social_links"), FieldPanel("linkedin_url"), FieldPanel("instagram_url"), FieldPanel("facebook_url")],
            heading="INPSY institute social media",
        ),
    ]


HEX_COLOR_VALIDATOR = RegexValidator(
    regex=r"\A#[0-9a-fA-F]{6}\Z",
    message="Enter a six-digit hexadecimal color, for example #0b141e.",
    code="invalid_hex_color",
)


@register_setting
class HomepageDesignSettings(BaseSiteSetting):
    """One public site palette shared by all pages and languages."""

    background = models.CharField(
        max_length=7, default="#0b141e", validators=[HEX_COLOR_VALIDATOR],
        verbose_name="Background",
        help_text="Background on all public pages. Use #RRGGBB.",
    )
    foreground = models.CharField(
        max_length=7, default="#eeeae0", validators=[HEX_COLOR_VALIDATOR],
        verbose_name="Foreground",
        help_text="Primary text on all public pages. Use #RRGGBB.",
    )
    accent = models.CharField(
        max_length=7, default="#dac99c", validators=[HEX_COLOR_VALIDATOR],
        verbose_name="Accent",
        help_text="Actions and highlighted network connections. Use #RRGGBB.",
    )
    muted = models.CharField(
        max_length=7, default="#a6b4bd", validators=[HEX_COLOR_VALIDATOR],
        verbose_name="Muted text",
        help_text="Supporting text on all public pages. Use #RRGGBB.",
    )
    network_secondary = models.CharField(
        max_length=7, default="#7f9d98", validators=[HEX_COLOR_VALIDATOR],
        verbose_name="Secondary network color",
        help_text="Secondary network strands and editorial accents. Use #RRGGBB.",
    )

    panels = [
        MultiFieldPanel(
            [
                FieldPanel("background", widget=forms.ColorInput()),
                FieldPanel("foreground", widget=forms.ColorInput()),
                FieldPanel("muted", widget=forms.ColorInput()),
            ],
            heading="Site surfaces and text",
            help_text="These colors apply to every public page in all languages.",
        ),
        MultiFieldPanel(
            [
                FieldPanel("accent", widget=forms.ColorInput()),
                FieldPanel("network_secondary", widget=forms.ColorInput()),
            ],
            heading="Network connections and accents",
            help_text="Choose colors with readable contrast against the site background.",
        ),
    ]

    class Meta:
        verbose_name = "site colors"

    def clean(self):
        super().clean()
        errors = {}
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", self.background or ""):
            return
        for field, minimum in (("foreground", 4.5), ("muted", 4.5), ("accent", 3)):
            color = getattr(self, field)
            if re.fullmatch(r"#[0-9a-fA-F]{6}", color or ""):
                ratio = contrast_ratio(color, self.background)
                if ratio < minimum:
                    errors[field] = f"Contrast against the background is {ratio:.1f}:1. Choose colors with at least {minimum}:1 contrast."
        if errors:
            raise ValidationError(errors)
