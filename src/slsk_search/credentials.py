import getpass
import os
import sys
from dataclasses import dataclass

import keyring

KEYCHAIN_SERVICE = "slsk-search"


@dataclass(frozen=True, slots=True)
class Credentials:
    username: str
    password: str


class MissingCredentialsError(Exception):
    pass


def store_password(username: str, password: str) -> None:
    keyring.set_password(KEYCHAIN_SERVICE, username, password)


def stored_password(username: str) -> str | None:
    return keyring.get_password(KEYCHAIN_SERVICE, username) if username else None


def prompt(label: str, secret: bool) -> str:
    if not sys.stdin.isatty():
        raise MissingCredentialsError(f"No Soulseek {label} configured; run `slsk login`")

    return getpass.getpass(f"Soulseek {label}: ") if secret else input(f"Soulseek {label}: ")


def resolve_credentials(configured_username: str) -> Credentials:
    username = os.environ.get("SLSK_USERNAME") or configured_username or prompt("username", secret=False)
    password = os.environ.get("SLSK_PASSWORD") or stored_password(username) or prompt("password", secret=True)
    return Credentials(username, password)
