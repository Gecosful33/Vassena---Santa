import json
import re
from datetime import date, datetime, timedelta, timezone

import pytest
import requests

from casecal import bookingsite
from casecal.bookingsite import (
    ENDPOINT,
    ROW_MAX_NIGHTS,
    TIMEOUT_SECONDS,
    TOKEN_MIN_LENGTH,
    BookingSiteError,
    build_payload,
    endpoint,
    push_availability,
    settings_problem,
)
from casecal.config import Config, PropertyConfig
from casecal.demo import demo_snapshot
from casecal.family import FamilyEntry
from casecal.familylog import FamilyState
from casecal.model import BOOKING, CLOSED, MissingProperty, PropertySnapshot, Snapshot, Stay
from casecal.sync import SyncReport
from bookingsite_fake import Answer, FakeSite, stored

NOW = datetime(2026, 12, 26, 10, 0, tzinfo=timezone.utc)
READ_AT = NOW - timedelta(minutes=1)
URL = "https://prenotazioni.example"
TOKEN = "segreto-del-sito-0123456789-abcdefghijklmnopqrstuvwxyz"

CONFIG = Config(
    properties=(
        PropertyConfig(id="santa", label="Santa", env="SANTA"),
        PropertyConfig(id="vassena", label="Vassena", env="VASSENA"),
    ),
)


def house(prop_id, *stays, fetched_at=READ_AT, until=date(2028, 1, 1)):
    return PropertySnapshot(
        id=prop_id, label=prop_id.title(), fetched_at=fetched_at,
        covered_from=date(2026, 1, 1), covered_to=until, stays=list(stays),
    )


def period(prop, start, end, entry_id="e_k3j9x2m1q8", who="Ermenegilda", note="porto il cane"):
    return FamilyEntry(id=entry_id, prop=prop, start=date.fromisoformat(start), end=date.fromisoformat(end),
                       who=who, note=note, by="Ermenegilda", at="2026-11-20T12:30:00Z")


def the_run(*houses, reused=(), missing=()):
    """A night's snapshot and its report: the houses given were read, the others were not."""
    report = SyncReport(fresh=[h.id for h in houses if h.id not in reused], reused=list(reused), missing=list(missing))
    held = {h.id: h for h in houses}
    listed = [held.get(prop.id) or MissingProperty(id=prop.id, label=prop.label) for prop in CONFIG.properties]
    return Snapshot(generated_at=NOW, properties=listed), report


def log_read(*entries, warnings=(), unreadable=0):
    return FamilyState(entries=list(entries), log={"kind": "github"}, warnings=list(warnings), fresh=True,
                       unreadable=unreadable)


# What the log says of itself when some of its events would not open, as ``read_family_state`` words it.
WOULD_NOT_OPEN = dict(warnings=["2 voci del registro di famiglia non si aprono con la password attuale"], unreadable=2)


NO_LOG = FamilyState(entries=[], log=None, warnings=[])  # FAMILY_LOG_TOKEN not set

GUESTS = Stay(date(2027, 1, 2), date(2027, 1, 5), BOOKING, channel="Airbnb", guests=4)
SHUT = Stay(date(2027, 2, 1), date(2027, 2, 3), CLOSED, owners=True)


# --------------------------------------------------------------------------- what is sent

def test_a_house_read_in_this_run_is_sent_with_its_nights_and_what_they_are():
    snapshot, report = the_run(house("santa", GUESTS, SHUT), house("vassena"))
    assert build_payload(CONFIG, snapshot, report, NO_LOG, now=NOW) == {
        "version": 1,
        "generated_at": "2026-12-26T10:00:00Z",
        "properties": [
            {"id": "santa", "fetched_at": "2026-12-26T09:59:00Z", "from": "2026-01-01", "to": "2028-01-01",
             "stays": [["2027-01-02", "2027-01-05", "b"], ["2027-02-01", "2027-02-03", "c"]]},
            # Read, and found free: said as such, so that the site opens what it had closed.
            {"id": "vassena", "fetched_at": "2026-12-26T09:59:00Z", "from": "2026-01-01", "to": "2028-01-01", "stays": []},
        ],
    }


