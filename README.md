# BIG Lab website

Wagtail CMS website for BIG Lab. Runtime content is stored in SQLite and Wagtail's media directory;
neither belongs in Git.

The repository includes the responsive frontend, editable page and homepage-section models,
source-attributed photos from the previous BIG Lab site, and a repeatable initial-content seeder.

## Local development

```bash
uv run python manage.py migrate
uv run python manage.py seed_biglab
uv run python manage.py createsuperuser
uv run python manage.py runserver
```

The committed baseline includes the complete English/Czech content from the supplied
12 November 2026 `CONTENT.docx`: eight team profiles with emails, six dated news items,
PARTA audience pages and its editable 2026–2029 timeline. The current timeline period
is determined by its milestone dates. Results and completed-project sections are hidden.
The supplied logo is shared by the public website and CMS through Contact settings.

Validate the baseline without changing data with `uv run python manage.py seed_biglab --check`.
Reapply it with `uv run python manage.py seed_biglab`; restore the full baseline and remove
added test content with `uv run python manage.py seed_biglab --reset`. Original supplied
materials are retained in `home/seed_assets/supplied/`. See [content update](docs/content-update.md).

The public entry point `/` opens the Czech homepage at `/cs/` when published.
The English homepage is at `/en/`. Existing internal page URLs and `/admin/` keep their paths.

The homepage opens with the full-width animated network. All public pages share the dark palette
from **Settings → Site colors**. Its default background is `#0b141e`.

**About** opens at `/about/` and `/cs/about/`. Edit its sections on the root page in Wagtail.
The interactive globe sits alongside the introduction and links to published research topics.
An explicit **Research network** block sets its position in the section order.

**Contact** opens at `/contact/` and `/cs/contact/`. Each translation is a regular Wagtail
page in the main menu. Its Contact details block controls the displayed fields. Email, phone,
address and social links come from **Settings → Contact settings**. The map and directions
use the same address.

The Wagtail **Promote → Show in menus** option controls the generated header navigation. Top-level
pages appear as primary links; marked child pages appear in accessible nested menus under their
nearest marked parent. A child can only be reached through the menu when its parent is also marked.

## SQLite concurrency

SQLite remains the project database. It is configured in WAL mode with a 20-second busy timeout and
immediate write transactions so Wagtail page saves, live preview, and editing-session updates wait for
one another instead of intermittently raising `database is locked`. Run only one application server
against this file and avoid running migrations or the content seeder while an editor is publishing.

## Editorial structure

- The root page is **About BIG Lab**.
- Add **Science**, **Team**, **News**, **Projects**, or a featured project such as **Parta** beneath it.
- Add people beneath Team, news items beneath News, and projects beneath Projects.
- Research topics expand inline on Research. The homepage globe opens the corresponding topic.
  Project subsections can appear inline on their owning project page.

Every editable page has text, image, video, document, button, and prepared-simulation blocks.
Publications are snippets. Set their related topics and localized description in the publication
editor. Contact details are under **Settings → Contact settings**.
The root’s **About / financing information** field describes the two funded projects documented by
Masaryk University; keep claims source-backed and do not add unconfirmed grants or contact details.

The homepage and content pages have a **Page section builder** in the page editor.
**A nonempty section builder replaces the default content layout and automatic lists; it does not
append to them.** Header introductions remain visible, and existing main content stays stored.
Clear the builder to return to the default layout. Hidden sections remain saved.
On the homepage, the research globe accompanies the lab introduction below the opening. It moves
below the text on phones. Financing blocks on other pages can reuse the saved funding text from the root page.

To put text **below the people list**, add blocks to
**Content below the automatic list / sections**, or add a **People** section followed by
**About / editorial text** in the builder.

The homepage and People directories include every published member of their local
team. Selected profiles set the first positions, followed by the rest in page-tree
order; duplicates and drafts are omitted. Preview limits on other content pages
continue to apply.
Do not put that text in the header introduction, which appears above the list.

To add a page without code, open **Pages**, select its parent, choose **Add child page**
and the appropriate page type (use **Content page** for a general page). Fill in the title,
introduction and section builder. Under **Promote**, enable **Show in menus** if needed;
marked children appear under their marked parent. Preview both desktop and mobile, then
publish. Use **Translate** for its other-language copy; drafts stay out of public lists.
Update the lab introduction on the root page, financing in **About / financing information**
(or an explicit Financing block), topics under **Research**, and news under **News**.
Shared contact details and the logo stay in **Settings ? Contact settings**; interface labels
are editable in **Snippets ? Interface texts**. No deployment is required for CMS content changes.

