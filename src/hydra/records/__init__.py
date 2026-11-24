"""Reading, shaping and asking about records. `ingest` (reading records, namespacing their ids), `recparse` (a
records file read into dicts), `entities` (what a reference names, strictly), `holders` (this process's holder name),
`collectionops` (shaping collections), `query` (the words `claims` and `node find` take), `claims` (where each value
came from), `articles` (an entry's prose), `importmap` (`import --map`), `stubs` (names that link to no record) and
`scope` (what an archive is about). Nothing is imported here, so no import cycle can start in this file."""
