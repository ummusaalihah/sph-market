import argparse
import asyncio
import getpass

from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.modules.identity.bootstrap import bootstrap_owner


async def main() -> None:
    parser = argparse.ArgumentParser(description="Create the initial SPH Market owner.")
    parser.add_argument("--full-name", required=True)
    parser.add_argument("--username", required=True)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    password = getpass.getpass("Owner password: ")
    confirmation = getpass.getpass("Confirm owner password: ")
    if password != confirmation:
        raise SystemExit("Passwords do not match.")
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            await bootstrap_owner(
                session,
                full_name=args.full_name,
                username=args.username,
                email=args.email,
                password=password,
            )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
