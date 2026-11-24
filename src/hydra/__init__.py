"""hydra: an identity and hierarchy compiler over FtM records.

An archive directory in, `.hydra/parsed/*` out (build.py). See README.md and cli.md.

    build.py      the orchestrator
    schema/       FtM types, fields, words    archive/      the archive on disk: paths, files, packs, history
    ingest.py     parse records, prefix ids
    identity/     who is the same             structure/    who sits under whom
    review/       questions and answers       shape/        the tree and the read
    common.py, text.py                        shared helpers"""
__version__ = "0.0.1"