def test_what_is_over_is_left_out_and_what_is_under_way_is_sent_from_today():
    over = Stay(date(2026, 12, 1), date(2026, 12, 10))
    leaving_today = Stay(date(2026, 12, 20), date(2026, 12, 26))
    under_way = Stay(date(2026, 12, 22), date(2027, 1, 2), CLOSED)
    snapshot, report = the_run(house("santa", over, leaving_today, GUESTS), house("vassena", under_way, GUESTS))
    family = log_read(
        period("santa", "2026-11-01", "2026-11-05", "e_gone00001"),
        period("santa", "2026-12-20", "2026-12-26", "e_today0001"),
        period("santa", "2026-12-24", "2026-12-28", "e_here00001"),
        period("santa", "2026-12-25", "2026-12-28", "e_here00002"),  # the same nights, of those still to come
    )
    santa, vassena = build_payload(CONFIG, snapshot, report, family, now=NOW)["properties"]
    assert santa["stays"] == [["2027-01-02", "2027-01-05", "b"]]
    # The nights already slept are nobody's to ask for, and the site would drop them anyway.
    assert vassena["stays"] == [["2026-12-26", "2027-01-02", "c"], ["2027-01-02", "2027-01-05", "b"]]
    assert santa["family"] == [["2026-12-26", "2026-12-28"]] and vassena["family"] == []


def test_a_night_is_over_only_once_it_is_over_for_the_site_too():
    # The site counts its days in UTC and replaces what it held. At a quarter past eleven at night
    # in UTC it is already the 1st in Italy, yet the guests who leave on the 1st still hold the
    # night of the 31st, which the site has not put behind it: it must be told again.
    leaving = Stay(date(2026, 12, 28), date(2027, 1, 1))
    snapshot, report = the_run(house("santa", leaving), house("vassena"))
    family = log_read(period("santa", "2026-12-30", "2027-01-01"))
    late = datetime(2026, 12, 31, 23, 17, tzinfo=timezone.utc)
    santa = build_payload(CONFIG, snapshot, report, family, now=late)["properties"][0]
    assert santa["stays"] == [["2026-12-31", "2027-01-01", "b"]] and santa["family"] == [["2026-12-31", "2027-01-01"]]
    # Past midnight in UTC the night is over everywhere.
    santa = build_payload(CONFIG, snapshot, report, family, now=late + timedelta(hours=1))["properties"][0]
    assert santa["stays"] == [] and santa["family"] == []
    # Where the houses' clock is behind the site's, their own day is the one that counts.
    behind = Config(properties=CONFIG.properties, timezone="America/New_York")
    early = datetime(2027, 1, 1, 2, 0, tzinfo=timezone.utc)  # still the evening of the 31st over there
    assert build_payload(behind, snapshot, report, NO_LOG, now=early)["properties"][0]["stays"] == [
        ["2026-12-31", "2027-01-01", "b"]
    ]


def test_a_house_closed_for_years_travels_in_rows_the_site_accepts():
    # The site refuses a row of more than 800 nights, and with it the nights of every house.
    assert ROW_MAX_NIGHTS < 800
    now = datetime(2027, 6, 1, 10, 0, tzinfo=timezone.utc)
    shut = Stay(date(2026, 10, 1), date(2030, 12, 1), CLOSED)  # withdrawn from letting, as far as the portal is read
    later = Stay(date(2030, 12, 10), date(2030, 12, 17), BOOKING)
    snapshot, report = the_run(house("santa", shut, later, until=date(2031, 1, 1)), house("vassena"))
    stays = build_payload(CONFIG, snapshot, report, NO_LOG, now=now)["properties"][0]["stays"]
    *closed, guests = stays
    assert guests == ["2030-12-10", "2030-12-17", "b"]
    assert len(closed) == 4 and {code for _, _, code in closed} == {"c"}
    # Nothing lost and nothing told twice: from today to the end, each row starting where the last one stopped.
    assert closed[0][0] == "2027-06-01" and closed[-1][1] == "2030-12-01"
    assert all(before[1] == after[0] for before, after in zip(closed, closed[1:]))
    for start, end, _ in stays:
        assert 0 < (date.fromisoformat(end) - date.fromisoformat(start)).days <= ROW_MAX_NIGHTS
    # The case that was refused: a closure of 823 nights, part of it behind us.
    shut = Stay(date(2026, 10, 1), date(2029, 1, 1), CLOSED)
    snapshot, report = the_run(house("santa", shut, until=date(2029, 1, 1)), house("vassena"))
    stays = build_payload(CONFIG, snapshot, report, NO_LOG, now=now)["properties"][0]["stays"]
    assert stays == [["2027-06-01", "2028-06-01", "c"], ["2028-06-01", "2029-01-01", "c"]]


