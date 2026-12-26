"""Configuration: what is public lives in ``properties.toml``, the rest in secrets.

The repository is public, so the file only names the houses. Portal addresses,
usernames, passwords and the page's passphrase are read from the environment
(GitHub Actions secrets in production).
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from .devices import DEVICE_SECRETS, SOURCES

DEFAULT_CONFIG = "properties.toml"
_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,30}$")
_ENV_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,30}$")
_CLOCK_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")  # what Cloudflare R2 lets a bucket be called

DEFAULT_CHECK_IN = "15:00"
DEFAULT_CHECK_OUT = "11:00"

# Secrets the program can do without. FAMILY_LOG_TOKEN turns on the family's own
# entries (without it the page is read-only); OLD_FAMILY_PASSPHRASE is set for one
# run after the family passphrase has been changed, to carry those entries over;
# FAMILY_GROUPS names the families the entry form offers as fixed choices (the
# repository is public, so their names live in a secret and travel encrypted);
# OWNER_PASSPHRASE opened the figures when they had a passphrase of their own, and
# is read only to open a page that was published that way. The three COSTS_R2_*
# turn on the profit and loss: where the owner's spreadsheet of running costs is
# kept (a private Cloudflare R2 bucket) and the read-only key that fetches it.
# The houses' photos are kept beside that spreadsheet and need no setting of their own.
# COSTS_R2_URL may hold the Account ID alone when ``properties.toml`` names the bucket.
# The two BOOKING_SITE_* link the calendar to the public booking site: its address, and
# the token it accepts the houses' taken nights with (see bookingsite.py).
COSTS_SECRETS = ("COSTS_R2_URL", "COSTS_R2_ACCESS_KEY_ID", "COSTS_R2_SECRET_ACCESS_KEY")
BOOKING_SITE_SECRETS = ("BOOKING_SITE_URL", "BOOKING_SITE_TOKEN")
OPTIONAL_SECRETS = (
    "FAMILY_LOG_TOKEN", "OLD_FAMILY_PASSPHRASE", "FAMILY_GROUPS", "OWNER_PASSPHRASE", *COSTS_SECRETS,
    *DEVICE_SECRETS,  # the accounts of the heating and cooling apps, for the control panel
    *BOOKING_SITE_SECRETS,
)
GROUP_LIMIT, GROUP_NAME_LIMIT = 8, 40


class ConfigError(ValueError):
    """The configuration file or the environment is incomplete."""


@dataclass(frozen=True)
class ClimateConfig:
    """Heating or cooling of a house, as one of the makers' apps sees it."""

    source: str  # which app: a key of ``devices.SOURCES``
    label: str  # what the panel calls it, e.g. "Piano sopra"
    # Where one account holds units of more than one house: only those whose name contains this.
    only: str | None = None


@dataclass(frozen=True)
class LakeConfig:
    """The lake a house stands on, and the levels (cm above its zero) worth a warning."""

    name: str  # as laghi.net calls it, e.g. "Lago di Como"
    attention_cm: float
    alarm_cm: float


@dataclass(frozen=True)
class PropertyConfig:
    id: str
    label: str
    env: str  # prefix of the secrets: <env>_KB_URL, <env>_KB_USER, <env>_KB_PASS
    # House rules: guests arrive from check_in and leave by check_out (HH:MM, 24h).
    check_in: str = DEFAULT_CHECK_IN
    check_out: str = DEFAULT_CHECK_OUT
    # A booking the portal lists with every amount at zero is the owners' own stay,
    # entered by the manager: it is shown as blocked dates, not as guests.
    unpaid_is_own_use: bool = False
    # A specific portal label can also identify a joint stay by the two owners.
    own_use_label: str | None = None
    # The house's photo in the private bucket: the name of its file, where it is not
    # "<id>.jpg", and how far down the picture (percent from the top) the part to keep
    # in view is, for a photo that has to be cut to the page's shape.
    photo: str | None = None
    photo_focus: int = 50
    # The control panel (see status.py): the apps that run heating and cooling, what the
    # house's WiFi is called, and the lake to watch. A house may have none of them.
    climate: tuple[ClimateConfig, ...] = ()
    wifi: str | None = None
    lake: LakeConfig | None = None

    def secret_names(self) -> tuple[str, str, str]:
        return (f"{self.env}_KB_URL", f"{self.env}_KB_USER", f"{self.env}_KB_PASS")

    @property
    def unit_variable(self) -> str:
        return f"{self.env}_KB_UNIT"


@dataclass(frozen=True)
class PortalCredentials:
    base_url: str
    username: str
    password: str
    unit: str | None = None  # apartment name, only needed when an account holds several


@dataclass(frozen=True)
class Config:
    title: str = "Calendario case"
    timezone: str = "Europe/Rome"
    site_id: str = "casecal"
    note: str | None = None
    years_ahead: int = 1
    # Years already over that are still read, so that their closed accounts stay on the
    # page; and the first year worth reading at all, before which the houses were not let.
    years_back: int = 0
    first_year: int | None = None
    # The private bucket that holds the workbook of costs and the photos, for when
    # COSTS_R2_URL says which account it is and nothing else. A name is no secret:
    # reading the bucket takes the account and the keys.
    bucket: str | None = None
    properties: tuple[PropertyConfig, ...] = field(default_factory=tuple)


