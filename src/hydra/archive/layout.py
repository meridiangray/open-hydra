"""
Single Source of Truth for Hydra V1 archive paths and layout formatting.
"""

import re

FORMAT_VERSION = 4

# Archive Root: what a person works in. Everything the build and review manage
# sits in one hidden folder, INTERNAL.
MANIFEST = "hydra.yaml"
INTERNAL = ".hydra"
SOURCES_DIR = f"{INTERNAL}/sources"
SOURCE_ENTRIES = f"{SOURCES_DIR}/entries"       # the sources records cite (Article, Document...): `sources` points here
SOURCE_COLLECTION = "sources/"                   # a source file's collection name: sources/<file name>
RESOURCES_DIR = f"{INTERNAL}/resources"       # icons and media that hints.yaml points at
MEDIA_DIR = f"{RESOURCES_DIR}/media"           # the folder backend of the media interface: <sha256>.<ext>, hydra/media/
MEDIA_UPLOADS = f"{MEDIA_DIR}/uploads.yaml"      # which upload came from where, keyed by the picture's sha256
SOURCE_FILES_DIR = f"{SOURCES_DIR}/files"      # captured source files, <collection>/...
UPSTREAM_DIR = f"{INTERNAL}/upstream"         # what outside places and items said when an entry took them: <namespace>/<key>.json (archive/upstream.py)
ARTICLES_DIR =f"{INTERNAL}/articles"         # D11: prose per entry, <H body>.md (sections, imported or own)
NOTES_DIR = f"{INTERNAL}/notes"                 # what an agent wrote about a source for the next one: <source id>.md (records/sourcenote.py)
ENRICH_DIR = f"{INTERNAL}/enrich"             # what Enrich wrote into each entry, <H body>.jsonl (enrich/enrichlog.py)

# Rarity (a judgement layer beside the records, apart from medals)
RARITY = f"{INTERNAL}/rarity.yaml"                 # how out of the ordinary an entity or claim is: {H id or record id: {level, by, run, reason, pages}} (rarity/layer.py)

# Clusters (a judged grouping of records that belong together; never an entity: no H id, no page)
CLUSTERS = f"{INTERNAL}/clusters.yaml"             # {clu-<body>: {label, members, anchor, basis, by, run, stale}} (clusters/layer.py)

# Authored Rules
RULES_DIR = f"{INTERNAL}/rules"
TASKS_DIR = f"{INTERNAL}/tasks"                    # tracked workflow tasks and signed-off claims (versioned in history)
WORKFLOWS_DIR = f"{INTERNAL}/workflows"            # archive-specific workflow overrides (YAML)
CONTEXTS_DIR = f"{INTERNAL}/contexts"              # archive-specific contexts: the brief a task runs under (YAML)
POSITIONS = f"{RULES_DIR}/positions.yaml"      # this archive's own positions
DEFAULT_POSITIONS = f"{RULES_DIR}/defaults/positions.yaml"   # the positions hydra ships
HINTS = f"{RULES_DIR}/hints.yaml"
ATLAS_STYLE = f"{RULES_DIR}/atlas-style.yaml"      # the archive's own Atlas classes, over the package's and the built-in ones (geo/atlasstyle.py)
BADGES = f"{RULES_DIR}/badges.yaml"              # the archive's derived-badge rules (wiki/badges.py), over the built-in ones
VOCABULARIES = f"{RULES_DIR}/vocabularies.yaml"   # the words a status or capacity takes, and what each means
CAPACITY = f"{RULES_DIR}/capacity.yaml"           # when an agent's office makes the client's interest theirs
KEYS = f"{RULES_DIR}/keys.yaml"                   # the namespaces of keys other systems give entities, and the primary one
STANDARDS = f"{RULES_DIR}/standards.yaml"         # what ISO code lists do not say: labels, demonyms, coded properties
GROUPS = f"{RULES_DIR}/groups.yaml"               # organizations whose members a page names as a group (a house, a party)
KINSHIP = f"{RULES_DIR}/kinship.yaml"             # what each Family word says: parent, child, sibling, spouse, gender
WIKIDATA = f"{RULES_DIR}/wikidata.yaml"           # which Wikidata properties fill which fields when an item is imported
SCOPE = f"{RULES_DIR}/scope.yaml"                # what the archive is about; the rest is context, not listed
GEO = f"{RULES_DIR}/geo.yaml"                     # geo link roles, what each type is expected to have, primary order
REVIEW_DIR = f"{INTERNAL}/review"         # written by review commands, not by hand
VERDICTS = f"{REVIEW_DIR}/verdicts.yaml"
PARAMS_DIR = f"{INTERNAL}/schema/params"                   # <Type>.param.yaml match/distinct/fold policy

# Schema (Types, Ontologies)
SCHEMA_DIR = f"{INTERNAL}/schema"
EXTENSIONS_DIR = f"{SCHEMA_DIR}/extensions"      # types hydra adds on top of FtM
ARTIFACT = f"{EXTENSIONS_DIR}/artifact.yaml"
COLLATE = f"{EXTENSIONS_DIR}/collate.yaml"
GEO_SCHEMA = f"{EXTENSIONS_DIR}/geo.yaml"          # Place, Feature, GeoLink
DIRECTION = f"{SCHEMA_DIR}/direction.yaml"      # which end of each relationship is the parent; which are sideways
FTM_DIR = f"{SCHEMA_DIR}/ftm"
WIKIDATA_LAYER = f"{SCHEMA_DIR}/wikidata"         # the Wikidata layer: P-codes and classes, applied after the model