def test_a_house_that_was_not_read_is_sent_without_its_stays():
    # Vassena's portal did not answer: the page keeps yesterday's data, the site is not told it again.
    yesterday = house("vassena", GUESTS, fetched_at=NOW - timedelta(days=1))
    snapshot, report = the_run(house("santa", SHUT), yesterday, reused=["vassena"])
    family = log_read(period("vassena", "2027-03-01", "2027-03-05"))
    santa, vassena = build_payload(CONFIG, snapshot, report, family, now=NOW)["properties"]
    assert santa["stays"] == [["2027-02-01", "2027-02-03", "c"]] and santa["family"] == []
    assert vassena == {"id": "vassena", "family": [["2027-03-01", "2027-03-05"]]}  # no stays, and no word of when or how far


def test_a_house_with_no_data_at_all_is_sent_without_its_stays():
    snapshot, report = the_run(house("santa"), missing=["vassena"])
    listed = build_payload(CONFIG, snapshot, report, log_read(), now=NOW)["properties"]
    assert listed[1] == {"id": "vassena", "family": []}
    # And with nothing to say about it, it is not mentioned at all.
    listed = build_payload(CONFIG, snapshot, report, NO_LOG, now=NOW)["properties"]
    assert [row["id"] for row in listed] == ["santa"]


def test_the_familys_periods_are_sent_whether_or_not_the_portal_has_them_blocked():
    snapshot, report = the_run(house("santa", SHUT), house("vassena"))
    family = log_read(
        period("santa", "2027-02-01", "2027-02-03", "e_blocked01"),  # closed on the portal too
        period("santa", "2027-03-01", "2027-03-05", "e_pending01"),  # still for sale there
        period("vassena", "2027-08-10", "2027-08-20", "e_vassena01"),
    )
    santa, vassena = build_payload(CONFIG, snapshot, report, family, now=NOW)["properties"]
    assert santa["family"] == [["2027-02-01", "2027-02-03"], ["2027-03-01", "2027-03-05"]]
    assert vassena["family"] == [["2027-08-10", "2027-08-20"]]


def test_two_of_the_family_on_the_same_nights_are_one_period():
    snapshot, report = the_run(house("santa"), house("vassena"))
    family = log_read(
        period("santa", "2027-03-01", "2027-03-05", "e_first0001", who="Ermenegilda"),
        period("santa", "2027-03-01", "2027-03-05", "e_second001", who="Gualtiero"),
    )
    assert build_payload(CONFIG, snapshot, report, family, now=NOW)["properties"][0]["family"] == [["2027-03-01", "2027-03-05"]]


@pytest.mark.parametrize(
    "family",
    [
        NO_LOG,
        # The log did not answer: these are the entries of the page online, which may be days old.
        FamilyState(entries=[period("santa", "2027-03-01", "2027-03-05")], log={"kind": "github"},
                    warnings=["registro di famiglia non letto (HTTP 500): restano le voci già pubblicate"]),
        # Read, but some events would not open: a period may be missing, and its nights must stay closed.
        log_read(period("santa", "2027-03-01", "2027-03-05"), **WOULD_NOT_OPEN),
    ],
    ids=["no log", "carried over", "not read whole"],
)
def test_the_familys_periods_are_left_out_unless_the_log_was_read_whole_in_this_run(family):
    snapshot, report = the_run(house("santa"), house("vassena"))
    for row in build_payload(CONFIG, snapshot, report, family, now=NOW)["properties"]:
        assert "family" not in row and "stays" in row