Editors can **Save draft**, **Preview**, then **Publish** directly; no approval workflow is required.
Saving a draft alone does not change the public site. To remove content temporarily, unpublish it
instead of deleting it. Keep originals and revisions until a backup has been verified.

In the section builder, editors can add,
duplicate, remove, hide, and drag sections into a new order. Available sections include editorial
text, text with image, research areas, people, featured project, updates, selected pages, gallery,
image comparison, slider, call to action, video, and a trusted animation/simulation embed.
Full automatic collections are available for people, research, news, projects, publications,
and inline child sections, alongside financing and contact sections. Galleries
may open images in a keyboard-accessible full-screen lightbox. Every section can use a reusable
Wagtail image as its background with a controlled overlay and focal position. The hero remains a stable branded
area with dedicated title, summary, layout (constellation, image, or text-only), and image controls.

Enter each person's name and role for the directory. Add academic titles to their biography.
The optional **Profile summary** appears on their profile. Profiles remain visible even without a portrait.
Each person page also provides controlled portrait display options: show/hide, small/standard/large,
portrait/square/original ratio, and crop-to-fill/show-whole-image. Images are uploaded once; Wagtail
generates the required renditions for every context.

Data-driven homepage sections support curation without losing automatic updates:

- **People:** choose and drag profiles into order. The homepage and People directories append all remaining
  published team members. On other pages, the selection and maximum count control the preview.
- **Research network:** labels and links follow the published topics and their order under Research.
- **Updates:** optionally choose and order news and projects independently,
  customize their headings and limits, or leave each list empty to show the newest records automatically.

Featured projects, selected-page links, galleries, sliders, and all image lists already use explicit
chooser fields and drag ordering, so editors do not need template changes for those sections.

The `seed_biglab` command synchronizes the committed development snapshot in `home/seed_content/`.
It copies page text (including the hero), sections and their order, both languages, original images,
documents, publications, collaborations, interface labels, contacts and site colors. Page/image
IDs are remapped for the destination database. Menu visibility and published/draft states match
development, so a draft Parta child does not appear in production navigation. Unrelated destination
records are retained. Accounts, passwords, permissions, revision history and runtime credentials are
not exported; the destination hostname/port are preserved.

After changing development content, refresh the snapshot, commit it and push:

The snapshot files become public when committed to this public repository, including draft content;
include only material intended for that distribution.

```bash
uv run python manage.py export_biglab_content
# Commit home/seed_content/ together with the relevant source changes, then push.
```

An explicit `python manage.py seed_biglab` replaces the snapshot-managed content with the exported
development version, including restoring blank fields and matching publication states. Automatic
seeding is disabled by default (`SEED_INITIAL_CONTENT=0` in the Docker image). Only an explicit
`SEED_INITIAL_CONTENT=1` enables `seed_biglab --if-changed` at container startup: it applies each new snapshot once, storing its checksum on the
persistent media volume, and preserves later CMS edits across restarts of the same snapshot. To
deliberately reapply it, run the command without `--if-changed`. `--bundle-dir` can select an exported
snapshot; `export_biglab_content --output-dir` can create one outside the default directory.

For manual CMS testing, return all editorial content to that snapshot with:

```bash
python manage.py seed_biglab --reset
```

This resets pages and subpages, drafts, sections, publications, collaborations, interface labels,
images, documents and site design/contact settings. Added test content is removed. Accounts, the
default site's hostname/port and root editor permissions are preserved. The command requires a
single-site installation and cannot be combined with `--if-changed` or `--bootstrap`.
The baseline is the committed `home/seed_content/` snapshot; keep it unchanged while testing.
Run `export_biglab_content` only when intentionally replacing that baseline with new approved content.

When handing the site over to editors, set `SEED_INITIAL_CONTENT=0` in Railway's service variables
and apply the deployment. The container then only migrates the database and starts the server;
content changes in the CMS persist across deployments. Startup never uses `--reset`.

The legacy source initializer remains available as `seed_biglab --bootstrap`; it preserves existing
editor records and is intended only for initial source scaffolding, not development synchronization.
Parta's unfilled audience, timeline, results and contact pages remain editable drafts until real
materials are available. Source image provenance is in `home/seed_assets/`; renditions are generated
on the destination and remain in `media/`.

