"""Tell the public booking site which nights of each house cannot be booked.

The booking site is another program, in a repository of its own: it takes
requests for the nights it believes free. Which nights are not free is known
here. The managers' portals list the guests and the closed dates, and the
family's log says who uses a house when; so after each read the job pushes
those nights to the site, which then refuses them. Nothing is ever read back
from the site, and the portals are still only read.

Only dates travel: a house's id, the nights taken on its portal with their
kind (guests, or closed), and the nights of the family's periods. No guest, no
channel, no amount, no name of who is going, no note.

The site replaces what it held about a house with what it is told, so it is
told only what was read in this very run. A house whose portal did not answer
is sent without its stays, and the family's periods are left out when the log
was not read, or some of its events would not open: the site then keeps the
nights it already had closed. Saying less can only leave a night closed for
longer; saying something stale could open one that is taken.

The site counts its days in UTC and takes rows of a bounded length, refusing
everything it was sent if one is longer. So only the nights not yet over are
sent, a night being over once it is over both at the houses and in UTC, and a
house closed for years travels as several rows.

Like the costs and the photos, none of this can stop the calendar: whatever
goes wrong becomes a warning of the run, worded for a public log. No address,
no token, no date and nothing of the site's answer is ever part of it.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Iterator, Mapping
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests

from .config import Config
from .familylog import FamilyState
from .model import BOOKING, CLOSED, Snapshot, iso_utc
from .sync import SyncReport, describe_error

ENDPOINT = "/api/sync/casecal"
PAYLOAD_VERSION = 1
TIMEOUT_SECONDS = 20
RETRY_PAUSE_SECONDS = 3
# The token is the only thing between anyone and the site's calendar: a short one is a guess away.
TOKEN_MIN_LENGTH = 32
# Plain http is for a site run on one's own computer, never for the one online.
_LOCAL_HOSTS = ("localhost", "127.0.0.1")
# The site's own letters for a stay. They happen to be the page's, and are kept apart from
# them: the page's format may change without the site having to follow.
_CODES = {BOOKING: "b", CLOSED: "c"}
# The site refuses a row of more than 800 nights, and with it everything else it was sent.
# The portal's closed nights are merged into one stay, which can run for years: it is sent a
# year at a time, well within what the site takes.
ROW_MAX_NIGHTS = 366


class BookingSiteError(RuntimeError):
    """The site could not be told. The message is safe for a public log."""


class UnclearAnswer(BookingSiteError):
    """The site answered "done" in words that are not its own: the nights may or may not be there."""


@dataclass
class BookingSiteState:
    """What became of the push, as far as the log may say."""

    warnings: list[str]
    updated: list[str] = field(default_factory=list)  # the houses the site took in this run


def endpoint(url: str) -> str:
    """Where the nights are posted, from the site's address. The address itself is never quoted."""
    base = url.strip().rstrip("/").removesuffix(ENDPOINT)
    try:
        parts = urlsplit(base)
        host, _ = parts.hostname, parts.port  # a port that is no number is found out here
    except ValueError:
        raise BookingSiteError("BOOKING_SITE_URL non è un indirizzo valido") from None
    if parts.scheme not in ("https", "http") or not host or any(ch.isspace() or not ch.isprintable() for ch in base):
        raise BookingSiteError("BOOKING_SITE_URL non è un indirizzo valido: serve quello del sito, es. https://example.com")
    if parts.scheme != "https" and host not in _LOCAL_HOSTS:
        raise BookingSiteError("BOOKING_SITE_URL deve essere un indirizzo https://")
    if parts.username is not None or parts.password is not None or parts.query or parts.fragment:
        raise BookingSiteError("BOOKING_SITE_URL deve essere il solo indirizzo del sito, senza credenziali, «?» o «#»")
    return base + ENDPOINT


def settings_problem(url: str | None, token: str | None) -> str | None:
    """Why nothing can be sent with these two settings, or ``None`` if they will do.

    Told without a request, and without quoting either of them.
    """
    if not url or not token:
        missing = "BOOKING_SITE_URL" if not url else "BOOKING_SITE_TOKEN"
        return f"servono entrambi i secret BOOKING_SITE_URL e BOOKING_SITE_TOKEN: manca {missing}"
    if len(token) < TOKEN_MIN_LENGTH:
        return f"BOOKING_SITE_TOKEN è troppo corto: servono almeno {TOKEN_MIN_LENGTH} caratteri"
    if not token.isascii() or any(ch.isspace() or not ch.isprintable() for ch in token):
        return "BOOKING_SITE_TOKEN contiene spazi o caratteri che un token non può avere"
    try:
        endpoint(url)
    except BookingSiteError as exc:
        return str(exc)
    return None