@pytest.mark.parametrize(
    "warning",
    [
        "blocco del registro: HTTP 403: la issue del registro resta aperta ai commenti di chiunque finché non viene bloccata",
        "registro di famiglia non aggiornato alla nuova password (scrittura nel registro: HTTP 403)",
    ],
    ids=["issue not locked", "not written under the new passphrase"],
)
def test_a_warning_that_leaves_the_entries_whole_does_not_hold_the_periods_back(warning):
    # Every event was opened: the run is flagged for the log's sake, and a new period closes its nights at once.
    snapshot, report = the_run(house("santa"), house("vassena"))
    family = log_read(period("santa", "2027-03-01", "2027-03-05"), warnings=[warning])
    santa, vassena = build_payload(CONFIG, snapshot, report, family, now=NOW)["properties"]
    assert santa["family"] == [["2027-03-01", "2027-03-05"]] and vassena["family"] == []
    state, _ = push(FakeSite(), family=family)
    assert state.warnings == [] and state.updated == ["santa", "vassena"]


def test_only_dates_travel():
    snapshot, report = the_run(house("santa", GUESTS, SHUT), house("vassena", GUESTS))
    family = log_read(period("santa", "2027-03-01", "2027-03-05", who="Ermenegilda", note="porto il cane"))
    payload = build_payload(CONFIG, snapshot, report, family, now=NOW)
    sent = json.dumps(payload)
    for private in ("Airbnb", "Ermenegilda", "porto il cane", "e_k3j9x2m1q8", "Santa", "Vassena", "owners", "who", "note"):
        assert private not in sent
    day = re.compile(r"^\d{4}-\d{2}-\d{2}$")
    assert set(payload) == {"version", "generated_at", "properties"}
    for row in payload["properties"]:
        assert set(row) == {"id", "fetched_at", "from", "to", "stays", "family"}
        assert row["id"] in ("santa", "vassena") and day.match(row["from"]) and day.match(row["to"])
        for start, end, kind in row["stays"]:  # three fields: no channel, no number of guests, no owners' flag
            assert day.match(start) and day.match(end) and kind in ("b", "c")
        for start, end in row["family"]:
            assert day.match(start) and day.match(end)


# --------------------------------------------------------------------------- the two settings

def push(site, *, url=URL, token=TOKEN, family=None, run=None):
    """Push a usual night, and say how long the program waited between its tries."""
    snapshot, report = run or the_run(house("santa", GUESTS, SHUT), house("vassena"))
    family = family or log_read(period("santa", "2027-03-01", "2027-03-05"))
    waits = []
    state = push_availability(CONFIG, snapshot, report, family, url=url, token=token, now=NOW,
                              session=site, pause=waits.append)
    return state, waits


def test_without_the_two_settings_there_is_no_site_to_tell():
    site = FakeSite()
    for unset in (None, ""):
        state, _ = push(site, url=unset, token=unset)
        assert state.warnings == [] and state.updated == []
    assert site.calls == []


@pytest.mark.parametrize("url, token, missing", [(URL, None, "BOOKING_SITE_TOKEN"), (None, TOKEN, "BOOKING_SITE_URL")])
def test_one_setting_without_the_other_is_reported_and_nothing_is_sent(url, token, missing):
    site = FakeSite()
    state, _ = push(site, url=url, token=token)
    assert site.calls == [] and state.updated == []
    assert len(state.warnings) == 1 and f"manca {missing}" in state.warnings[0]


def test_a_token_too_short_to_be_a_secret_is_refused():
    site = FakeSite()
    short = "x" * (TOKEN_MIN_LENGTH - 1)
    state, _ = push(site, token=short)
    assert site.calls == [] and "troppo corto" in state.warnings[0] and short not in state.warnings[0]
    state, _ = push(site, token="x" * TOKEN_MIN_LENGTH)
    assert len(site.calls) == 1 and state.warnings == []
    # Nor one that could not travel in a header.
    state, _ = push(site, token="x" * 40 + "\nX-Altro: 1")
    assert len(site.calls) == 1 and "caratteri" in state.warnings[0]


