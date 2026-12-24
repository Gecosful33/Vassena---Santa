"""Nightly orchestration: read every portal, fall back to the last good data, publish.

The two houses are run by different managers, so their portals fail
independently (a changed password, a redesign, an outage). One failure must not
freeze the other house's calendar: the house that could not be read keeps the
data it had in the page currently online, with its original timestamp, and the
page warns about it.
"""

from __future__ import annotations

import traceback
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from zoneinfo import ZoneInfo

from . import lakealert, r2, videos
from .alerts import needing_action, reconcile
from .config import Config, PortalCredentials, PropertyConfig
from .costs import CostSheet, CostsError, parse_workbook, sheets_from_payload
from .crypto import EnvelopeError, build_envelope, derive_key, open_envelope, site_salt
from .errors import PortalError, SyncAborted
from .family import FamilyEntry, FamilyError, ordered
from .familylog import (
    DEFAULT_API,
    FamilyLogError,
    FamilyState,
    GitHubIssues,
    GitHubLog,
    read_family_state,
    token_problem,
)
from .model import (
    DataError,
    MissingProperty,
    PropertySnapshot,
    Snapshot,
    properties_from_payloads,
)
from .photos import FILE_ENDINGS, MAX_SOURCE_BYTES, Photo, PhotoError, photos_from_payload, prepare
from .rules import FILE_ENDING as RULES_ENDING
from .rules import MAX_SOURCE_BYTES as RULES_MAX_BYTES
from .rules import Rules, RulesError, parse_document, rules_from_payload
from .model import PAYLOAD_VERSION
from .site import SiteError, fetch_published_envelope, render_page, write_site
from .status import StatusReport, collect_status

Fetcher = Callable[[PropertyConfig, PortalCredentials, Sequence[int], datetime], PropertySnapshot]


@dataclass
class PreviousPage:
    """What the page currently online holds: the job's only state between runs."""

    properties: dict[str, PropertySnapshot] = field(default_factory=dict)
    entries: list[FamilyEntry] = field(default_factory=list)
    log: dict[str, Any] | None = None
    costs: list[CostSheet] = field(default_factory=list)
    photos: dict[str, Photo] = field(default_factory=dict)
    status: dict[str, Any] | None = None  # the control panel, as last published
    rules: Rules | None = None  # the house rules, as last published
    videos: list[dict[str, str]] = field(default_factory=list)


PreviousLoader = Callable[[], PreviousPage]


@dataclass
class SyncReport:
    fresh: list[str] = field(default_factory=list)
    reused: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    warnings: dict[str, list[str]] = field(default_factory=dict)

    @property
    def degraded(self) -> bool:
        """Something needs a human: the run publishes what it has, then fails."""
        return bool(self.reused or self.missing or self.warnings)


def describe_error(exc: BaseException) -> str:
    """One line that is safe for a public log.

    Only ``PortalError`` messages are written to be public. Any other exception
    might quote scraped content, so it is reduced to its type and the line of
    this package where it surfaced.
    """
    if isinstance(exc, PortalError):
        return f"{type(exc).__name__}: {exc}"
    where = ""
    for frame in reversed(traceback.extract_tb(exc.__traceback__)):
        path = Path(frame.filename)
        if path.parent.name == "casecal":
            where = f" ({path.name}:{frame.lineno})"
            break
    return f"{type(exc).__name__}{where}"


def target_years(config: Config, now: datetime) -> list[int]:
    this_year = now.astimezone(ZoneInfo(config.timezone)).year
    # The years gone by that are still read come first, never earlier than the first year
    # worth reading; the year under way and those ahead are always read.
    earliest = max(this_year - config.years_back, min(config.first_year or this_year - config.years_back, this_year))
    return list(range(earliest, this_year + config.years_ahead + 1))


