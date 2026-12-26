"""A stand-in for the public booking site, as far as the nightly job talks to it.

Like ``github_fake.py`` for GitHub: the tests never talk to the real site. It
takes what ``requests`` would be asked to post and answers with the statuses
and the shapes the site's own endpoint gives.
"""

# What the site calls the houses: names of its own, invented here like everything in the tests.
SLUGS = {"santa": "casa-al-mare", "vassena": "casa-al-lago"}


class Answer:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code, self._payload, self.headers = status, payload, dict(headers or {})

    def json(self):
        if self._payload is None:
            raise ValueError("no JSON here")
        return self._payload


def stored(*ids, ignored=()):
    """The site's answer when it has taken the nights of these houses."""
    return Answer(200, {"ok": True, "ignored": list(ignored),
                        "properties": [{"id": id, "slug": SLUGS[id], "krossbooking": 12, "famiglia": 4} for id in ids]})


class FakeSite:
    """A stand-in for the booking site: it answers in the order given, and keeps what it was sent."""

    def __init__(self, *answers):
        self.answers = list(answers) or [stored("santa", "vassena")]
        self.calls = []

    def post(self, url, data=None, headers=None, timeout=None, allow_redirects=True):
        self.calls.append({"url": url, "data": data, "headers": headers, "timeout": timeout, "redirects": allow_redirects})
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer
