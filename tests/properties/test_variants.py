"""Permutation invariance of a declared edit across regeneration."""
from types import SimpleNamespace

from hypothesis import given, settings, strategies as st

from mutagenx import Event, Mutation, Trace, minimize_with_stats, verify_with_coverage


@settings(max_examples=45, deadline=None)
@given(order=st.permutations(("add", "drop", "mask", "swap")),
       chosen=st.sampled_from(("add", "drop", "mask", "swap")),
       strategy=st.sampled_from(("greedy", "ddmin")), repeats=st.integers(1, 4))
def test_variant_independent_of_order(order, chosen, strategy, repeats):
    seed = Trace((Event("a", "message"), Event("b", "message")))

    def generate(trace):
        for label in (order if len(trace.events) == 1 else sorted(order)):
            yield Mutation("text", "*", "same", trace.replace_event("a", text=label),
                           "Opaque token", variant=label)

    op = SimpleNamespace(name="text", generate=generate)
    skip = SimpleNamespace(name="text", generate=lambda t: (),
                           non_applicability_reason=lambda t: "no_token")

    def detector(t):
        return bool(t.events[0].text)

    results, coverage = verify_with_coverage(detector, seed, [skip, op] * repeats)
    assert [r["reason"] for r in coverage["operators"]] == ["no_token", None] * repeats
    assert coverage["generated_mutations"] == len(results) == repeats * 4
    original = next(r for r in results if r.mutation.trace.events[0].text == chosen)
    reduced, work = minimize_with_stats(detector, original, op, max_checks=1, strategy=strategy)
    assert reduced.original == Trace(seed.events[:1])
    assert reduced.mutation.trace.events[0].text == chosen
    assert work.generated_candidates == order.index(chosen) + 1
    assert work.evaluated_candidates == 1