def collect(
    config: Config,
    credentials: Mapping[str, PortalCredentials],
    *,
    fetch: Fetcher,
    load_previous: PreviousLoader,
    now: datetime,
) -> tuple[Snapshot, SyncReport]:
    report = SyncReport()
    years = target_years(config, now)
    fetched: dict[str, PropertySnapshot] = {}
    for prop in config.properties:
        try:
            snapshot = fetch(prop, credentials[prop.id], years, now)
        except Exception as exc:  # noqa: BLE001 - one portal must not take the other down
            report.errors[prop.id] = describe_error(exc)
            continue
        fetched[prop.id] = snapshot
        report.fresh.append(prop.id)
        if snapshot.warnings:
            report.warnings[prop.id] = list(snapshot.warnings)

    if not fetched:
        raise SyncAborted("nessun portale letto: la pagina online resta invariata")

    previous = load_previous().properties if report.errors else {}
    properties: list[PropertySnapshot | MissingProperty] = []
    for prop in config.properties:
        if prop.id in fetched:
            properties.append(fetched[prop.id])
        elif prop.id in previous:
            stale = previous[prop.id]
            # Name and house rules are configuration: the current ones win over the stored copy.
            stale.label = prop.label
            stale.check_in_time, stale.check_out_time = prop.check_in, prop.check_out
            properties.append(stale)
            report.reused.append(prop.id)
        else:
            properties.append(MissingProperty(id=prop.id, label=prop.label))
            report.missing.append(prop.id)

    snapshot = Snapshot(
        generated_at=now,
        properties=properties,
        title=config.title,
        timezone=config.timezone,
        note=config.note,
    )
    return snapshot, report


def previous_from_site(
    site_url: str | None, *, passphrase: str, legacy_owner_passphrase: str | None = None
) -> PreviousPage:
    """What the page currently online holds, or an empty page if it cannot be read back.

    ``legacy_owner_passphrase`` opens the figures of a page published when they
    had a passphrase of their own; without it such a page still gives its calendar.
    """
    if not site_url:
        return PreviousPage()
    envelope = fetch_published_envelope(site_url)
    if envelope is None:
        return PreviousPage()
    try:
        family, owner = open_envelope(
            envelope, passphrase=passphrase, legacy_owner_passphrase=legacy_owner_passphrase
        )
    except EnvelopeError:
        return PreviousPage()
    if family is None or family.get("demo"):
        return PreviousPage()
    try:
        properties = properties_from_payloads(family, owner)
    except (DataError, KeyError, TypeError, ValueError):
        properties = {}
    entries: list[FamilyEntry] = []
    for raw in family.get("entries") or []:
        try:
            entries.append(FamilyEntry.from_dict(raw))
        except FamilyError:
            continue
    log = family.get("log")
    return PreviousPage(
        properties=properties,
        entries=entries,
        log=log if isinstance(log, dict) else None,
        costs=sheets_from_payload((owner or {}).get("costs")),
        photos=photos_from_payload(family.get("photos")),
        status=family.get("status") if isinstance(family.get("status"), dict) else None,
        rules=rules_from_payload(family.get("rules")),
        videos=family["videos"] if isinstance(family.get("videos"), list) else [],
    )


def family_state(
    config: Config,
    *,
    token: str | None,
    repository: str | None,
    family_passphrase: str,
    old_family_passphrase: str | None,
    load_previous: PreviousLoader,
    api: str = DEFAULT_API,
) -> FamilyState:
    """The family's entries and the settings that let the page edit them.

    Without a token the feature is simply off: the page stays read-only.
    """
    if not token:
        return FamilyState(entries=[], log=None, warnings=[])

    def keep_published() -> FamilyState:
        previous = load_previous()
        return FamilyState(entries=ordered(previous.entries), log=previous.log, warnings=[])

    unsafe = token_problem(token)
    if unsafe:
        # The entries stay visible, but no token is handed to the page: not this one,
        # and not the one the page online may still carry.
        kept = keep_published()
        return FamilyState(entries=kept.entries, log=None, warnings=[unsafe])

    try:
        log = GitHubLog(token, repository or "", api=api)
    except FamilyLogError as exc:
        kept = keep_published()
        kept.warnings.append(f"registro di famiglia non configurato ({exc})")
        return kept
    salt = site_salt(config.site_id)
    return read_family_state(
        log,
        key=derive_key(family_passphrase, salt),
        old_key=derive_key(old_family_passphrase, salt) if old_family_passphrase else None,
        token=token,
        known_houses={prop.id for prop in config.properties},
        fallback=keep_published,
    )


@dataclass
class CostsState:
    """The houses' running costs for the page, and what went wrong reading them."""

    sheets: list[CostSheet]
    warnings: list[str]
    fresh: bool = False  # the owner's workbook was read in this run