### Repairing an existing legacy installation

The legacy `--bootstrap` initializer intentionally does not repair already-published scaffolding. For installations
created with the old defaults, first pause editorial work and create and verify a **database + media
backup** using the procedure below. Then inspect the read-only repair report:

```bash
uv run python manage.py upgrade_biglab_content
# Equivalent explicit report-only mode:
uv run python manage.py upgrade_biglab_content --dry-run
# Only after the backup has been verified and the report reviewed:
uv run python manage.py upgrade_biglab_content --apply
```

For Docker, use `docker compose exec app python manage.py upgrade_biglab_content` and add `--apply`
only after taking the maintenance-window backup. The report contains action counts, not personal
information. Default and `--dry-run` modes write nothing. `--apply` publishes recognized repairs
directly, without approval, and is idempotent.

Repairs are deliberately narrow:

- Fill the root mission and first About block only when its known default hero and section headings
  match, its mission fields are blank, and revision history contains no earlier mission content.
  Preserve the page title, section IDs, other sections and editor settings.
- Add the verified funding explanation only on a recognized blank root or a recognized source-backed
  Czech mission, with no existing funding content and no financing-field revision marker. A marker
  is respected even when empty; previously populated or intentionally cleared funding is not restored.
- Unpublish only the six recognized Parta child placeholders whose introductions exactly match the
  old English/Czech holding text and whose body, sections and supporting content are empty. Keep
  the pages, fields and revisions editable; do not delete them or invent contact details.
- Translate Czech homepage section headings and buttons only when they exactly match the old English
  defaults. Translate About paragraphs and root mission content only when they exactly match the
  supplied English source; preserve custom headings, text, settings, order and block IDs. The
  language-neutral `PARTA / BIG LAB` label stays unchanged.
- Repair a recognized legacy Czech featured-Parta chooser pointing at the English holding page only
  when its corresponding live Czech translation exists and has no draft. Do not replace custom
  selections. This prevents an English project introduction from being displayed on the Czech home.
- Translate the Czech Parta introduction only when it exactly matches the old English seed intro,
  and its holding body only when the complete heading/text pair matches the historical seed.
  These fields are checked independently; custom project copy is not replaced.
- Replace another Czech project's body only if its single text block exactly equals the historical
  English seed body. Translate only the known international collaboration snippets with the exact
  old English description; preserve custom descriptions.

Draft/unpublished pages, aliases and pages with unpublished changes are skipped. Custom text and
custom blank sections are not filled. If the report skips something, review it in the CMS rather
than relaxing these guards. Preview both languages after applying and retain the backup.

## Languages

English and Czech locales are created initially. Administrators can add any Django-supported
language under **Settings → Locales**. Page-tree synchronization creates linked language copies
(aliases). Publishing the original also updates and publishes these copies with the original text;
this behaviour is intentional. The editor displays a notice about this before publishing.
For an independent translation, open **Status → Switch locales**, select the language and choose
**Convert this alias into an ordinary page**, then edit and publish it. Existing independent
translations are edited separately. The language switcher lists published language versions,
including aliases; a published alias is not proof that its content has been translated.

The **Editors** group can create, edit and publish pages, manage images/documents, publications,
interface texts, translations, contacts and the site palette. It cannot manage
users or groups. Migration `0018_editor_content_permissions` adds these content permissions to
the existing group without changing membership or removing other permissions.

**Save** on publications and interface texts applies immediately to every
page that displays that record in its language. These shared records have no draft workflow;
their editor displays this explicitly.

Small interface labels are editable through the **Interface texts** snippet (`InterfaceText`): select
the locale and use the same key in every language (for example `people` or `skip_content`). Missing
overrides use built-in labels. Page titles, section headings and body text are edited on the page,
not in the interface-text snippet.

**Česky:** Obsah upravujte v **Stránky**. Neprázdný sestavovač sekcí nahrazuje výchozí rozložení,
původní text nemaže. Text pod týmem vložte do **Content after the lists**, nebo za sekci **People**
přidejte textovou sekci. **Save draft** změny pouze uloží; **Publish** je zveřejní bez schvalování.
Překládat lze jen vybrané stránky. Popisky rozhraní upravujte ve snippetu **Interface texts**.
Sekce Party zveřejněte až po doplnění potvrzených materiálů.