def _house_hours(path, where: str, entry: Mapping, check_in: str, check_out: str) -> tuple[str, str]:
    """Check-in and check-out time of a house, falling back to the given defaults."""
    check_in = str(entry.get("check_in", check_in))
    check_out = str(entry.get("check_out", check_out))
    for name, value in (("check_in", check_in), ("check_out", check_out)):
        if not _CLOCK_RE.match(value):
            raise ConfigError(f"{path}: {where}{name} deve essere un orario HH:MM, es. \"15:00\"")
    if not check_out < check_in:
        # Same-day turnovers rely on guests leaving before the next ones arrive.
        raise ConfigError(f"{path}: {where}check_out deve precedere check_in nella giornata")
    return check_in, check_out


def _photo(path, where: str, entry: Mapping) -> tuple[str | None, int]:
    """The name of the house's photo in the bucket, if it has one of its own, and where to cut around."""
    name = entry.get("photo")
    if name is not None and (not isinstance(name, str) or not name.strip() or "/" in name or len(name) > 200):
        raise ConfigError(f"{path}: {where}photo deve essere il nome di un file del bucket, senza cartelle")
    focus = entry.get("photo_focus", 50)
    if isinstance(focus, bool) or not isinstance(focus, int) or not 0 <= focus <= 100:
        raise ConfigError(f"{path}: {where}photo_focus deve essere un numero intero tra 0 (in alto) e 100 (in basso)")
    return (name.strip() if name else None), focus


def _panel(path, where: str, entry: Mapping) -> tuple[tuple[ClimateConfig, ...], str | None, LakeConfig | None]:
    """What the control panel shows of a house: its heating and cooling, its WiFi's name, its lake."""
    climate: list[ClimateConfig] = []
    listed = entry.get("climate", [])
    if not isinstance(listed, list) or len(listed) > 6:
        raise ConfigError(f"{path}: {where}climate deve essere un elenco (al più 6 voci)")
    for item in listed:
        source = item.get("source") if isinstance(item, dict) else None
        label = item.get("label") if isinstance(item, dict) else None
        only = item.get("only") if isinstance(item, dict) else None
        if source not in SOURCES:
            raise ConfigError(f"{path}: {where}climate: source deve essere uno tra {', '.join(sorted(SOURCES))}")
        if not isinstance(label, str) or not label.strip() or len(label) > 40:
            raise ConfigError(f"{path}: {where}climate: label è il nome mostrato nel pannello (al più 40 caratteri)")
        if only is not None and (not isinstance(only, str) or not only.strip() or len(only) > 60):
            raise ConfigError(f"{path}: {where}climate: only deve essere una parte del nome delle unità")
        climate.append(ClimateConfig(source=source, label=label.strip(), only=only.strip() if only else None))
    wifi = entry.get("wifi")
    if wifi is not None and (not isinstance(wifi, str) or not wifi.strip() or len(wifi) > 40):
        raise ConfigError(f"{path}: {where}wifi deve essere il nome della connessione (al più 40 caratteri)")
    lake = None
    raw = entry.get("lake")
    if raw is not None:
        def level(name: str) -> float:
            value = raw.get(name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not -100 <= value <= 500:
                raise ConfigError(f"{path}: {where}lake: {name} deve essere un'altezza in centimetri")
            return float(value)

        if not isinstance(raw, dict) or not isinstance(raw.get("name"), str) or not raw["name"].strip():
            raise ConfigError(f"{path}: {where}lake deve avere name, attention_cm e alarm_cm")
        lake = LakeConfig(name=raw["name"].strip(), attention_cm=level("attention_cm"), alarm_cm=level("alarm_cm"))
        if not lake.attention_cm < lake.alarm_cm:
            raise ConfigError(f"{path}: {where}lake: attention_cm deve essere più bassa di alarm_cm")
    return tuple(climate), (wifi.strip() if wifi else None), lake


def load_config(path: str | os.PathLike[str] = DEFAULT_CONFIG) -> Config:
    try:
        raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"file di configurazione non trovato: {path}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: TOML non valido ({exc})") from exc

    check_in, check_out = _house_hours(path, "", raw, DEFAULT_CHECK_IN, DEFAULT_CHECK_OUT)
    properties: list[PropertyConfig] = []
    seen: set[str] = set()
    for entry in raw.get("property", []):
        try:
            identity = dict(id=entry["id"], label=entry["label"], env=entry["env"])
        except KeyError as exc:
            raise ConfigError(f"{path}: a [[property]] manca il campo {exc.args[0]}") from exc
        hours = _house_hours(path, f"[[property]] {identity['id']}: ", entry, check_in, check_out)
        own_use = entry.get("unpaid_is_own_use", False)
        if not isinstance(own_use, bool):
            raise ConfigError(f"{path}: [[property]] {identity['id']}: unpaid_is_own_use deve essere true o false")
        label = entry.get("own_use_label")
        if label is not None and (not isinstance(label, str) or not label.strip() or len(label) > 80):
            raise ConfigError(f"{path}: [[property]] {identity['id']}: own_use_label deve essere un testo di 1–80 caratteri")
        photo, focus = _photo(path, f"[[property]] {identity['id']}: ", entry)
        climate, wifi, lake = _panel(path, f"[[property]] {identity['id']}: ", entry)
        prop = PropertyConfig(
            **identity, check_in=hours[0], check_out=hours[1], unpaid_is_own_use=own_use, photo=photo, photo_focus=focus,
            climate=climate, wifi=wifi, lake=lake, own_use_label=label.strip() if label else None,
        )
        if not _ID_RE.match(prop.id):
            raise ConfigError(f"{path}: id non valido {prop.id!r} (minuscole, cifre, trattini)")
        if not _ENV_RE.match(prop.env):
            raise ConfigError(f"{path}: env non valido {prop.env!r} (MAIUSCOLE, cifre, _)")
        if prop.id in seen:
            raise ConfigError(f"{path}: id duplicato {prop.id!r}")
        seen.add(prop.id)
        properties.append(prop)
    if not properties:
        raise ConfigError(f"{path}: nessuna [[property]] definita")

    years_ahead = int(raw.get("years_ahead", 1))
    if not 0 <= years_ahead <= 3:
        raise ConfigError(f"{path}: years_ahead deve essere tra 0 e 3")
    years_back = raw.get("years_back", 0)
    if isinstance(years_back, bool) or not isinstance(years_back, int) or not 0 <= years_back <= 5:
        raise ConfigError(f"{path}: years_back deve essere un numero intero tra 0 e 5")
    first_year = raw.get("first_year")
    if first_year is not None and (isinstance(first_year, bool) or not isinstance(first_year, int) or not 2000 <= first_year <= 2100):
        raise ConfigError(f"{path}: first_year deve essere un anno, es. 2026")
    bucket = raw.get("bucket")
    if bucket is not None and not (isinstance(bucket, str) and _BUCKET_RE.match(bucket)):
        raise ConfigError(
            f"{path}: bucket deve essere il nome di un bucket di Cloudflare R2 "
            "(da 3 a 63 caratteri: minuscole, cifre e trattini)"
        )

    return Config(
        title=str(raw.get("title", "Calendario case")),
        timezone=str(raw.get("timezone", "Europe/Rome")),
        site_id=str(raw.get("site_id") or os.environ.get("GITHUB_REPOSITORY") or "casecal"),
        note=raw.get("note") or None,
        years_ahead=years_ahead,
        years_back=years_back,
        first_year=first_year,
        bucket=bucket,
        properties=tuple(properties),
    )


