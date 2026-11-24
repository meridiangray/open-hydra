"""checks: read-only reviewers an agent can run over an archive while it works (hydra-docs plans/lag-check.md).

    graph.graph_metrics(root, scope=None) / graph.graph_delta(root, before, after=None)   the relationship graph
    rules.rule_check(root, records=None)                                                  records against the rule files
    values.value_check(root, records=None)                                                dates, amounts, names, basis words

Each returns {findings: [...], stale: bool, counted: {...}}; a finding is a plain dict
{check, severity ("error" | "warn"), entity (an H id, else a record id), records: [ids], rule or measure, what, fix}.
A graph finding also carries `entities` (the H ids it names, in order) and, from `graph_metrics`, `entity_records`
(H id -> the record ids behind it). `values.date_in_quote` is the public date-in-quote test.
They never write and never build: when the universe pages are not current they say `stale` instead.
"""