@pytest.mark.parametrize(
    "url",
    [
        "http://prenotazioni.example",  # the token would travel in the clear
        "http://localhost.prenotazioni.example",
        "prenotazioni.example",
        "ftp://prenotazioni.example",
        "https:///percorso",
        "https://utente:parola@prenotazioni.example",
        "https://prenotazioni.example/?chiave=1",
        "https://prenotazioni.example/#sezione",
        "https://prenotazioni.example:porta",
        "https://prenotazioni .example",
    ],
)
def test_an_address_that_is_not_a_safe_one_is_refused_without_being_quoted(url):
    site = FakeSite()
    state, _ = push(site, url=url)
    assert site.calls == [] and state.updated == []
    assert len(state.warnings) == 1 and "BOOKING_SITE_URL" in state.warnings[0]
    for part in (url, "prenotazioni", "parola", "chiave"):
        assert part not in state.warnings[0]
    assert settings_problem(url, TOKEN) and settings_problem(URL, TOKEN) is None


def test_where_the_nights_are_posted():
    assert endpoint(URL) == URL + ENDPOINT == "https://prenotazioni.example/api/sync/casecal"
    assert endpoint(f" {URL}/ ") == URL + ENDPOINT  # as pasted, with its trailing slash
    assert endpoint(URL + ENDPOINT) == URL + ENDPOINT  # or pasted whole
    assert endpoint("HTTPS://Prenotazioni.Example:8443") == "HTTPS://Prenotazioni.Example:8443" + ENDPOINT
    # Plain http only towards one's own computer, to try the site before it is online.
    assert endpoint("http://localhost:8787") == "http://localhost:8787" + ENDPOINT
    assert endpoint("http://127.0.0.1:8787/") == "http://127.0.0.1:8787" + ENDPOINT
    with pytest.raises(BookingSiteError, match="https://"):
        endpoint("http://192.168.1.10:8787")


# --------------------------------------------------------------------------- how the site answers

