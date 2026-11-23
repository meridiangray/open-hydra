"""hydra.geo — where entities are: places, geometries and the geo links between them.

    shapes    the geometry hydra needs (validity, bbox, centroid, distance, containment, simplify), no dependency
    conf      .hydra/rules/geo.yaml: geo link roles, each type's primary order, what is derived, reach
    located   the universe build step: every entity's geo links and primary geometry -> universe/.parsed/geo/
    query     reading that output: locate one entity, find what is within / near / containing, measure
    bind      writing: Feature and GeoLink records, and a person's choice of primary geometry

The schema is .hydra/schema/extensions/geo.yaml (Place, Feature, GeoLink); an archive made before it
gets it with `hydra-ctl defaults restore geo`.
"""