### Moving Parta later without losing content

Use Wagtail’s **Move** action on the existing Parta page to place it beneath Projects; do not delete
and recreate it. Children and revisions move with it, and the homepage stays the site root. Review
both locales and move the corresponding translated page as necessary. A move changes the URL from
`/parta/` to `/projects/parta/`: verify Wagtail’s generated redirects in **Settings → Redirects**, add
any missing old paths, test child URLs and update external links. Homepage page-chooser links use
page IDs and continue to point at the moved page. Do not rerun the initial seeder after restructuring
the page tree: it identifies prepared records by their original location and slug.

## Production

The public Railway deployment uses `https://www.biglab.cz`.
Generate the runtime application secret locally.
Django does not load environment files itself; pass variables through the hosting platform or Docker.
Never commit runtime credentials or pass them to `docker build`. `config.settings.build` imports only
base settings and uses a public build-only constant for `collectstatic`; runtime uses production
settings and requires its own real secret. Both use compressed WhiteNoise static storage.
The production settings require `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, and
`WAGTAILADMIN_BASE_URL` and enable HTTPS redirects, secure cookies, HSTS, and compressed
WhiteNoise delivery for versioned CSS/JavaScript.

To enable newsletter sign-ups and delivery, set the SMTP variables listed in
`.env.example`. Email links use the public hostname and port in Wagtail's
**Settings → Sites**. The Docker entrypoint starts the newsletter worker with Gunicorn.
For local development, run `python manage.py send_newsletter --watch` alongside
`runserver` to print emails (including confirmation links) to the console.

SQLite and media must live on persistent storage. Mount one writable directory at `/data` and use:

```env
SQLITE_PATH=/data/db.sqlite3
MEDIA_ROOT=/data/media
```

The Docker image defaults to `SEED_INITIAL_CONTENT=0`: startup runs migrations and Gunicorn,
preserving CMS content across deployments. Import content manually with `python manage.py seed_biglab`.
Only set `SEED_INITIAL_CONTENT=1` when intentionally enabling automatic imports of changed snapshots;
that mode can overwrite CMS edits when a new snapshot is deployed.
Only one application process should write to the SQLite database; scale vertically rather than by
running multiple containers against the same file. On Railway, the application serves registered
raster Wagtail renditions at `/media/images/`; documents, originals and arbitrary uploads are not
exposed by this endpoint. This is separate from WhiteNoise static-file delivery. Set
`SERVE_PUBLIC_IMAGE_RENDITIONS=0` when a dedicated proxy serves these images instead.

### Railway

Deploy the repository's `main` branch with the Dockerfile and attach a volume at `/data`.
Set the required production variables above for the public hostname and HTTPS URL.
Railway supplies `PORT`; the entrypoint binds Gunicorn to it. At startup the entrypoint makes the
mounted directory writable, then switches to the `wagtail` user before migrations, optional
seeding and serving requests. Image builds use the isolated build settings and need no runtime secret.

### Google Search Console and Analytics

1. In Wagtail **Settings → Sites**, use the public hostname `www.biglab.cz` and port `443` for the
   default BIG Lab site. Production uses this record for canonical URLs, language alternates, and
   the sitemap. The Railway hostname redirects public pages to the configured site hostname.
   Configure the `biglab.cz` forwarding service to redirect to `https://www.biglab.cz` with the
   original path and query string.
2. In Search Console, open the **URL-prefix** property for `https://www.biglab.cz/` and use the
   **HTML tag** verification method. The site's public homepage renders the verification tag.
   Click **Verify** after deploying the tag.
3. After deploying, check that `https://www.biglab.cz/robots.txt` and
   `https://www.biglab.cz/sitemap.xml` return HTTP 200. Submit the full sitemap URL in Search Console
   and use URL Inspection for `/cs/`, `/en/`, and a few key pages. Review the Pages report as Google
   processes the sitemap. For snippets, use each page's **Promote → Search description**. The site
   can reuse its published introduction when this field is empty.
4. In GA4, use the existing institutional property or create one with a web stream for
   `https://www.biglab.cz`. Set `GOOGLE_ANALYTICS_MEASUREMENT_ID` to its `G-…` Measurement ID.
   The consent controls link to the site's bilingual analytics notice. Set
   `GOOGLE_ANALYTICS_PRIVACY_URL` if the institution publishes a separate HTTPS notice for this site.
   Verify a visit in Realtime after accepting analytics, and check that declining in a fresh session
   leaves the Google tag unloaded.