def test_the_nights_are_posted_with_the_token_and_the_site_says_what_it_took():
    site = FakeSite()
    state, waits = push(site)
    assert state.warnings == [] and state.updated == ["santa", "vassena"] and waits == []
    (call,) = site.calls
    assert call["url"] == "https://prenotazioni.example/api/sync/casecal"
    assert call["headers"] == {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
    assert call["timeout"] == TIMEOUT_SECONDS == 20
    assert call["redirects"] is False
    snapshot, report = the_run(house("santa", GUESTS, SHUT), house("vassena"))
    family = log_read(period("santa", "2027-03-01", "2027-03-05"))
    assert json.loads(call["data"]) == build_payload(CONFIG, snapshot, report, family, now=NOW)
    assert TOKEN not in call["data"].decode("utf-8") and TOKEN not in call["url"]  # in its header, and nowhere else


def test_a_refused_token_is_reported_and_not_tried_again():
    site = FakeSite(Answer(401, {"error": "unauthorized"}))
    state, waits = push(site)
    assert len(site.calls) == 1 and waits == [] and state.updated == []
    assert "HTTP 401" in state.warnings[0] and "CASECAL_SYNC_TOKEN" in state.warnings[0]


def test_a_site_that_is_unwell_is_asked_once_more():
    site = FakeSite(Answer(500), stored("santa", "vassena"))
    state, waits = push(site)
    assert len(site.calls) == 2 and len(waits) == 1
    assert state.warnings == [] and state.updated == ["santa", "vassena"]
    assert site.calls[0]["data"] == site.calls[1]["data"]  # the same nights, told again
    # And once only: the next read is three hours away, and will tell it everything again.
    site = FakeSite(Answer(502))
    state, waits = push(site)
    assert len(site.calls) == 2 and len(waits) == 1 and state.updated == []
    assert state.warnings == ["sito di prenotazione non aggiornato (HTTP 502): restano le date dell'ultimo invio riuscito"]


@pytest.mark.parametrize("error", [requests.ConnectionError("no route to prenotazioni.example"),
                                   requests.ReadTimeout("slow"), requests.ConnectTimeout("slower")])
def test_a_site_that_is_not_there_is_asked_once_more(error):
    site = FakeSite(error, stored("santa", "vassena"))
    state, waits = push(site)
    assert len(site.calls) == 2 and len(waits) == 1 and state.warnings == [] and state.updated == ["santa", "vassena"]
    site = FakeSite(error)
    state, waits = push(site)
    assert len(site.calls) == 2 and state.updated == []
    assert state.warnings == [
        f"sito di prenotazione non aggiornato (sito non raggiungibile ({type(error).__name__})): "
        "restano le date dell'ultimo invio riuscito"
    ]


def test_the_token_is_never_carried_to_another_address():
    for status in (301, 302, 307, 308):
        site = FakeSite(Answer(status, headers={"Location": "https://altrove.example/api/sync/casecal"}))
        state, waits = push(site)
        assert len(site.calls) == 1 and waits == [] and state.updated == []
        assert site.calls[0]["redirects"] is False and site.calls[0]["url"].startswith(URL)
        assert f"HTTP {status}" in state.warnings[0] and "altrove" not in state.warnings[0]


def test_a_site_without_its_own_token_says_so_and_is_not_asked_twice():
    site = FakeSite(Answer(503, {"error": "not_configured"}))
    state, waits = push(site)
    assert len(site.calls) == 1 and waits == []
    assert "CASECAL_SYNC_TOKEN" in state.warnings[0] and "HTTP 503" in state.warnings[0]
    # Any other 503 is a site that is unwell.
    site = FakeSite(Answer(503))
    state, waits = push(site)
    assert len(site.calls) == 2 and state.warnings[0].startswith("sito di prenotazione non aggiornato (HTTP 503)")


def test_refused_data_and_a_missing_page_are_told_apart():
    state, _ = push(FakeSite(Answer(400, {"error": "invalid", "detail": "properties[0].stays[3]: 2027-01-02 non valida"})))
    assert "HTTP 400" in state.warnings[0] and "2027" not in state.warnings[0] and "stays" not in state.warnings[0]
    state, _ = push(FakeSite(Answer(404)))
    assert "HTTP 404" in state.warnings[0] and "BOOKING_SITE_URL" in state.warnings[0]
    state, _ = push(FakeSite(Answer(418)))
    assert state.warnings == ["sito di prenotazione non aggiornato (HTTP 418): restano le date dell'ultimo invio riuscito"]


@pytest.mark.parametrize(
    "answer",
    [Answer(200), Answer(200, ["ok"]), Answer(200, {"ok": False, "properties": []}), Answer(200, {"ok": True}),
     Answer(200, {"ok": "true", "properties": [{"id": "santa"}]})],
)
def test_an_answer_that_is_not_the_sites_own_is_not_taken_for_a_yes(answer):
    site = FakeSite(answer)
    state, _ = push(site)
    assert len(site.calls) == 1 and state.updated == []
    assert state.warnings == ["sito di prenotazione: risposta inattesa, non è certo che le date siano arrivate"]


def test_a_house_the_site_does_not_know_is_reported():
    site = FakeSite(stored("santa", ignored=["vassena"]))
    state, _ = push(site)
    assert state.updated == ["santa"]
    assert state.warnings == ["il sito di prenotazione non conosce vassena: le date di queste case non vengono chiuse sul sito"]
    # Only the houses of this calendar are ever named: nothing is copied out of the answer.
    odd = Answer(200, {"ok": True, "ignored": ["<script>"], "properties": [{"id": "santa"}, {"id": "villa-di-un-altro"}, "?"]})
    state, _ = push(FakeSite(odd))
    assert state.updated == ["santa"] and "<script>" not in state.warnings[0] and "villa-di-un-altro" not in state.warnings[0]


def test_periods_held_back_are_said_to_be():
    family = log_read(period("santa", "2027-03-01", "2027-03-05"), **WOULD_NOT_OPEN)
    site = FakeSite()
    state, _ = push(site, family=family)
    assert state.updated == ["santa", "vassena"]  # the portals' nights went all the same
    assert all("family" not in row for row in json.loads(site.calls[0]["data"])["properties"])
    assert len(state.warnings) == 1 and "periodi della famiglia non inviati" in state.warnings[0]
    # A log that is not set up, or did not answer, has already been reported where it is read.
    state, _ = push(FakeSite(), family=NO_LOG)
    assert state.warnings == []


def test_an_invented_calendar_is_never_pushed():
    site = FakeSite()
    snapshot = demo_snapshot(NOW)
    # Even with a configuration that names the demo's own houses, each of them "read" in this run.
    config = Config(properties=tuple(PropertyConfig(id=prop.id, label=prop.label, env="DEMO") for prop in snapshot.properties))
    report = SyncReport(fresh=[prop.id for prop in snapshot.properties])
    assert build_payload(config, snapshot, report, NO_LOG, now=NOW)["properties"]  # there would be something to send
    state = push_availability(config, snapshot, report, NO_LOG, url=URL, token=TOKEN, now=NOW, session=site)
    assert site.calls == [] and state.warnings == [] and state.updated == []


def test_a_fault_of_any_other_kind_cannot_stop_the_calendar():
    class Broken:
        def post(self, *args, **kwargs):
            raise RuntimeError(f"cannot post to {URL} with {TOKEN}")

    state, _ = push(Broken())
    assert state.updated == []
    assert state.warnings[0].startswith("sito di prenotazione non aggiornato (RuntimeError")
    assert TOKEN not in state.warnings[0] and "prenotazioni.example" not in state.warnings[0]
    # Nor one the request library finds before sending anything.
    state, _ = push(FakeSite(requests.exceptions.InvalidHeader(f"bad header {TOKEN}")))
    assert "InvalidHeader" in state.warnings[0] and TOKEN not in state.warnings[0]


@pytest.mark.parametrize(
    "site",
    [
        FakeSite(),
        FakeSite(stored("santa", ignored=["vassena"])),
        FakeSite(Answer(401, {"error": "unauthorized"})),
        FakeSite(Answer(400, {"error": "invalid", "detail": "2027-01-02 a prenotazioni.example"})),
        FakeSite(Answer(302, headers={"Location": "https://prenotazioni.example/altrove"})),
        FakeSite(Answer(500, {"error": f"token {TOKEN} at https://prenotazioni.example"})),
        FakeSite(Answer(503, {"error": "not_configured"})),
        FakeSite(Answer(200, {"ok": False, "detail": "2027-03-01"})),
        FakeSite(requests.ConnectionError(f"HTTPSConnectionPool(host='prenotazioni.example'): {TOKEN}")),
        FakeSite(requests.TooManyRedirects("https://prenotazioni.example/api/sync/casecal")),
    ],
)
def test_nothing_of_the_address_the_token_the_dates_or_the_answer_reaches_the_log(site):
    family = log_read(period("santa", "2027-03-01", "2027-03-05"), **WOULD_NOT_OPEN)
    for state in (push(site)[0], push(site, family=family)[0], push(site, token="breve-1234")[0],
                  push(site, url="http://prenotazioni.example")[0], push(site, token=None)[0]):
        said = " ".join(state.warnings + state.updated)
        for private in (URL, "prenotazioni.example", "altrove", TOKEN, "breve-1234", "2027", "2026", "casa-al-mare", "casa-al-lago",
                        "Ermenegilda", "Airbnb", "detail", "unauthorized"):
            assert private not in said


def test_the_real_session_is_asked_not_to_follow_redirects(monkeypatch):
    # Through the request library itself, down to what would go on the wire.
    sent = []

    def send(self, request, **settings):
        sent.append((request, settings))
        response = requests.Response()
        response.status_code = 302
        response.headers["Location"] = "https://altrove.example/"
        response.request, response.url = request, request.url
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    monkeypatch.setattr(bookingsite.time, "sleep", lambda seconds: pytest.fail("a redirect is not worth a second try"))
    snapshot, report = the_run(house("santa", GUESTS), house("vassena"))
    state = push_availability(CONFIG, snapshot, report, NO_LOG, url=URL, token=TOKEN, now=NOW)
    (request, settings), = sent  # one request, to the site, and none to where it pointed
    assert request.method == "POST" and request.url == URL + ENDPOINT
    assert request.headers["Authorization"] == f"Bearer {TOKEN}" and request.headers["Content-Type"] == "application/json"
    assert settings["timeout"] == TIMEOUT_SECONDS
    assert state.updated == [] and "HTTP 302" in state.warnings[0]
