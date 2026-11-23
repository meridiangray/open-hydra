# Mistakes already made

Each of these has happened. Each has a rule that prevents it.

## 1. Records and sources

| Mistake | What it did | Rule |
|---|---|---|
| A quote from a search snippet or browsing summary | Words the source never wrote | Read with `read_source` or `read_file`; quote that |
| Sourcing talk in `description` | Unreadable leads | Plain description; quotes in `notes` |
| Event text in `summary` | Deal pages with no text | `description` |
| An asset in an Event's `involved` | Red links | People and organizations only |
| An estimate in `amount` or `percentage` | False precision | Quote it in `notes` |
| A status word not in `vocabularies` | Shown raw; a former stake counted as current | Only listed words |
| A stake's history as several current records | Shares summing past 100% | An ended status on the earlier ones, when the source says it changed |
| A made-up entity ("a 747 and a Hawker", "his yacht") | Pages with no identity | Only named entities |
| One deal per holding when there were two | A sale missing from the asset's page | One Event per deal the source describes |

## 2. Places and trees

| Mistake | What it did | Rule |
|---|---|---|
| Coordinates on an entity's record | Identity mixed with geometry | `site` |
| An entry placed from its name or a nationality | Wrong places | Only a stated place |
| A city merged with its region | Wrong outline | Two places |
| A unit given a person's rank | A body drawn under a person | unit, branch or affiliate |

## 3. Enrich and labels

| Mistake | What it did | Rule |
|---|---|---|
| A Wikidata candidate taken because its name matched | The entry took a namesake's facts | Match on dates, parents, posts or country; else dismiss |
| A Wikidata label copied over the entry's title | A source's name replaced by Wikidata's | The title is what the entry's own source gives |
| Hiding an enrichment by its value | Another source's identical value hidden too | Hide by the apply's id from `enrichments` |
| Records stored under an H that was not published | The id moved on the next build | `publish` the H first |
| A label's fact with a source that does not state it | A false citation | `source` is a kept source of the entry's own records that states it |
| A name-matched badge or tag accepted | A namesake got the badge | Read the preview's reasons; judge on the record |

## 4. The archive itself

| Mistake | What it did | Rule |
|---|---|---|
| A server or POST pointed at someone's real archive | Their files rebuilt or changed | Work only in the archive you were given; test on a copy |
| A write retried in a loop while another session held the archive | Contention, a partial run | One retry, then tell the person |

## 5. Checking

| Mistake | What it did | Rule |
|---|---|---|
| Only warnings read from the readiness report | Growth in other findings missed | Compare every count with the baseline |
| A stale server taken for current | Old pages looked right | `wiki_serve`; trust `ok` |
| A step ticked "clean" without running its check | A false record of the work | Checked steps run their check when ticked |