5. To see search performance in Analytics, open **GA4 Admin → Search Console Links** and select
   the verified property and the website's web stream. Linking requires a verified Search Console
   owner who also has GA4 Editor access.

### Sentry monitoring and email alerts

Set `SENTRY_DSN` to the Client Keys (DSN) value for the Sentry project. With an empty
DSN, monitoring stays disabled. Development and production share
`config/observability.py`; image builds never initialize the SDK.

The SDK captures Django exceptions, error logs, structured logs and request traces.
Trace sampling defaults to all requests locally (`1.0`) and 10% in production (`0.1`);
`SENTRY_TRACES_SAMPLE_RATE` can override it. `SENTRY_ENVIRONMENT` defaults to
`development` or `production`. Releases use `SENTRY_RELEASE`, Railway's
`RAILWAY_GIT_COMMIT_SHA`, or the SDK's Git detection. CMS request bodies and local
variables are excluded, and automatic user identity collection stays disabled.

For Railway, add `SENTRY_DSN`, `SENTRY_ENVIRONMENT=production` and
`SENTRY_TRACES_SAMPLE_RATE=0.1` to the existing service, then deploy the code.
Sentry sends alert emails using its own settings. The application's SMTP configuration
sends newsletters and password-reset messages. In Sentry, use an enabled alert connected to this project's
issue stream, with triggers for new and regressed errors and an email action for
the intended user. Alert recipients and notification frequency belong in Sentry.

To opt into local monitoring with a private environment file:

```powershell
uv run --env-file .env.sentry.local python manage.py runserver
```

Keep that file ignored. Do not add Sentry login credentials or API tokens to Django
settings, environment examples or deployment images.

### Example: Docker Compose with Caddy HTTPS

The repository’s `compose.yaml` runs one Gunicorn worker with two threads, persistent SQLite/media,
and Caddy on ports 80/443. The application port is not published. Only Caddy may supply trusted
forwarded HTTPS headers. Caddy automatically requests/renews certificates once DNS points to the
server and ports 80/443 are reachable. Do not run multiple app replicas against SQLite.
Caddy serves `/media/images/` from the read-only shared volume (originals and Wagtail renditions).
Documents remain behind Wagtail’s document-serving URLs/access checks, not an unrestricted media
file server; arbitrary uploaded files must not become executable public HTML.

Example Linux host installation (paths below are examples, not commands already run):

1. Place the checkout in `/srv/biglab`. Install Docker Engine and the Compose plugin.
2. Point the domain’s A/AAAA records at the host; allow ports 80 and 443.
3. Create a private `/etc/biglab-runtime.env` containing `DJANGO_SECRET_KEY=<locally generated random secret>`
   and `SEED_INITIAL_CONTENT=0`. Set it to owner-only permissions. Generate a secret with
   `python -c "import secrets; print(secrets.token_urlsafe(64))"` and store it securely.
4. Create `/etc/biglab-deploy.env` with `DOMAIN=your-registered-hostname` (no scheme or path).
   For an interactive shell set `export DOMAIN=your-registered-hostname` as well. Compose refuses
   to start without it; no real hostname is hardcoded.
5. Create `/srv/biglab/backups`, writable by the image’s `wagtail` user. Determine its numeric ID with
   `docker compose run --rm --no-deps app id`, then set ownership accordingly; do not use mode 777.
6. Run `docker compose build`, then `docker compose up -d`. Startup performs migrations. On an
   existing installation, take a backup and stop editors before this step. For a genuinely new
   installation only, run `docker compose exec app python manage.py seed_biglab` once.
7. Run `docker compose exec app python manage.py createsuperuser`. In **Settings → Sites**, set
   hostname to the real domain, port 443 and root to BIG Lab; do not create a replacement root page.
8. Run `docker compose exec app python manage.py check --deploy`. Verify HTTPS, admin login,
   CSRF-protected publishing, English/Czech URLs, uploaded images, document links and redirects.

Keep `/etc/biglab-runtime.env` outside the checkout and Docker build context, with owner-only
permissions. Never copy it into the repository or image. Keep backups outside the checkout as well.

## Backups

