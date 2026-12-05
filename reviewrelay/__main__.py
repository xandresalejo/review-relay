"""Command line entry point.

    python -m reviewrelay serve [--fresh]   start the owner queue + website demo
    python -m reviewrelay sync FILE         load reviews from a JSON file (C1)
    python -m reviewrelay screen            run AI screening on Pending reviews
    python -m reviewrelay reminders         send 3-day reminder emails
    python -m reviewrelay evaluate          run the validation suite and write
                                            docs/validation-report.md
"""

from __future__ import annotations

import argparse
import secrets
import sys

from .config import Config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reviewrelay", description="Review Relay prototype")
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="start the web app")
    s.add_argument("--fresh", action="store_true", help="start with an empty database")
    y = sub.add_parser("sync", help="load reviews from a JSON file")
    y.add_argument("file")
    sub.add_parser("screen", help="screen Pending reviews")
    sub.add_parser("reminders", help="send reminder emails")
    e = sub.add_parser("evaluate", help="run validation and write the report")
    e.add_argument("--claude", action="store_true",
                   help="evaluate with the Claude screener (needs ANTHROPIC_API_KEY)")
    args = parser.parse_args(argv)

    cfg = Config.from_env()

    if args.cmd == "evaluate":
        from .evaluate import run
        return run(use_claude=args.claude)

    if args.cmd == "serve" and args.fresh:
        for p in (cfg.db_path, cfg.feed_path):
            if p.exists():
                p.unlink()

    from .service import ReviewRelay
    app = ReviewRelay(cfg)

    if args.cmd == "sync":
        print(app.sync_file(args.file))
    elif args.cmd == "screen":
        print(app.screen())
    elif args.cmd == "reminders":
        print(f"reminders sent for {app.send_reminders()} review(s)")
    elif args.cmd == "serve":
        from .web import make_server
        password = cfg.owner_password
        shown = "(the RR_OWNER_PASSWORD from your .env file)"
        if not password:
            password = secrets.token_urlsafe(9)
            shown = password
            print("No RR_OWNER_PASSWORD set, so a one-time password was generated for this run.")
        app.publish()
        server = make_server(app, password)
        url = f"http://{cfg.host}:{cfg.port}"
        print(f"\nReview Relay is running (AI mode: {cfg.ai_mode})")
        print(f"  Owner queue : {url}/queue")
        print(f"  Demo website: {url}/site")
        print(f"  Password    : {shown}")
        print("Press Ctrl+C to stop.\n")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")
        finally:
            server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
