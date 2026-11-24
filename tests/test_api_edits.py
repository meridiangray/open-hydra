"""test_api_edits.py: the I2c moves keep their old names (plans/imports.md I2c) and the moved pieces work on their own."""
from __future__ import annotations

import pytest

from hydra.api import answers, edits, geolinks, images, stubs, suggestions
from hydra.api.errors import IngestError


def test_old_names_are_the_moved_functions():
    from hydra_mcp import agent, core, geo, pipeline
    from hydra_mcp import suggestions as ms
    assert agent.answer is answers.answer
    assert agent.pin_upstream is edits.pin_upstream and agent.swap_source is edits.swap_source
    assert core.link_image is images.link_image and core.credit_sidecar is images.credit_sidecar
    assert geo.site is geolinks.site
    assert pipeline.graduate is stubs.graduate
    assert ms._run_tool is suggestions.run_tool


def test_credit_sidecar_maps_the_credit_keys():
    assert images.credit_sidecar(None) is None
    assert images.credit_sidecar({"author": "A", "licence": "CC0", "url": "https://x.org/p"}) == {
        "artist": "A", "licence": "CC0", "commons": "https://x.org/p"}
    with pytest.raises(IngestError):
        images.credit_sidecar({"url": "not a url"})
    with pytest.raises(IngestError):
        images.credit_sidecar({"colour": "red"})


def test_evidence_is_kept_and_removed(tmp_path):
    answers._keep_evidence(tmp_path, "end-x", "he left in 1990", "doc-1")
    assert answers._evidence(tmp_path)["end-x"] == {"quote": "he left in 1990", "source": "doc-1"}
    answers._keep_evidence(tmp_path, "end-x", None, None)
    assert "end-x" not in answers._evidence(tmp_path)


def test_run_tool_refuses_a_tool_it_does_not_run(tmp_path):
    with pytest.raises(IngestError):
        suggestions.run_tool(tmp_path, "no_such_tool", {})