def costs_state(
    config: Config,
    *,
    url: str | None,
    key_id: str | None,
    secret: str | None,
    load_previous: PreviousLoader,
    fetch: Callable[[str, str, str], bytes] | None = None,
    listing: Callable[[str, str, str], list[str]] | None = None,
) -> CostsState:
    """The cost sheets of the owner's workbook, fetched from its private bucket.

    ``url`` names the workbook, or just the bucket (or a folder of it) it is
    kept in: then the workbook is the one Excel file found there. It may also
    say no more than which account the bucket is in, when the configuration
    names the bucket.

    Without the three settings there is no profit and loss, and nothing to
    report. With them, a workbook that cannot be fetched or trusted leaves the
    costs already published in place and flags the run: a slip in a spreadsheet
    must neither empty the page nor keep the calendar from being published.
    """
    given = [bool(url), bool(key_id), bool(secret)]
    if not any(given):
        return CostsState([], [])

    def kept(reason: str) -> CostsState:
        return CostsState(
            list(load_previous().costs),
            [f"spese non lette ({reason}): restano quelle già pubblicate"],
        )

    if not all(given):
        return kept("servono tutti e tre i secret COSTS_R2_URL, COSTS_R2_ACCESS_KEY_ID e COSTS_R2_SECRET_ACCESS_KEY")
    try:
        address = r2.canonical(url, config.bucket)
        if not r2.place(address).names_a_file:
            # Excel leaves a "~$..." file beside a workbook that is open: never the workbook itself.
            found = [
                name
                for name in (listing or r2.names)(address, key_id, secret)
                if name.lower().endswith(".xlsx") and not name.startswith("~$")
            ]
            if not found:
                return kept("nel bucket non c'è nessun file Excel (.xlsx)")
            if len(found) > 1:
                return kept("nel bucket ci sono più file Excel (.xlsx): indica quale, aggiungendo /<file> a COSTS_R2_URL")
            address = r2.sibling(address, found[0])
        data = (fetch or r2.fetch)(address, key_id, secret)
        sheets, warnings = parse_workbook(data, [(prop.id, prop.label) for prop in config.properties])
    except (r2.StorageError, CostsError) as exc:
        return kept(str(exc))  # written to be public: no address, no key, nothing of the content
    except Exception as exc:  # noqa: BLE001 - the calendar comes first
        return kept(describe_error(exc))
    return CostsState(sheets, warnings, fresh=True)


@dataclass
class PhotosState:
    """The houses' photos for the page, and what went wrong reading them."""

    photos: dict[str, Photo]
    warnings: list[str]
    fresh: list[str] = field(default_factory=list)  # the houses whose photo was read in this run
    absent: list[str] = field(default_factory=list)  # the houses with no file in the bucket
    stray: int = 0  # pictures in the bucket that bear no house's name


# What a picture's name may end with. HEIC is not read, but a photo kept that way is still
# the house's photo: better told to be of the wrong kind than taken for missing.
_PICTURE_ENDINGS = FILE_ENDINGS + (".heic", ".heif")


def _claimed(config: Config, held: Sequence[r2.Entry]) -> tuple[dict[str, list[r2.Entry]], int]:
    """The files of the bucket that may be each house's photo, the likeliest first; and how many pictures are nobody's.

    A house's photo is the file the configuration names for it, then the one
    named after the house's id (``santa.jpg``, or another of a photo's usual
    endings), then any picture whose name begins with that id, however it is
    capitalised and whatever follows: a phone that saves a file twice calls
    the second "santa 2.jpg". Of these last the newest comes first.
    """
    houses = sorted((prop.id for prop in config.properties), key=len, reverse=True)
    named = {prop.photo: prop.id for prop in config.properties if prop.photo}
    usual = {prop.id + ending: (prop.id, place) for prop in config.properties for place, ending in enumerate(FILE_ENDINGS)}
    claims: dict[str, list[tuple[int, r2.Entry]]] = {prop.id: [] for prop in config.properties}
    stray = 0
    for entry in sorted(held, key=lambda entry: entry.modified, reverse=True):
        folded = entry.name.casefold()
        if entry.name in named:
            claims[named[entry.name]].append((0, entry))
        elif entry.name in usual:
            house, place = usual[entry.name]
            claims[house].append((1 + place, entry))
        elif folded.endswith(_PICTURE_ENDINGS):
            # The longest id first: "santa-alta.jpg" is the photo of a house called "santa-alta", if there is one.
            house = next((id for id in houses if folded.startswith(id) and not folded[len(id)].isalnum()), None)
            if house is None:
                stray += 1
            else:
                claims[house].append((1 + len(FILE_ENDINGS), entry))
    return {house: [entry for _, entry in sorted(found, key=lambda pair: pair[0])] for house, found in claims.items()}, stray


