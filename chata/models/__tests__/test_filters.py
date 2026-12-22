from chata.system import estimate
from chata.models import hf
from chata.models.hf import ModelHit
from chata.system.__tests__.test_estimate import make_hw


def hit(name, params, downloads=0):
    return ModelHit(name, downloads, 0, params, "int4")


HITS = [hit("a", 8.0, 5), hit("b", 1.5, 4), hit("c", None, 3), hit("d", 30.0, 2), hit("e", 0.6, 1)]


def test_filter_keeps_range_and_unknown_sizes():
    assert [h.repo_id for h in hf.filter_hits(HITS, None, 8.0)] == ["a", "b", "c", "e"]
    assert [h.repo_id for h in hf.filter_hits(HITS, 1.0, 10.0)] == ["a", "b", "c"]
    assert [h.repo_id for h in hf.filter_hits(HITS, None, None)] == ["a", "b", "c", "d", "e"]


def test_unknown_sizes_can_be_hidden():
    assert [h.repo_id for h in hf.filter_hits(HITS, None, None, include_unknown=False)] == ["a", "b", "d", "e"]
    assert [h.repo_id for h in hf.filter_hits(HITS, None, 8.0, include_unknown=False)] == ["a", "b", "e"]


def test_sort_by_params_puts_unknown_last():
    assert [h.repo_id for h in hf.sort_by_params(HITS, descending=True)] == ["d", "a", "b", "e", "c"]
    assert [h.repo_id for h in hf.sort_by_params(HITS, descending=False)] == ["e", "b", "a", "d", "c"]


def test_default_size_is_comfortable_on_this_machine():
    strong = make_hw(ram=64.0, avail=56.0, bw=90.0)
    weak = make_hw(ram=8.0, avail=5.0, bw=25.0)
    big = estimate.comfortable_max_params(strong, estimate.best_capacity(strong), hf.PARAM_STEPS)
    small = estimate.comfortable_max_params(weak, estimate.best_capacity(weak), hf.PARAM_STEPS)
    assert big > small >= hf.PARAM_STEPS[0]
    cap = estimate.best_capacity(strong)
    assert estimate.fit_for(big * estimate.BYTES_PER_PARAM_INT4, cap, strong).verdict == estimate.Verdict.COMFORTABLE


def test_no_capacity_falls_back_to_the_smallest_step():
    assert estimate.comfortable_max_params(make_hw(), None, hf.PARAM_STEPS) == hf.PARAM_STEPS[0]
