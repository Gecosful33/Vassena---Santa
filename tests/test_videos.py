"""Use invented links throughout. No test contacts YouTube."""

import pytest
import requests

from casecal import videos


HOUSES = {"mare", "lago"}


@pytest.mark.parametrize("filename", [
    "Video.CSV", "video (1).csv", "VIDEO 2.csv", "video.csv.txt", "video.csv (2)",
    "copia di video.csv", "video", "download.csv", " video.csv ",
])
def test_a_renamed_download_can_still_be_used(filename):
    files = ["spese.xlsx", "casa.jpg", "regole.docx", "~$video.csv", "._video.csv", filename]
    assert videos.catalogue_name(files) == filename
    assert videos.catalogue_name(files + ["video.csv"]) == "video.csv"


def test_an_ambiguous_choice_does_not_guess_or_disclose_the_names():
    assert videos.catalogue_name(["video.mp4", "spese.xlsx", "nome.txt"]) is None
    assert videos.catalogue_name(["other.csv", "Video (3).csv"]) == "Video (3).csv"
    with pytest.raises(videos.VideoError) as fault:
        videos.catalogue_name(["private1.csv", "private2.csv"])
    assert "private" not in str(fault.value)


@pytest.mark.parametrize("link", [
    "https://youtube.com/shorts/TestVideo01",
    "https://www.youtube.com/shorts/TestVideo01/?si=ignore-me",
    "https://m.youtube.com/watch?list=abc&v=TestVideo01#start",
    "https://youtu.be/TestVideo01?t=2",
    "https://studio.youtube.com/video/TestVideo01/edit",
])
def test_only_the_youtube_id_is_kept(link):
    assert videos.youtube_id(link) == "TestVideo01"


@pytest.mark.parametrize("link", [
    "http://www.youtube.com/watch?v=TestVideo01",
    "https://youtube.com.example.org/shorts/TestVideo01",
    "https://youtube.com@example.org/shorts/TestVideo01",
    "https://www.youtube.com/watch?v=TestVideo01&v=TestVideo02",
    "https://[bad-url",
    "https://youtu.be/TestVideo01/other",
    "https://youtube.com/shorts/TestVideo0",
    "https://youtube.com/shorts/TestVideo001",
    "https://youtube.com/shorts/TestVideo0!",
    "javascript:alert(1)",
])
def test_bad_urls_cannot_be_used(link):
    assert videos.youtube_id(link) == ""


def test_spreadsheet_order_is_preserved_and_duplicates_are_per_house():
    data = (
        'Casa;Titolo;Link\r\n'
        ' MARE ;"Luce; ingresso";https://youtube.com/shorts/TestVideo01\r\n'
        'Lago;;https://youtu.be/TestVideo01\r\n'
        'mare;altra copia;https://youtu.be/TestVideo01\r\n\r\n'
        'Lago;  Come   si apre il cancello?  ;https://www.youtube.com/watch?v=a-B_3456789\r\n'
    ).encode("utf-8-sig")
    assert videos.parse_videos(data, HOUSES) == [
        {"house": "mare", "title": "Luce; ingresso", "id": "TestVideo01"},
        {"house": "lago", "title": "", "id": "TestVideo01"},
        {"house": "lago", "title": "Come si apre il cancello?", "id": "a-B_3456789"},
    ]
    assert videos.parse_videos(b'casa,titolo,link\nLago,"A, B",https://youtu.be/TestVideo01', HOUSES)[0]["title"] == "A, B"


@pytest.mark.parametrize("data", [
    b"Casa;Titolo;Link\n",
    b"Casa;Titolo;Link\nmare;Accensione;https://youtu.be/TestVideo01\nlago;Accensione\n",
    b"Casa;Titolo;Link\naltrove;Accensione;https://youtu.be/TestVideo01",
    b"Casa;Titolo;Link\nmare;Accensione;https://example.org/TestVideo01",
    b"Casa;Titolo;Link\nmare;\xff;https://youtu.be/TestVideo01",
    b'Casa;Titolo;Link\nmare;"Accensione;https://youtu.be/TestVideo01',
    b"Titolo;Link\nAccensione;https://youtu.be/TestVideo01",
    pytest.param(b" " * (videos.MAX_BYTES + 1), id="oversized-catalogue"),
])
def test_an_invalid_catalogue_is_rejected_as_a_whole_without_disclosing_it(data):
    with pytest.raises(videos.VideoError) as fault:
        videos.parse_videos(data, HOUSES)
    assert "TestVideo01" not in str(fault.value) and "Accensione" not in str(fault.value)


def test_titles_are_optional_and_only_missing_titles_are_looked_up(monkeypatch, capsys):
    rows = [{"house": "mare", "id": f"TestVideo0{i}", "title": ""} for i in range(1, 7)]
    rows[0]["title"] = "Dal file"
    rows.append({**rows[2], "house": "lago"})
    previous = [{"id": "TestVideo01", "title": "Prima"}, {"id": "TestVideo02", "title": "Già letto"}]
    calls = []

    def get(self, url, *, params, timeout, allow_redirects):
        assert url == "https://www.youtube.com/oembed" and params["format"] == "json"
        assert not allow_redirects and 0 < timeout <= 3
        calls.append(params["url"])
        if len(calls) == 3:
            raise requests.Timeout("private TestVideo05")
        response = requests.Response()
        response.status_code = 403 if len(calls) == 2 else 200
        response._content = b'{"title": "  Come  aprire  "}' if len(calls) == 1 else b'broken'
        return response

    monkeypatch.setattr(requests.Session, "get", get)
    videos.fill_titles(rows, previous)
    assert calls == [f"https://www.youtube.com/watch?v=TestVideo0{i}" for i in range(3, 7)]
    assert [row["title"] for row in rows] == ["Dal file", "Già letto", "Come aprire", "", "", "", "Come aprire"]
    assert capsys.readouterr() == ("", "")


def test_an_oembed_outage_cannot_hold_up_the_calendar_or_drop_a_link(monkeypatch):
    times = iter([0, 0, 15])
    monkeypatch.setattr(videos, "monotonic", lambda: next(times))
    calls = []

    def timeout(*args, **kwargs):
        calls.append(1)
        raise requests.Timeout

    monkeypatch.setattr(requests.Session, "get", timeout)
    rows = [{"house": "lago", "id": f"TestVideo0{i}", "title": ""} for i in (1, 2)]
    before = [row.copy() for row in rows]
    videos.fill_titles(rows, [])
    assert calls == [1] and rows == before