def photos_state(
    config: Config,
    *,
    url: str | None,
    key_id: str | None,
    secret: str | None,
    load_previous: PreviousLoader,
    fetch: Callable[..., bytes] | None = None,
    listing: Callable[[str, str, str], Sequence[r2.Entry]] | None = None,
) -> PhotosState:
    """A photo of each house, from the bucket that holds the workbook of costs.

    ``url`` is the address of the workbook or of its bucket (see
    ``costs_state``), and tells where to look: the photos are kept beside the
    workbook. Which file is a house's photo is told by its name (see
    ``_claimed``). A house without such a file simply has no photo; that is
    no fault, and is only noted.

    An upload from a phone may leave a name in the bucket and nothing under
    it, or a photo in a format that is not read: such a file is passed over
    for the next that may be the house's photo, so that uploading it again is
    enough. Only when none of them can be made into a picture does the house
    keep the one already published, and the run is flagged; like the costs,
    nothing about the photos can stop the calendar.
    """
    given = [bool(url), bool(key_id), bool(secret)]
    if not any(given):
        return PhotosState({}, [])
    if not all(given):
        # Said once already, where the costs are read: here it only means "leave things as they are".
        return PhotosState(dict(load_previous().photos), [])

    photos: dict[str, Photo] = {}
    fresh: list[str] = []
    absent: list[str] = []
    failed: dict[str, list[str]] = {}  # reason -> houses
    stray = 0

    def read(prop: PropertyConfig, where: str, possible: Sequence[r2.Entry]) -> Photo | None:
        """The picture made from the first of the house's files that can be made into one; None if it has no file."""
        refusal: Exception | None = None
        for entry in possible:
            if entry.size == 0:
                continue  # a name and nothing under it: the listing says so, no need to ask
            try:
                raw = (fetch or r2.fetch)(r2.sibling(where, entry.name), key_id, secret, max_bytes=MAX_SOURCE_BYTES)
                return prepare(raw, prop.photo_focus)
            except r2.NotFound:
                continue  # removed since the bucket was listed
            except (r2.StorageError, PhotoError) as exc:
                refusal = refusal or exc  # the likeliest file's fault is the one worth telling
        if refusal is not None:
            raise refusal
        empty = sum(1 for entry in possible if entry.size == 0)
        if empty:
            raise PhotoError(
                "il file è vuoto (0 byte): il caricamento nel bucket non è riuscito, va caricato di nuovo" if empty == 1
                else f"i {empty} file con il nome della casa sono tutti vuoti (0 byte): "
                "il caricamento nel bucket non è riuscito, vanno caricati di nuovo"
            )
        return None

    try:
        where = r2.canonical(url, config.bucket)
        claims, stray = _claimed(config, (listing or r2.entries)(where, key_id, secret))
    except r2.StorageError as exc:
        failed[str(exc)] = [prop.id for prop in config.properties]  # written to be public
    except Exception as exc:  # noqa: BLE001 - the calendar comes first
        failed[describe_error(exc)] = [prop.id for prop in config.properties]
    else:
        for prop in config.properties:
            try:
                photo = read(prop, where, claims[prop.id])
                if photo is None:
                    absent.append(prop.id)  # no photo of this house: nothing to show
                    continue
                photos[prop.id] = photo
                fresh.append(prop.id)
            except (r2.StorageError, PhotoError) as exc:
                failed.setdefault(str(exc), []).append(prop.id)  # written to be public
            except Exception as exc:  # noqa: BLE001 - the calendar comes first
                failed.setdefault(describe_error(exc), []).append(prop.id)

    warnings: list[str] = []
    if failed:
        published = load_previous().photos
        for reason, houses in failed.items():
            for house in houses:
                if house in published:
                    photos[house] = published[house]
            warnings.append(f"foto non lette ({reason}): {', '.join(houses)}; restano quelle già pubblicate")
    return PhotosState(photos, warnings, fresh, absent, stray)


@dataclass
class RulesState:
    """The house rules for the page, and what went wrong reading them."""

    rules: Rules | None
    warnings: list[str]
    fresh: bool = False  # the owner's document was read in this run


