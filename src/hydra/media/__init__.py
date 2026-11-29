"""media — pictures and other files an archive keeps, read and written only through one interface shaped like S3.

    store = media.archive_store(root)       # the archive's own folder: .hydra/resources/media/
    meta  = store.put(data, name="x.jpg")   # -> Meta(key=<sha256>, size, type, name)
    store.get(key)  store.head(key)  store.list()  store.delete(key)

Keys are the SHA-256 of the bytes. A second backend (an S3 bucket) is one more class with the same five calls.
`index` derives `.hydra/parsed/media.jsonl` from the files; `migrate` moves an older archive's media onto the store."""
from hydra.media.store import FolderStore, Meta, MediaStore, archive_store, derived_store, credit_of, name_of, resource_path, sha256_of  # noqa: F401
