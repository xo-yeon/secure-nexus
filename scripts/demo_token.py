"""Issue a local synthetic demo token for the selected account."""

import argparse

from securenexus.config import get_settings
from securenexus.identity.auth import issue_dev_token


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("account", choices=("u_dev1", "u_hr1", "u_admin1", "u_audit1"))
    args = parser.parse_args()
    settings = get_settings()
    if settings.demo_mode != "fake":
        parser.error("Use the local fake demo environment.")
    print(issue_dev_token(args.account, "acme_games", settings.jwt_secret))


if __name__ == "__main__":
    main()