def rules_state(
    config: Config,
    *,
    url: str | None,
    key_id: str | None,
    secret: str | None,
    load_previous: PreviousLoader,
    fetch: Callable[..., bytes] | None = None,
    listing: Callable[[str, str, str], Sequence[r2.Entry]] | None = None,
) -> RulesState:
    """The house rules, from the Word document kept beside the workbook of costs.

    The document is the one ``.docx`` file in that folder of the bucket. None
    there: no «Regole» tab, and nothing to report. One that cannot be fetched or
    read leaves the rules already published in place and flags the run.
    """
    given = [bool(url), bool(key_id), bool(secret)]
    if not any(given):
        return RulesState(None, [])
    if not all(given):
        return RulesState(load_previous().rules, [])  # said once already, where the costs are read

    def kept(reason: str) -> RulesState:
        return RulesState(load_previous().rules, [f"regole non lette ({reason}): restano quelle già pubblicate"])

    try:
        where = r2.canonical(url, config.bucket)
        found = [
            entry
            for entry in (listing or r2.entries)(where, key_id, secret)
            # Word leaves a "~$..." file beside a document that is open: never the document itself.
            if entry.name.lower().endswith(RULES_ENDING) and not entry.name.startswith("~$")
        ]
        if not found:
            return RulesState(None, [])
        if len(found) > 1:
            return kept("nel bucket ci sono più documenti Word (.docx): ne serve uno solo")
        if found[0].size == 0:
            return kept("il file è vuoto (0 byte): il caricamento nel bucket non è riuscito, va caricato di nuovo")
        data = (fetch or r2.fetch)(r2.sibling(where, found[0].name), key_id, secret, max_bytes=RULES_MAX_BYTES)
        rules = parse_document(data)
    except (r2.StorageError, RulesError) as exc:
        return kept(str(exc))  # written to be public: no address, no key, nothing of the content
    except Exception as exc:  # noqa: BLE001 - the calendar comes first
        return kept(describe_error(exc))
    return RulesState(rules, [], fresh=True)


@dataclass
class VideosState:
    videos: list[dict[str, str]]
    warnings: list[str]
    fresh: bool = False


def videos_state(
    config: Config,
    *,
    url: str | None,
    key_id: str | None,
    secret: str | None,
    load_previous: PreviousLoader,
    listing: Callable[[str, str, str], Sequence[r2.Entry]] | None = None,
) -> VideosState:
    """Read the optional private catalogue beside the workbook. Keep it through outages."""
    if not any((url, key_id, secret)):
        return VideosState([], [])
    if not url or not key_id or not secret:
        return VideosState(load_previous().videos, [])  # reported with the workbook
    try:
        where = r2.canonical(url, config.bucket)
        files = (listing or r2.entries)(where, key_id, secret)
        name = videos.catalogue_name([entry.name for entry in files])
        if name is None:
            return VideosState([], [])
        data = r2.fetch(r2.sibling(where, name), key_id, secret, max_bytes=videos.MAX_BYTES)
        rows = videos.parse_videos(data, {prop.id for prop in config.properties})
        if any(not row["title"] for row in rows):
            videos.fill_titles(rows, load_previous().videos)
        return VideosState(rows, [], fresh=True)
    except (r2.StorageError, videos.VideoError) as exc:
        reason = str(exc)
    except Exception as exc:  # noqa: BLE001 - a bad list must not block calendar updates
        reason = describe_error(exc)
    return VideosState(load_previous().videos, [f"elenco non letto ({reason}), resta quello già pubblicato"])