# Collections (Data plane)
COLLECTIONS_DIR = "collections"
OLD_COLLECTIONS_MANIFEST = f"{COLLECTIONS_DIR}/manifest.json"   # format 2 only: `upgrade` reads it and deletes it

# Parsed Outputs (Derived JIT Tables)
PARSED_DIR = f"{INTERNAL}/parsed"
PARSED_YAML = f"{PARSED_DIR}/parsed.yaml"
BUILD_YAML = f"{PARSED_DIR}/build.yaml"
COLLECTIONS_LIST = f"{PARSED_DIR}/collections.json"   # derived: {collection: {file, prefix, records}}
READS = {"declared": f"{PARSED_DIR}/declared.json",    # the two reads a build writes, by the name `--read` takes
         "generic": f"{PARSED_DIR}/generic.json"}
CLAIMS_JSONL = f"{PARSED_DIR}/claims.jsonl"
IDENTICAL_JSONL = f"{PARSED_DIR}/identical.jsonl"
LEDGER_JSONL = f"{PARSED_DIR}/ledger.jsonl"
MEDIA_JSONL = f"{PARSED_DIR}/media.jsonl"          # derived: one row per media file (hydra/media/index.py)
CACHE_DIR = f"{INTERNAL}/cache"
RECORDS_JSONL = f"{CACHE_DIR}/records.jsonl"          # derived: one row per record, kept by the writes that change records (archive/recordindex.py)
RECORDS_META = f"{CACHE_DIR}/records.meta.json"      # derived: per collection its file, count, schemas, sources
UI_DIR = f"{INTERNAL}/ui"                         # a reader's own choices (wiki/favorites.py): not facts, not history, not in the build
FAVORITES = f"{UI_DIR}/favorites.json"            # the reader's favourite entities, by H body (wiki/pages/favorites.py)

# The retired snapshot store's folder: never tracked; upgrade removes it (history is git since 2026-12-04)
HISTORY_DIR = f"{INTERNAL}/history"

# Universe layer: a parallel layer beside the archive's own (see hydra/universe/)
UNIVERSE_DIR = "universe"
UNIVERSE_MANIFEST = f"{UNIVERSE_DIR}/universe.yaml"
CANON = f"{UNIVERSE_DIR}/canon.jsonl"                    # the H-table: written by review and publishing only
CHANGES = f"{UNIVERSE_DIR}/changes.jsonl"                # the H change log: one row per H-table row each save changes
UNIVERSE_VERDICTS = f"{UNIVERSE_DIR}/review/verdicts.yaml"
UNIVERSE_WIKI = f"{UNIVERSE_DIR}/wiki.yaml"              # the universe's own wiki config: over every member's
UNIVERSE_COLLECTIONS = f"{UNIVERSE_DIR}/collections"
UNIVERSE_MEMBERS = f"{UNIVERSE_DIR}/members"
UNIVERSE_PARSED = f"{UNIVERSE_DIR}/.parsed"              # what `universe build` writes, and all it writes
GEO_PARSED = f"{UNIVERSE_PARSED}/geo"                   # located.jsonl, features.geojson, findings.json
UNIVERSE_MEDIA = f"{UNIVERSE_PARSED}/media"             # the images the pages show: a media store, filled by the build


# The tracked set: what history records and what git tracks (archive/vcs.py writes .gitignore from these)
TRACKED_TOP = (MANIFEST, "wiki.yaml", COLLECTIONS_DIR, INTERNAL, UNIVERSE_DIR)
UNTRACKED = (PARSED_DIR + "/", CACHE_DIR + "/", HISTORY_DIR + "/",
             UNIVERSE_PARSED,      # no slash: also the `.parsed.new-<pid>` / `.parsed.old-<pid>` a killed swap leaves
             UI_DIR + "/")      # a reader's own choices: not authored facts
# (the vendored FtM schema, FTM_DIR, is tracked: a clone builds the same bytes; hydra.yaml pins it by its hash)
# the files git merges by their own rules (archive/recordmerge.py reads this; vcs.py writes it into .gitattributes). A pattern
# with no slash is that file name in any folder; the two paths marked are also questions.FILE and citations.PATH.
MERGE_PATTERNS = {f"{COLLECTIONS_DIR}/*.json": "collection",
                  f"{SOURCE_ENTRIES}/*.json": "collection",
                  "verdicts.yaml": "decisions",
                  CANON: "canon",
                  f"{REVIEW_DIR}/questions.yaml": "questions",       # questions.FILE
                  f"{SOURCES_DIR}/citations.jsonl": "citations",     # citations.PATH
                  MANIFEST: "manifest",
                  CHANGES: "changes"}
_IMAGES = ("png", "jpg", "jpeg", "gif", "webp", "tif", "tiff", "bmp")
# the Media zone: git keeps these through Git LFS (archive/vcs.py writes them into .gitattributes); the only place they are stated
MEDIA_PATTERNS = (f"{RESOURCES_DIR}/**", f"{SOURCE_FILES_DIR}/**/*.pdf",
                  *[f"{SOURCE_FILES_DIR}/**/*.{e}" for e in _IMAGES], f"{INTERNAL}/packages/vendor/**")   # vendored Bazaar packages
# what is rebuilt from a source file (a PDF's text and page index): not committed
DERIVED_FILES = (f"{SOURCE_FILES_DIR}/**/*.text.txt", f"{SOURCE_FILES_DIR}/**/*.index.json")
SKIP_PARTS = {"__pycache__"}
SKIP_FILES = re.compile(r"(\.bak$|\.part$|^write\.lock$|^\.hydra-activate$|^\.DS_Store$|\.calls\.jsonl$)")   # a task's call log is evidence of the run: an undo must never rewind it