def missing_secrets(config: Config, environ: Mapping[str, str]) -> list[str]:
    """Names (never values) of the secrets that are not set."""
    names = ["FAMILY_PASSPHRASE"]  # the one passphrase of the page
    for prop in config.properties:
        names.extend(prop.secret_names())
    return [name for name in names if not environ.get(name, "").strip()]


def family_groups(environ: Mapping[str, str]) -> tuple[list[str], list[str]]:
    """The families the entry form offers, from FAMILY_GROUPS, and what was wrong with it.

    Names are separated by semicolons or new lines. A value that cannot be used
    as written is trimmed rather than refused: a slip in an optional setting
    must not stop the calendar. The problems are worded without the names.
    """
    raw = environ.get("FAMILY_GROUPS", "")
    names: list[str] = []
    problems: list[str] = []
    for part in re.split(r"[;\n]", raw):
        name = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", part).split())
        if not name:
            continue
        if len(name) > GROUP_NAME_LIMIT:
            problems.append(f"FAMILY_GROUPS: un nome supera i {GROUP_NAME_LIMIT} caratteri ed è stato ignorato")
        elif name.casefold() in (known.casefold() for known in names):
            problems.append("FAMILY_GROUPS: un nome è ripetuto")
        elif len(names) == GROUP_LIMIT:
            problems.append(f"FAMILY_GROUPS: più di {GROUP_LIMIT} nomi, i successivi sono stati ignorati")
            break
        else:
            names.append(name)
    return names, problems


def credentials_for(prop: PropertyConfig, environ: Mapping[str, str]) -> PortalCredentials:
    url_name, user_name, pass_name = prop.secret_names()
    base_url = environ.get(url_name, "").strip().rstrip("/")
    if not base_url.startswith("https://"):
        raise ConfigError(f"{url_name} deve essere un indirizzo https://")
    return PortalCredentials(
        base_url=base_url,
        username=environ.get(user_name, "").strip(),
        password=environ.get(pass_name, ""),
        unit=environ.get(prop.unit_variable, "").strip() or None,
    )