def alert_owner(
    config: Config,
    snapshot: Snapshot,
    report: SyncReport,
    family: FamilyState,
    *,
    token: str | None,
    repository: str | None,
    owner: str | None,
    load_previous: PreviousLoader,
    now: datetime,
    api: str = DEFAULT_API,
) -> tuple[str | None, str | None]:
    """Keep the owner's alert in line with tonight's calendar (see ``alerts.py``).

    Returns what was done with the alert and, separately, what went wrong.
    Nothing is done unless the family's log was read in this very run: entries
    carried over from the page online are too old a basis to write to someone.
    """
    if not token or not repository or not family.fresh:
        return None, None
    zone = ZoneInfo(config.timezone)
    today = now.astimezone(zone).date()
    # Only the houses read tonight without a hitch: a period of any other house proves nothing.
    houses = {
        prop.id: prop
        for prop in snapshot.properties
        if prop.id in report.fresh and prop.id not in report.warnings
    }
    previous_entries = previous_houses = None
    first_today = True
    waiting = needing_action(family.entries, houses, today)
    if waiting:
        previous = load_previous()
        if previous.properties:  # an empty page is one that could not be read back
            previous_entries, previous_houses = previous.entries, previous.properties
            # A house with something waiting that no earlier run managed to read today.
            first_today = any(
                entry.prop not in previous_houses
                or previous_houses[entry.prop].fetched_at.astimezone(zone).date() < today
                for entry in family.entries if entry.id in waiting
            )
    try:
        outcome = reconcile(
            GitHubIssues(token, repository, api=api),
            owner=owner or "",
            entries=family.entries,
            houses=houses,
            previous_entries=previous_entries,
            previous_houses=previous_houses,
            today=today,
            complete=len(houses) == len(config.properties),
            first_today=first_today,
        )
    except FamilyLogError as exc:
        return None, f"avviso al proprietario non aggiornato ({exc})"
    return outcome.action, None


def alert_lake(
    status: Mapping[str, Any] | None,
    previous: Mapping[str, Any] | None,
    *,
    token: str | None,
    repository: str | None,
    owner: str | None,
    api: str = DEFAULT_API,
) -> tuple[str | None, str | None]:
    """Keep the owner's alert about the lake in line with its level (see ``lakealert.py``).

    Returns what was done and, separately, what went wrong.
    """
    if not token or not repository or not status:
        return None, None
    try:
        action = lakealert.reconcile(
            GitHubIssues(token, repository, api=api), owner=owner or "", status=status, previous=previous
        )
    except FamilyLogError as exc:
        return None, f"avviso del lago non aggiornato ({exc})"
    return action, None


def refresh_status(
    config: Config,
    environ: Mapping[str, str],
    *,
    site_url: str | None,
    passphrase: str,
    out_dir: str | Path,
    now: datetime,
    collect: Callable[..., tuple[dict[str, Any] | None, StatusReport]] = collect_status,
) -> tuple[Path, StatusReport, dict[str, Any] | None, dict[str, Any] | None]:
    """Publish again the page that is online, with nothing changed but its control panel.

    The panel is worth reading far more often than the managers' portals are
    worth visiting. So between one night and the next the page online is taken
    as it is, opened, given the panel's fresh readings and closed again: the
    calendar, the figures and their timestamps are not touched.

    Returns the page written, what the log may say, and the panel now and before.
    """
    envelope = fetch_published_envelope(site_url) if site_url else None
    if envelope is None:
        raise SyncAborted("pagina online non trovata: il pannello si aggiorna solo su una pagina già pubblicata")
    try:
        family, owner = open_envelope(envelope, passphrase=passphrase)
    except EnvelopeError:
        family = owner = None
    if family is None or owner is None or family.get("v") != PAYLOAD_VERSION or family.get("demo"):
        raise SyncAborted("la pagina online non si apre con la password attuale: la aggiornerà il job notturno")
    previous = family.get("status") if isinstance(family.get("status"), dict) else None
    status, report = collect(config, environ, previous=previous, now=now)
    family["status"] = status
    title = str(family.get("title") or config.title)
    fresh = build_envelope(passphrase=passphrase, salt=site_salt(config.site_id), family_payload=family, owner_payload=owner)
    if open_envelope(fresh, passphrase=passphrase) != (family, owner):
        raise SiteError("envelope self-check failed")
    return write_site(out_dir, render_page(fresh, title=title), title=title), report, status, previous


def publish(
    snapshot: Snapshot,
    *,
    passphrase: str,
    site_id: str,
    out_dir: str | Path,
) -> Path:
    family_payload = snapshot.family_payload()
    owner_payload = snapshot.owner_payload()
    envelope = build_envelope(
        passphrase=passphrase,
        salt=site_salt(site_id),
        family_payload=family_payload,
        owner_payload=owner_payload,
    )
    # Never publish a page that its own passphrase cannot open.
    family, owner = open_envelope(envelope, passphrase=passphrase)
    if family != family_payload or owner != owner_payload:
        raise SiteError("envelope self-check failed")
    return write_site(out_dir, render_page(envelope, title=snapshot.title), title=snapshot.title)
