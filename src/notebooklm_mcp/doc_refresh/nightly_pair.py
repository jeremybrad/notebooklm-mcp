"""Run only the root README and docs/product_map.md at one fetched main."""

from .nightly_readme import _main, _run


def run(args):
    if args.product_map_id == args.file_id:
        raise ValueError("Distinct originals required")
    return _run(
        args, {"README.md": args.file_id, "docs/product_map.md": args.product_map_id}
    )


def main(argv=None):
    return _main(argv, __doc__, run, pair=True)


if __name__ == "__main__":
    raise SystemExit(main())