def _read_whole(family: FamilyState) -> bool:
    """Whether the family's periods are all there: the log read in this run, and every event of it opened.

    A warning of another kind (the log's issue could not be locked, say) leaves
    the entries whole, and must not keep a new period from closing its nights.
    """
    return family.fresh and not family.unreadable


def _today(config: Config, now: datetime) -> date:
    """The first day whose night is not over: at the houses or for the site, whichever is behind.

    The site counts its days in UTC and replaces a house's nights with what it
    is told. Late in the evening in UTC it is already tomorrow in Italy: a stay
    that ends "today" there still holds a night the site has not put behind it,
    and leaving it out would open that night.
    """
    return min(now.astimezone(ZoneInfo(config.timezone)).date(), now.astimezone(timezone.utc).date())


def _rows(start: date, end: date, today: date) -> Iterator[tuple[date, date]]:
    """The nights from ``start`` to ``end`` that are not over yet, in rows no longer than the site takes."""
    start = max(start, today)
    while start < end:
        stop = min(end, start + timedelta(days=ROW_MAX_NIGHTS))
        yield start, stop
        start = stop


def build_payload(
    config: Config, snapshot: Snapshot, report: SyncReport, family: FamilyState, *, now: datetime
) -> dict[str, Any]:
    """What the site is told: per house, the nights taken on the portal and those of the family.

    ``stays`` (with when and over which window the portal was read) is there
    only for a house read in this run: not for one that carries the data of
    the page online, nor for one that has none. ``family`` is there only when
    the family's log was read whole in this run: entries carried over from the
    page online, or a log with events that would not open, may lack a period,
    and the site would open its nights. A house with neither is not mentioned
    at all.

    What is over is left out: a stay or a period that ends today or earlier
    closes no night anyone could still ask for, and one under way is sent from
    today on (see ``_today`` for which day that is).
    """
    today = _today(config, now)
    read = {
        house.id: house
        for house in snapshot.properties
        if house.id in report.fresh and not house.missing
    }
    houses: list[dict[str, Any]] = []
    for prop in config.properties:
        row: dict[str, Any] = {"id": prop.id}
        house = read.get(prop.id)
        if house is not None:
            row["fetched_at"] = iso_utc(house.fetched_at)
            row["from"], row["to"] = house.covered_from.isoformat(), house.covered_to.isoformat()
            row["stays"] = [
                [start.isoformat(), end.isoformat(), _CODES[stay.kind]]
                for stay in house.stays
                for start, end in _rows(stay.start, stay.end, today)
            ]
        if _read_whole(family):
            # Two of the family on the same nights are one period to the site: it is not told how many wrote.
            periods = {
                span for entry in family.entries if entry.prop == prop.id for span in _rows(entry.start, entry.end, today)
            }
            row["family"] = [[start.isoformat(), end.isoformat()] for start, end in sorted(periods)]
        if len(row) > 1:
            houses.append(row)
    return {"version": PAYLOAD_VERSION, "generated_at": iso_utc(now), "properties": houses}


def _refusal(response: Any) -> str | None:
    """The site's own word for why it refused (``{"error": ...}``), if it gave one."""
    try:
        said = response.json()
    except ValueError:
        return None
    error = said.get("error") if isinstance(said, Mapping) else None
    return error if isinstance(error, str) else None


def _post(
    address: str, token: str, payload: Mapping[str, Any], session: requests.Session, pause: Callable[[float], None]
) -> Any:
    """Post the nights and return the site's answer. One more try if the site is not there or is unwell.

    Asking twice does no harm: the site replaces what it held with what it is
    told, so the same nights told again leave it as it was. A redirect is never
    followed: the token is for this address, and must not be carried to
    wherever the answer points.
    """
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    for last in (False, True):
        try:
            response = session.post(address, data=body, headers=headers, timeout=TIMEOUT_SECONDS, allow_redirects=False)
        except (requests.ConnectionError, requests.Timeout) as exc:
            if last:
                raise BookingSiteError(f"sito non raggiungibile ({type(exc).__name__})") from None
        except requests.RequestException as exc:
            raise BookingSiteError(f"richiesta non riuscita ({type(exc).__name__})") from None
        else:
            # A site without its token answers 503 too, and will until someone sets it: no use asking twice.
            if last or response.status_code < 500 or _refusal(response) == "not_configured":
                return _answer(response)
        pause(RETRY_PAUSE_SECONDS)
    raise AssertionError("unreachable")  # the second try always returns or raises