The command uses SQLite’s online backup API for a consistent database snapshot. Media is copied
separately: for a consistent **database + media** archive, pause publishing/uploads and stop the app
while running it in a one-off container. For local development with no active editors:

```bash
uv run python manage.py backup_site --output-dir /path/to/backups
```

For the Compose deployment:

```bash
docker compose stop app
docker compose run --rm --no-deps app python manage.py backup_site --output-dir /backups
docker compose start app
```

Always restart the app even if the backup fails. Archives contain `db.sqlite3`, `media/` (when media
exists) and `manifest.json`. Treat the database archive as sensitive: it contains CMS account data.

For Linux/systemd automation, copy `deploy/biglab-backup.service` and `deploy/biglab-backup.timer`
to `/etc/systemd/system/`, run `systemctl daemon-reload`, then
`systemctl enable --now biglab-backup.timer`. These examples assume `/srv/biglab`, Docker at
`/usr/bin/docker`, and `DOMAIN` in `/etc/biglab-deploy.env`; adapt them to the host. The service pauses
the app, writes to the host backup directory and restarts it even on failure. Monitor with
`systemctl status biglab-backup.service` and `journalctl -u biglab-backup.service`. Backups introduce
a short overnight maintenance window.

**Offsite step (not automated):** copy each successful archive to independent storage, for example
an encrypted backup bucket or another machine using `scp`. Keep multiple dated copies; verify their
checksums after transfer. The same server, Docker volume or attached disk is not an offsite backup.
Set a retention policy only after confirming a restore; keep an offsite copy before deleting old files.

### Restore and verify

1. Test in an isolated staging installation first, using the same application version as the archive.
   Inspect `tar -tzf /path/to/biglab-backup-YYYYMMDDTHHMMSSZ.tar.gz` and `manifest.json`. Extract only
   trusted archives into an empty directory, not over a running installation.
2. Stop the app (`docker compose stop app`) and take a safety backup of the current installation.
   Never use `docker compose down -v`, which destroys persistent volumes.
3. Restore `db.sqlite3` and the entire `media/` directory into the mounted `/data` volume using an
   administrator-controlled restore container or hosting storage tools. Replace the old media
   directory rather than merging it. With all writers stopped, remove old `db.sqlite3-wal` and
   `db.sqlite3-shm` sidecars before replacing the database; never delete sidecars on a live database.
   Restore ownership/read-write access for the container’s `wagtail` user. Do not restore over Caddy’s
   certificate data. Restored archives need no `seed_biglab` run.
4. Before starting the app, use `sqlite3 /path/to/restored/db.sqlite3 'PRAGMA integrity_check;'` on the
   restored file; require `ok`. Compare media file counts with the manifest and spot-check originals
   and documents. Keep the untouched source archive until verification succeeds.
5. Start the app (`docker compose start app`). Check login, page revisions, draft/live state, both
   languages, image renditions, PDF downloads and Parta links. If deploying a newer code version,
   run migrations only after the original-version restore is verified. Record the restore date and
   result, and repeat this exercise periodically.

## Shared logo

Change **Settings → Contact settings → Logo** once to update the website
header, footer, browser icon, admin sidebar, login screens and editor userbar in
both languages. The supplied BIG Lab image is also the default when this field
is empty. Upload replacements through the existing Wagtail image chooser.

## Supplied content

The approved Czech and English content from `CONTENT.docx`, including PARTA audience
pages, timeline and team contacts, is in the reusable snapshot. See
[content-update.md](docs/content-update.md) for import and verification details.
Results and finished projects remain hidden as instructed in the document.

## Verification

Internal pages share tree-based breadcrumbs in both languages and published-sibling navigation.
Science/project child sections use a sticky desktop contents rail with compact illustrations and
native anchor links; the mobile layout stacks. These defaults also apply to the child-sections builder.
Team and News omit redundant default section headings while retaining editor-supplied custom titles.
Portrait size, format, fitting, visibility, section order, and content remain editable in Wagtail.

```bash
uv run python manage.py test
uv run python manage.py check
DJANGO_SETTINGS_MODULE=config.settings.production \
DJANGO_SECRET_KEY='replace-with-a-long-random-secret-value' \
DJANGO_ALLOWED_HOSTS='example.org' \
DJANGO_CSRF_TRUSTED_ORIGINS='https://example.org' \
WAGTAILADMIN_BASE_URL='https://example.org' \
uv run python manage.py check --deploy
```
