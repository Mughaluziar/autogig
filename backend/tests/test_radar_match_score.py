"""The match score says how many of the searched skills a listing mentions; none means 0, not a floor."""
import pytest

from app.routers.radar import _match_score

NURSE = "Cardiac Group Education Instructor. Work with a native care team on design of patient apps."


@pytest.mark.parametrize("skills, text, score", [
    (["react"], NURSE, 0),                                     # nothing matches: no floor
    (["react", "next.js", "typescript"], NURSE, 0),
    (["react native"], NURSE, 0),                              # one word of a two-word skill is not the skill
    (["ui design"], NURSE, 0),
    (["react native"], "Senior React Native developer", 99),
    (["react"], "We build everything in React.", 99),          # a full stop is not part of the word
    (["next.js"], "Stack: Next.js.", 99),
    ([".net"], "Senior .NET engineer", 99),
    (["react", "next.js", "typescript"], "React developer", 33),
    (["react", "next.js"], "React and Next.js", 99),
])
def test_match_score(skills, text, score):
    assert _match_score(skills, text) == score


def test_without_skills_there_is_nothing_to_rank_by():
    assert _match_score([], NURSE) == 70