def _answer(response: Any) -> Any:
    """What the site answered, if it took the nights; otherwise why it did not, by its status alone."""
    status = response.status_code
    if status == 200:
        try:
            return response.json()
        except ValueError:
            raise UnclearAnswer() from None
    if 300 <= status < 400:
        raise BookingSiteError(
            f"il sito rimanda a un altro indirizzo (HTTP {status}): in BOOKING_SITE_URL va quello definitivo, "
            "il token non segue i reindirizzamenti"
        )
    if status == 401:
        raise BookingSiteError("token rifiutato (HTTP 401): BOOKING_SITE_TOKEN deve essere uguale al CASECAL_SYNC_TOKEN del sito")
    if status == 503 and _refusal(response) == "not_configured":
        raise BookingSiteError("il sito non ha ancora il suo secret CASECAL_SYNC_TOKEN (HTTP 503)")
    if status == 400:
        raise BookingSiteError("il sito ha rifiutato i dati (HTTP 400): non ha scritto nulla")
    if status == 404:
        raise BookingSiteError("il sito non ha la pagina di ricezione (HTTP 404): BOOKING_SITE_URL è l'indirizzo giusto?")
    raise BookingSiteError(f"HTTP {status}")


def _taken(answer: Any, sent: list[str]) -> list[str]:
    """The houses, of those sent, that the site says it has stored."""
    listed = answer.get("properties") if isinstance(answer, Mapping) else None
    if not isinstance(listed, list) or answer.get("ok") is not True:
        raise UnclearAnswer()
    stored = {row.get("id") for row in listed if isinstance(row, Mapping)}
    return [house for house in sent if house in stored]


def push_availability(
    config: Config,
    snapshot: Snapshot,
    report: SyncReport,
    family: FamilyState,
    *,
    url: str | None,
    token: str | None,
    now: datetime,
    session: requests.Session | None = None,
    pause: Callable[[float], None] = time.sleep,
) -> BookingSiteState:
    """Push this run's nights to the booking site, and say how it went.

    Without the two settings the calendar simply has no booking site to tell,
    and there is nothing to report. With them, whatever keeps the nights from
    arriving flags the run and changes nothing else: the site keeps what it was
    last told, and the page is published all the same.
    """
    if not url and not token:
        return BookingSiteState([])
    if snapshot.demo:
        return BookingSiteState([])  # invented houses and nights: never anyone's availability

    def kept(reason: str) -> BookingSiteState:
        return BookingSiteState([f"sito di prenotazione non aggiornato ({reason}): restano le date dell'ultimo invio riuscito"])

    problem = settings_problem(url, token)
    if problem:
        return kept(problem)
    try:
        payload = build_payload(config, snapshot, report, family, now=now)
        sent = [row["id"] for row in payload["properties"]]
        if not sent:
            return BookingSiteState([])
        answer = _post(endpoint(url), token, payload, session or requests.Session(), pause)
        updated = _taken(answer, sent)
    except UnclearAnswer:
        return BookingSiteState(["sito di prenotazione: risposta inattesa, non è certo che le date siano arrivate"])
    except BookingSiteError as exc:
        return kept(str(exc))  # written to be public: no address, no token, nothing of the answer
    except Exception as exc:  # noqa: BLE001 - the calendar comes first
        return kept(describe_error(exc))

    warnings: list[str] = []
    unknown = [house for house in sent if house not in updated]
    if unknown:
        # The ids are those of properties.toml, which is public; nothing here is taken from the answer.
        warnings.append(
            f"il sito di prenotazione non conosce {', '.join(unknown)}: le date di queste case non vengono chiuse sul sito"
        )
    if family.fresh and not _read_whole(family):
        warnings.append(
            "periodi della famiglia non inviati al sito di prenotazione (alcune voci del registro non si aprono): "
            "restano quelli dell'ultimo invio riuscito"
        )
    return BookingSiteState(warnings, updated)
