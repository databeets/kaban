"""The workflow domain: the parser's rules, the two forms, the move rules."""

import copy
import json
from collections.abc import Callable
from itertools import permutations
from typing import Any

import pytest

from kaban.lanes import LANES
from kaban.models import InvalidValue
from kaban.workflow import (
    DEFAULT_WORKFLOW,
    LaneDef,
    MoveCheck,
    SkillRoute,
    Workflow,
    parse_workflow,
    workflow_data,
    workflow_json,
)
from tests.workflow_helpers import (
    amy,
    document_review,
    factory,
    incidents,
    personal,
    projects,
    reviews,
    writing,
)

Change = Callable[[dict[str, Any]], object]


def changed(change: Change) -> dict[str, Any]:
    """The document-review example with one change applied."""
    data = document_review()
    change(data)
    return data


def lane(data: dict[str, Any], slug: str) -> dict[str, Any]:
    found: dict[str, Any] = next(item for item in data["lanes"] if item["slug"] == slug)
    return found


def rename_drafted(data: dict[str, Any], slug: str) -> None:
    """Give the lane `drafted` another slug, also in `start` and its transition."""
    lane(data, "drafted")["slug"] = slug
    data["start"] = slug
    data["transitions"][0]["from"] = slug


def wide(count: int) -> dict[str, Any]:
    """A workflow of `count` lanes, the first with a 30-character slug."""
    first = "a" * 30
    lanes = [{"slug": first, "name": "First", "kind": "queue"}]
    lanes += [
        {"slug": f"lane-{index}", "name": f"Lane {index}", "kind": "queue"}
        for index in range(2, count)
    ]
    lanes.append({"slug": "last", "name": "Last", "kind": "done"})
    return {
        "start": first,
        "lanes": lanes,
        "transitions": [{"from": first, "to": "last", "by": ["owner"]}],
    }


def test_both_examples_parse() -> None:
    docs = parse_workflow(document_review())
    assert docs.start == "drafted"
    assert docs.slugs == (
        "drafted",
        "open-for-comment",
        "revising",
        "awaiting-decision",
        "decided",
    )
    build = parse_workflow(factory())
    assert build.slugs[:2] == ("backlog", "inbox")
    assert build.slugs[-1] == "archive"


def test_the_widest_workflow_is_accepted() -> None:
    assert len(parse_workflow(wide(20)).lanes) == 20


def test_left_out_keys_are_filled_in() -> None:
    small = {
        "start": "todo",
        "lanes": [
            {"slug": "todo", "name": "To do", "kind": "queue"},
            {"slug": "done", "name": "Done", "kind": "done"},
        ],
        "transitions": [{"from": "todo", "to": "done", "by": ["owner"]}],
    }
    assert workflow_json(parse_workflow(small)) == {
        "start": "todo",
        "lanes": [
            {
                "slug": "todo",
                "name": "To do",
                "kind": "queue",
                "display": "column",
                "skill": None,
                "runner": None,
                "skills_by_type": None,
            },
            {
                "slug": "done",
                "name": "Done",
                "kind": "done",
                "display": "column",
                "skill": None,
                "runner": None,
                "skills_by_type": None,
            },
        ],
        "transitions": [{"from": "todo", "to": "done", "by": ["owner"]}],
        "actors": {"owner": ["owner"], "dispatcher": ["dispatcher"]},
        "outcomes": {},
        "aging": {},
    }

    minimal = {
        "start": "todo",
        "lanes": [
            {"slug": "todo", "kind": "queue"},
            {"slug": "done", "kind": "done"},
        ],
    }
    parsed = parse_workflow(minimal)
    assert workflow_json(parsed) == {
        "start": "todo",
        "lanes": [
            {
                "slug": "todo",
                "name": "todo",
                "kind": "queue",
                "display": "column",
                "skill": None,
                "runner": None,
                "skills_by_type": None,
            },
            {
                "slug": "done",
                "name": "done",
                "kind": "done",
                "display": "column",
                "skill": None,
                "runner": None,
                "skills_by_type": None,
            },
        ],
        "transitions": [],
        "actors": {"owner": ["owner"], "dispatcher": ["dispatcher"]},
        "outcomes": {},
        "aging": {},
    }
    assert workflow_data(parsed) == minimal


def test_nulls_mean_left_out_where_the_request_form_allows_them() -> None:
    data = document_review()
    data["actors"] = {"owner": None, "dispatcher": ["d"]}
    lane(data, "drafted").update(
        name=None, display=None, skill=None, runner=None, skills_by_type=None
    )
    workflow = parse_workflow(data)
    assert workflow.owners == ("owner",) and workflow.dispatchers == ("d",)
    assert workflow.lanes[0].name == "drafted"
    assert workflow.lanes[0].display == "column"
    data["actors"] = None
    assert (parse_workflow(data).owners, parse_workflow(data).dispatchers) == (
        ("owner",),
        ("dispatcher",),
    )
    data["actors"] = {"owner": [], "dispatcher": []}
    explicit_empty = parse_workflow(data)
    assert (explicit_empty.owners, explicit_empty.dispatchers) == ((), ())
    assert workflow_data(explicit_empty)["actors"] == {"owner": [], "dispatcher": []}
    data["transitions"] = None
    assert parse_workflow(data).transitions == ()


# One refusal per rule, each naming the field at fault.
REFUSALS: list[tuple[str, Change, str]] = [
    ("empty definition", lambda d: d.clear(), "workflow.start"),
    ("unknown top key", lambda d: d.update(nudges={}), "workflow.nudges"),
    ("missing start", lambda d: d.pop("start"), "workflow.start"),
    ("missing lanes", lambda d: d.pop("lanes"), "workflow.lanes"),
    ("lanes not a list", lambda d: d.update(lanes={}), "lanes"),
    ("one lane", lambda d: d.update(lanes=d["lanes"][-1:]), "lanes"),
    ("lane not an object", lambda d: d["lanes"].append("x"), "lanes[5]"),
    ("lane without a slug", lambda d: lane(d, "revising").pop("slug"), "lanes[2].slug"),
    ("lane without a kind", lambda d: lane(d, "revising").pop("kind"), "lanes[2].kind"),
    (
        "unknown lane key, even null",
        lambda d: lane(d, "drafted").update(color=None),
        "lanes[0].color",
    ),
    (
        "unknown kind",
        lambda d: lane(d, "revising").update(kind="robot"),
        "lanes[2].kind",
    ),
    (
        "unknown display",
        lambda d: lane(d, "decided").update(display="hidden"),
        "lanes[4].display",
    ),
    (
        "name too long",
        lambda d: lane(d, "drafted").update(name="n" * 41),
        "lanes[0].name",
    ),
    ("blank name", lambda d: lane(d, "drafted").update(name="  "), "lanes[0].name"),
    ("empty name", lambda d: lane(d, "drafted").update(name=""), "lanes[0].name"),
    (
        "two-line name",
        lambda d: lane(d, "drafted").update(name="a\nb"),
        "lanes[0].name",
    ),
    ("name not a string", lambda d: lane(d, "drafted").update(name=3), "lanes[0].name"),
    (
        "skill too long",
        lambda d: lane(d, "revising").update(skill="s" * 101),
        "lanes[2].skill",
    ),
    (
        "empty runner",
        lambda d: lane(d, "revising").update(runner=""),
        "lanes[2].runner",
    ),
    ("underscore slug", lambda d: rename_drafted(d, "first_draft"), "lanes[0].slug"),
    ("reserved slug", lambda d: rename_drafted(d, "updated"), "lanes[0].slug"),
    ("one-letter slug", lambda d: rename_drafted(d, "d"), "lanes[0].slug"),
    ("31-letter slug", lambda d: rename_drafted(d, "d" * 31), "lanes[0].slug"),
    ("double hyphen", lambda d: rename_drafted(d, "first--draft"), "lanes[0].slug"),
    ("capital letter", lambda d: rename_drafted(d, "Drafted"), "lanes[0].slug"),
    ("leading digit", lambda d: rename_drafted(d, "1st"), "lanes[0].slug"),
    (
        "duplicate slug",
        lambda d: lane(d, "revising").update(slug="drafted"),
        "lanes[2]",
    ),
    ("no done lane", lambda d: lane(d, "decided").update(kind="queue"), "lanes"),
    ("start names no lane", lambda d: d.update(start="inbox"), "start"),
    ("start is done", lambda d: d.update(start="decided"), "start"),
    ("start not a string", lambda d: d.update(start=["drafted"]), "start"),
    ("transitions not a list", lambda d: d.update(transitions={}), "transitions"),
    (
        "transition to a missing lane",
        lambda d: d["transitions"].append(
            {"from": "drafted", "to": "published", "by": ["owner"]}
        ),
        "transitions[6].to",
    ),
    (
        "transition from a missing lane",
        lambda d: d["transitions"].append(
            {"from": "published", "to": "drafted", "by": ["owner"]}
        ),
        "transitions[6].from",
    ),
    (
        "previous lane as a source",
        lambda d: d["transitions"].append(
            {"from": "@previous", "to": "decided", "by": ["owner"]}
        ),
        "transitions[6].from",
    ),
    (
        "to its own lane",
        lambda d: d["transitions"].append(
            {"from": "drafted", "to": "drafted", "by": ["owner"]}
        ),
        "transitions[6]",
    ),
    (
        "repeated pair",
        lambda d: d["transitions"].append(
            {"from": "drafted", "to": "open-for-comment", "by": ["dispatcher"]}
        ),
        "transitions[6]",
    ),
    (
        "unknown actor kind",
        lambda d: d["transitions"][0].update(by=["reviewer"]),
        "transitions[0].by[0]",
    ),
    ("empty by", lambda d: d["transitions"][0].update(by=[]), "transitions[0].by"),
    (
        "repeated kind in by",
        lambda d: d["transitions"][0].update(by=["owner", "owner"]),
        "transitions[0].by",
    ),
    (
        "by not a list",
        lambda d: d["transitions"][0].update(by="owner"),
        "transitions[0].by",
    ),
    (
        "unknown transition key",
        lambda d: d["transitions"][0].update(when="always"),
        "transitions[0].when",
    ),
    (
        "transition without by",
        lambda d: d["transitions"][0].pop("by"),
        "transitions[0].by",
    ),
    (
        "too many transitions",
        lambda d: d.update(
            transitions=[
                {"from": "*", "to": slug, "by": [kind]}
                for slug in ("drafted", "revising")
                for kind in ("owner", "agent")
            ]
            * 51
        ),
        "transitions",
    ),
    (
        "agent names listed",
        lambda d: d.update(actors={"owner": ["owner"], "agent": ["writer"]}),
        "actors.agent",
    ),
    (
        "a name under two kinds",
        lambda d: d.update(actors={"owner": ["owner"], "dispatcher": ["owner"]}),
        "actors.dispatcher",
    ),
    (
        "a name twice in one kind",
        lambda d: d.update(actors={"owner": ["owner", "owner"]}),
        "actors.owner",
    ),
    (
        "blank actor name",
        lambda d: d.update(actors={"owner": [" "]}),
        "actors.owner[0]",
    ),
    (
        "too many names",
        lambda d: d.update(actors={"owner": [f"o{n}" for n in range(51)]}),
        "actors.owner",
    ),
    ("actors not an object", lambda d: d.update(actors=["owner"]), "actors"),
    (
        "actor list not a list",
        lambda d: d.update(actors={"owner": "owner"}),
        "actors.owner",
    ),
]


@pytest.mark.parametrize(
    ("change", "path"),
    [(change, path) for _, change, path in REFUSALS],
    ids=[name for name, _, _ in REFUSALS],
)
def test_each_rule_refuses_and_names_the_field(change: Change, path: str) -> None:
    with pytest.raises(InvalidValue) as refused:
        parse_workflow(changed(change))
    # Every path starts at the definition itself, as in "workflow.lanes[2].kind".
    expected = path if path.startswith("workflow") else f"workflow.{path}"
    assert str(refused.value).startswith(expected), str(refused.value)


def test_too_many_lanes() -> None:
    data = wide(20)
    data["lanes"].insert(1, {"slug": "extra", "name": "Extra", "kind": "queue"})
    with pytest.raises(InvalidValue, match=r"^workflow\.lanes"):
        parse_workflow(data)


@pytest.mark.parametrize("data", [None, [], "workflow", 3])
def test_a_definition_must_be_an_object(data: object) -> None:
    with pytest.raises(InvalidValue, match="^workflow must be an object"):
        parse_workflow(data)


def test_limits_are_inclusive() -> None:
    data = document_review()
    lane(data, "drafted")["name"] = "n" * 40
    lane(data, "revising")["skill"] = "s" * 100
    data["actors"] = {"owner": [f"o{n}" for n in range(50)]}
    parse_workflow(data)
    many = wide(20)
    slugs = parse_workflow(many).slugs
    many["transitions"] = [
        {"from": source, "to": target, "by": ["owner"]}
        for source in slugs
        for target in slugs
        if source != target
    ][:200]
    assert len(parse_workflow(many).transitions) == 200


# The two forms


@pytest.mark.parametrize(
    "workflow",
    [
        parse_workflow(document_review()),
        parse_workflow(factory()),
        parse_workflow(amy()),
        parse_workflow(reviews()),
        parse_workflow(writing()),
        parse_workflow(incidents()),
        parse_workflow(projects()),
        parse_workflow(personal()),
        DEFAULT_WORKFLOW,
    ],
    ids=[
        "document-review",
        "factory",
        "amy",
        "reviews",
        "writing",
        "incidents",
        "projects",
        "personal",
        "default",
    ],
)
def test_request_form_round_trips(workflow: Workflow) -> None:
    assert parse_workflow(workflow_data(workflow)) == workflow
    assert parse_workflow(workflow_json(workflow)) == workflow


def test_request_form_leaves_out_what_is_unset() -> None:
    data = workflow_data(parse_workflow(document_review()))
    assert data["lanes"][0] == {"slug": "drafted", "name": "Drafted", "kind": "queue"}
    assert data["lanes"][4]["display"] == "rail"
    assert "actors" not in data
    small = workflow_data(parse_workflow(wide(2)))
    assert "actors" not in small
    one_list = document_review()
    one_list["actors"] = {"dispatcher": ["d"]}
    assert workflow_data(parse_workflow(one_list))["actors"] == {"dispatcher": ["d"]}
    slug_named = {
        "start": "inbox",
        "lanes": [{"slug": "inbox", "kind": "queue"}, {"slug": "done", "kind": "done"}],
    }
    assert workflow_data(parse_workflow(slug_named)) == slug_named


def test_full_form_has_every_key() -> None:
    full = workflow_json(parse_workflow(wide(2)))
    assert set(full) == {
        "start",
        "lanes",
        "transitions",
        "actors",
        "outcomes",
        "aging",
    }
    for item in full["lanes"]:
        assert set(item) == {
            "slug",
            "name",
            "kind",
            "display",
            "skill",
            "runner",
            "skills_by_type",
        }
        assert (
            item["display"],
            item["skill"],
            item["runner"],
            item["skills_by_type"],
        ) == (
            "column",
            None,
            None,
            None,
        )
    assert full["actors"] == {"owner": ["owner"], "dispatcher": ["dispatcher"]}
    assert set(full["transitions"][0]) == {"from", "to", "by"}


def test_lane_fields_are_returned_as_given() -> None:
    full = workflow_json(parse_workflow(document_review()))
    assert full["lanes"][2] == {
        "slug": "revising",
        "name": "Revising",
        "kind": "agent",
        "display": "column",
        "skill": "revise-document",
        "runner": "writer",
        "skills_by_type": None,
    }


def test_the_parser_does_not_change_its_input() -> None:
    data = document_review()
    before = copy.deepcopy(data)
    parse_workflow(data)
    assert data == before


# Actor kinds and moves


def test_actor_names_match_exactly() -> None:
    docs = parse_workflow(document_review())
    assert docs.actor_kind("owner") == "owner"
    assert docs.actor_kind("dispatcher") == "dispatcher"
    for name in ("Owner", "owner ", "agent:writer", "OWNER", "dispatcher2"):
        assert docs.actor_kind(name) == "agent"


def test_moves_of_the_document_review_example() -> None:
    docs = parse_workflow(document_review())
    assert docs.check_move("drafted", "open-for-comment", None, "owner") is (
        MoveCheck.ALLOWED
    )
    assert docs.check_move("drafted", "open-for-comment", None, "agent") is (
        MoveCheck.WRONG_KIND
    )
    assert docs.check_move("awaiting-decision", "decided", None, "dispatcher") is (
        MoveCheck.WRONG_KIND
    )


def test_no_transition_wins_over_the_wrong_kind() -> None:
    docs = parse_workflow(document_review())
    assert docs.check_move("drafted", "decided", None, "owner") is MoveCheck.ALLOWED
    for kind in ("dispatcher", "agent"):
        assert docs.check_move("drafted", "decided", None, kind) is (
            MoveCheck.NO_TRANSITION
        )
    assert docs.check_move("drafted", "nowhere", None, "owner") is (
        MoveCheck.NO_TRANSITION
    )


def test_every_lane_as_source_and_as_target() -> None:
    build = parse_workflow(factory())
    # `"*"` to archive by the owner: from a lane with no explicit row to archive.
    assert build.check_move("propose", "archive", None, "owner") is MoveCheck.ALLOWED
    assert build.check_move("propose", "archive", None, "dispatcher") is (
        MoveCheck.WRONG_KIND
    )
    anywhere = document_review()
    anywhere["transitions"] = [{"from": "drafted", "to": "*", "by": ["agent"]}]
    workflow = parse_workflow(anywhere)
    assert workflow.check_move("drafted", "decided", None, "agent") is MoveCheck.ALLOWED
    assert workflow.check_move("revising", "decided", None, "agent") is (
        MoveCheck.NO_TRANSITION
    )


def test_back_to_the_previous_lane() -> None:
    build = parse_workflow(factory())
    # Owner can always move between any two valid lanes regardless of previous_lane.
    for prev in ("implement", "propose", None):
        assert build.check_move("needs-input", "implement", prev, "owner") is (
            MoveCheck.ALLOWED
        )
    assert build.check_move("needs-input", "implement", "implement", "dispatcher") is (
        MoveCheck.WRONG_KIND
    )
    # Non-owners follow @previous strictly when configured for them.
    data = factory()
    data["transitions"].append(
        {"from": "needs-input", "to": "@previous", "by": ["agent"]}
    )
    with_agent_return = parse_workflow(
        {
            **data,
            "transitions": [
                r
                for r in data["transitions"]
                if (r["from"], r["to"]) != ("needs-input", "@previous")
            ]
            + [{"from": "needs-input", "to": "@previous", "by": ["agent"]}],
        }
    )
    assert (
        with_agent_return.check_move("needs-input", "implement", "implement", "agent")
        is MoveCheck.ALLOWED
    )
    assert (
        with_agent_return.check_move("needs-input", "implement", "propose", "agent")
        is MoveCheck.NO_TRANSITION
    )
    assert with_agent_return.check_move("needs-input", "implement", None, "agent") is (
        MoveCheck.NO_TRANSITION
    )
    # Explicit backwards and wildcard rows apply regardless of previous_lane.
    for target in ("backlog", "inbox", "propose", "archive"):
        assert build.check_move("needs-input", target, "propose", "owner") is (
            MoveCheck.ALLOWED
        )


def test_any_matching_row_listing_the_kind_allows_the_move() -> None:
    data = document_review()
    data["transitions"] = [
        {"from": "drafted", "to": "decided", "by": ["owner"]},
        {"from": "*", "to": "decided", "by": ["agent"]},
    ]
    workflow = parse_workflow(data)
    assert workflow.check_move("drafted", "decided", None, "agent") is MoveCheck.ALLOWED
    assert workflow.check_move("drafted", "decided", None, "dispatcher") is (
        MoveCheck.WRONG_KIND
    )


# The default workflow

DEFAULT_IN_FULL = json.loads(
    '{"start": "inbox", "lanes": [{"slug": "backlog", "name": "Backlog",'
    ' "kind": "queue", "display": "rail", "skill": null, "runner": null,'
    ' "skills_by_type": null},'
    ' {"slug": "inbox", "name": "Inbox", "kind": "queue", "display": "column",'
    ' "skill": null, "runner": null, "skills_by_type": null},'
    ' {"slug": "propose", "name": "Propose",'
    ' "kind": "agent", "display": "column", "skill": null, "runner": null,'
    ' "skills_by_type": null},'
    ' {"slug": "approve", "name": "Approve", "kind": "gate", "display": "column",'
    ' "skill": null, "runner": null, "skills_by_type": null},'
    ' {"slug": "implement", "name": "Implement",'
    ' "kind": "agent", "display": "column", "skill": null, "runner": null,'
    ' "skills_by_type": null},'
    ' {"slug": "verify", "name": "Verify", "kind": "gate", "display": "column",'
    ' "skill": null, "runner": null, "skills_by_type": null},'
    ' {"slug": "needs-input", "name":'
    ' "Needs input", "kind": "gate", "display": "column", "skill": null,'
    ' "runner": null, "skills_by_type": null},'
    ' {"slug": "archive", "name": "Archive", "kind": "done",'
    ' "display": "rail", "skill": null, "runner": null, "skills_by_type": null}],'
    ' "transitions":'
    ' [{"from": "*", "to": "*", "by": ["owner", "dispatcher", "agent"]}],'
    ' "actors": {"owner": ["owner"], "dispatcher": ["dispatcher"]},'
    ' "outcomes": {}, "aging": {}}'
)


def test_default_workflow_in_full() -> None:
    assert workflow_json(DEFAULT_WORKFLOW) == DEFAULT_IN_FULL
    assert DEFAULT_WORKFLOW.slugs == LANES


@pytest.mark.parametrize("actor", ["owner", "dispatcher", "agent:x", "Owner"])
def test_default_workflow_allows_every_move_to_every_actor(actor: str) -> None:
    kind = DEFAULT_WORKFLOW.actor_kind(actor)
    for lane_from, lane_to in permutations(LANES, 2):
        for previous in (None, *LANES):
            check = DEFAULT_WORKFLOW.check_move(lane_from, lane_to, previous, kind)
            assert check is MoveCheck.ALLOWED, (lane_from, lane_to, actor)


# The example files


def test_example_files_parse_cleanly() -> None:
    docs = parse_workflow(document_review())
    assert docs.slugs == (
        "drafted",
        "open-for-comment",
        "revising",
        "awaiting-decision",
        "decided",
    )
    build = parse_workflow(factory())
    assert build.slugs == (
        "backlog",
        "inbox",
        "propose",
        "approve",
        "implement",
        "verify",
        "land",
        "needs-input",
        "archive",
    )
    assert [lane.display for lane in build.lanes].count("rail") == 2


def test_factory_land_lane_transitions_and_outcomes() -> None:
    build = parse_workflow(factory())
    land = build.lane("land")
    assert land is not None
    assert (land.name, land.kind, land.display, land.skill, land.runner) == (
        "Land",
        "agent",
        "column",
        "kaban-land",
        "lander",
    )
    # Verify -> Land is owner-only.
    assert build.check_move("verify", "land", "implement", "owner") is MoveCheck.ALLOWED
    assert build.check_move("verify", "land", "implement", "dispatcher") is (
        MoveCheck.WRONG_KIND
    )
    assert build.check_move("verify", "land", "implement", "agent") is (
        MoveCheck.WRONG_KIND
    )
    # Verify -> Archive stays allowed for owner via wildcard.
    assert build.check_move("verify", "archive", "implement", "owner") is (
        MoveCheck.ALLOWED
    )
    # Land -> Archive / Needs input by dispatcher; owner moves anywhere.
    assert build.check_move("land", "archive", "verify", "dispatcher") is (
        MoveCheck.ALLOWED
    )
    assert build.check_move("land", "archive", "verify", "owner") is MoveCheck.ALLOWED
    assert build.check_move("land", "archive", "verify", "agent") is (
        MoveCheck.WRONG_KIND
    )
    assert build.check_move("land", "needs-input", "verify", "dispatcher") is (
        MoveCheck.ALLOWED
    )
    assert build.check_move("land", "needs-input", "verify", "owner") is (
        MoveCheck.ALLOWED
    )
    for target in ("verify", "implement", "backlog", "inbox"):
        assert build.check_move("land", target, "verify", "owner") is MoveCheck.ALLOWED
    assert build.check_move("land", "verify", "verify", "dispatcher") is (
        MoveCheck.WRONG_KIND
    )
    assert build.check_move("land", "implement", "verify", "dispatcher") is (
        MoveCheck.WRONG_KIND
    )
    # Owner can return anywhere from Needs input regardless of previous_lane.
    assert build.check_move("needs-input", "land", "land", "owner") is MoveCheck.ALLOWED
    assert build.check_move("needs-input", "land", "propose", "owner") is (
        MoveCheck.ALLOWED
    )
    assert workflow_json(build)["outcomes"]["land"] == {
        "done": "archive",
        "needs-input": "needs-input",
        "failed": "needs-input",
    }


def test_amy_workflow_transitions_and_outcomes() -> None:
    wf = parse_workflow(amy())
    assert wf.start == "inbox"
    assert wf.slugs == ("later", "inbox", "process", "done")
    process = wf.lane("process")
    assert process is not None
    assert (process.kind, process.skill, process.runner) == (
        "agent",
        "amy-process",
        "amy-worker",
    )
    assert process.skills_by_type == (
        ("slack-amy", SkillRoute("amy-slack-intake")),
        ("duty:*", SkillRoute("amy-ritual")),
    )
    assert process.resolve_skill_runner("slack-amy") == (
        "amy-slack-intake",
        "amy-worker",
    )
    assert process.resolve_skill_runner("duty:morning") == (
        "amy-ritual",
        "amy-worker",
    )
    assert process.resolve_skill_runner("change") == ("amy-process", "amy-worker")
    assert process.resolve_skill_runner(None) == ("amy-process", "amy-worker")
    assert [lane.slug for lane in wf.lanes if lane.display == "rail"] == [
        "later",
        "done",
    ]
    # Owner and interactive agents queue process from inbox; owner queues from
    # later; dispatcher moves completed work from process to done.
    agent_kind = wf.actor_kind("agent:interactive")
    assert agent_kind == "agent"
    assert wf.actor_kind("agent") == "agent"
    assert wf.check_move("inbox", "process", None, "owner") is MoveCheck.ALLOWED
    assert wf.check_move("inbox", "process", None, agent_kind) is MoveCheck.ALLOWED
    assert wf.check_move("inbox", "process", None, "dispatcher") is (
        MoveCheck.WRONG_KIND
    )
    assert wf.check_move("later", "process", None, "owner") is MoveCheck.ALLOWED
    assert wf.check_move("later", "process", None, agent_kind) is MoveCheck.WRONG_KIND
    assert wf.check_move("process", "done", "inbox", "dispatcher") is MoveCheck.ALLOWED
    assert wf.check_move("process", "done", "inbox", "owner") is MoveCheck.ALLOWED
    assert wf.check_move("process", "done", "inbox", agent_kind) is (
        MoveCheck.WRONG_KIND
    )
    assert wf.check_move("process", "inbox", "inbox", "owner") is MoveCheck.ALLOWED
    assert wf.check_move("process", "later", "inbox", "owner") is MoveCheck.ALLOWED
    assert wf.check_move("process", "inbox", "inbox", "dispatcher") is (
        MoveCheck.WRONG_KIND
    )
    assert workflow_json(wf)["outcomes"] == {
        "process": {
            "done": "done",
            "needs-input": None,
            "failed": None,
        }
    }
    assert wf.target("process", "done") == "done"
    assert wf.target("process", "needs-input") is None
    assert wf.target("process", "failed") is None
    assert wf.target("inbox", "done") is None


def test_reviews_workflow_chained_outcomes_and_transitions() -> None:
    wf = parse_workflow(reviews())
    assert wf.start == "inbox"
    assert wf.slugs == (
        "backlog",
        "inbox",
        "brief",
        "critique",
        "review",
        "waiting",
        "needs-input",
        "done",
    )
    assert [lane.slug for lane in wf.lanes if lane.display == "rail"] == [
        "backlog",
        "done",
    ]
    brief = wf.lane("brief")
    critique = wf.lane("critique")
    assert brief is not None and critique is not None
    assert (brief.skill, brief.runner) == ("review-brief", "context-analyst")
    assert (critique.skill, critique.runner) == ("review-critique", "context-analyst")
    # Chained agent outcomes: brief -> critique -> review (dispatcher-only).
    outcomes = workflow_json(wf)["outcomes"]
    assert outcomes["brief"]["done"] == "critique"
    assert outcomes["critique"]["done"] == "review"
    assert wf.check_move("brief", "critique", "inbox", "dispatcher") is (
        MoveCheck.ALLOWED
    )
    assert wf.check_move("brief", "critique", "inbox", "owner") is MoveCheck.ALLOWED
    assert wf.check_move("brief", "critique", "inbox", "agent") is MoveCheck.WRONG_KIND
    assert wf.check_move("critique", "review", "brief", "dispatcher") is (
        MoveCheck.ALLOWED
    )
    assert wf.check_move("critique", "review", "brief", "owner") is MoveCheck.ALLOWED
    assert wf.check_move("critique", "review", "brief", "agent") is MoveCheck.WRONG_KIND
    # Owner can pull back, send to waiting, or return from needs-input.
    assert wf.check_move("critique", "brief", "brief", "owner") is MoveCheck.ALLOWED
    assert wf.check_move("review", "waiting", "critique", "owner") is MoveCheck.ALLOWED
    assert wf.check_move("waiting", "critique", "review", "owner") is MoveCheck.ALLOWED
    assert (
        wf.check_move("needs-input", "critique", "critique", "owner")
        is MoveCheck.ALLOWED
    )
    assert (
        wf.check_move("needs-input", "brief", "critique", "owner") is MoveCheck.ALLOWED
    )


def test_writing_workflow_chained_outcomes_and_transitions() -> None:
    wf = parse_workflow(writing())
    assert wf.start == "ideas"
    assert wf.slugs == (
        "ideas",
        "scaffold",
        "red-team",
        "refine",
        "translate",
        "needs-input",
        "done",
    )
    assert [lane.slug for lane in wf.lanes if lane.display == "rail"] == [
        "ideas",
        "done",
    ]
    # Chained agent outcomes: scaffold -> red-team -> refine, then translate -> done.
    outcomes = workflow_json(wf)["outcomes"]
    assert outcomes == {
        "scaffold": {
            "done": "red-team",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
        "red-team": {
            "done": "refine",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
        "translate": {
            "done": "done",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
    }
    assert wf.check_move("ideas", "scaffold", None, "owner") is MoveCheck.ALLOWED
    assert (
        wf.check_move("scaffold", "red-team", "ideas", "dispatcher")
        is MoveCheck.ALLOWED
    )
    assert (
        wf.check_move("scaffold", "red-team", "ideas", "owner") is MoveCheck.ALLOWED
    )
    assert (
        wf.check_move("scaffold", "red-team", "ideas", "agent") is MoveCheck.WRONG_KIND
    )
    assert (
        wf.check_move("red-team", "refine", "scaffold", "dispatcher")
        is MoveCheck.ALLOWED
    )
    assert wf.check_move("refine", "translate", "red-team", "owner") is (
        MoveCheck.ALLOWED
    )
    assert (
        wf.check_move("translate", "done", "refine", "dispatcher") is MoveCheck.ALLOWED
    )
    assert wf.check_move("translate", "refine", "refine", "owner") is MoveCheck.ALLOWED
    assert (
        wf.check_move("needs-input", "translate", "translate", "owner")
        is MoveCheck.ALLOWED
    )


def test_incidents_workflow_transitions_and_outcomes() -> None:
    wf = parse_workflow(incidents())
    assert wf.start == "active"
    assert wf.slugs == (
        "active",
        "synthesize",
        "observe",
        "audit",
        "follow-up",
        "needs-input",
        "done",
    )
    assert [lane.slug for lane in wf.lanes if lane.display == "rail"] == ["done"]
    assert wf.check_move("active", "synthesize", None, "owner") is MoveCheck.ALLOWED
    # Direct active -> audit path for scheduled postmortem mining cards.
    assert wf.check_move("active", "audit", None, "owner") is MoveCheck.ALLOWED
    assert wf.check_move("active", "audit", None, "dispatcher") is MoveCheck.WRONG_KIND
    assert (
        wf.check_move("synthesize", "observe", "active", "dispatcher")
        is MoveCheck.ALLOWED
    )
    assert (
        wf.check_move("synthesize", "observe", "active", "owner")
        is MoveCheck.ALLOWED
    )
    assert (
        wf.check_move("synthesize", "observe", "active", "agent")
        is MoveCheck.WRONG_KIND
    )
    assert wf.check_move("observe", "audit", "synthesize", "owner") is MoveCheck.ALLOWED
    assert (
        wf.check_move("audit", "follow-up", "observe", "dispatcher")
        is MoveCheck.ALLOWED
    )
    assert wf.check_move("audit", "observe", "observe", "owner") is MoveCheck.ALLOWED
    assert wf.check_move("follow-up", "audit", "audit", "owner") is MoveCheck.ALLOWED
    assert wf.check_move("follow-up", "observe", "audit", "owner") is MoveCheck.ALLOWED
    assert (
        wf.check_move("needs-input", "synthesize", "synthesize", "owner")
        is MoveCheck.ALLOWED
    )
    assert (
        wf.check_move("needs-input", "audit", "synthesize", "owner")
        is MoveCheck.ALLOWED
    )
    assert workflow_json(wf)["outcomes"] == {
        "synthesize": {
            "done": "observe",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
        "audit": {
            "done": "follow-up",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
    }


def test_projects_workflow_transitions_and_outcomes() -> None:
    wf = parse_workflow(projects())
    assert wf.start == "planned"
    assert wf.slugs == (
        "backlog",
        "planned",
        "plan",
        "in-progress",
        "waiting",
        "check-in",
        "review",
        "needs-input",
        "done",
    )
    assert [lane.slug for lane in wf.lanes if lane.display == "rail"] == [
        "backlog",
        "done",
    ]
    plan_lane = wf.lane("plan")
    check_in_lane = wf.lane("check-in")
    assert plan_lane is not None and check_in_lane is not None
    assert (plan_lane.kind, plan_lane.skill, plan_lane.runner) == (
        "agent",
        "project-plan",
        "amy-worker",
    )
    assert (check_in_lane.kind, check_in_lane.skill, check_in_lane.runner) == (
        "agent",
        "project-check",
        "amy-worker",
    )
    # Owner queues planning & check-ins; dispatcher reports into review or needs-input.
    assert wf.check_move("planned", "plan", None, "owner") is MoveCheck.ALLOWED
    assert wf.check_move("planned", "plan", None, "dispatcher") is MoveCheck.WRONG_KIND
    assert wf.check_move("plan", "review", "planned", "dispatcher") is MoveCheck.ALLOWED
    assert wf.check_move("plan", "review", "planned", "owner") is MoveCheck.ALLOWED
    assert wf.check_move("plan", "review", "planned", "agent") is MoveCheck.WRONG_KIND
    assert (
        wf.check_move("plan", "needs-input", "planned", "dispatcher")
        is MoveCheck.ALLOWED
    )
    assert wf.check_move("in-progress", "check-in", "review", "owner") is (
        MoveCheck.ALLOWED
    )
    assert wf.check_move("waiting", "check-in", "review", "owner") is MoveCheck.ALLOWED
    assert (
        wf.check_move("check-in", "review", "in-progress", "dispatcher")
        is MoveCheck.ALLOWED
    )
    assert (
        wf.check_move("check-in", "review", "in-progress", "owner")
        is MoveCheck.ALLOWED
    )
    assert (
        wf.check_move("check-in", "review", "in-progress", "agent")
        is MoveCheck.WRONG_KIND
    )
    assert (
        wf.check_move("check-in", "needs-input", "in-progress", "dispatcher")
        is MoveCheck.ALLOWED
    )
    # Review gate returns to active execution, waiting, or another agent pass.
    for target in ("in-progress", "waiting", "plan", "check-in"):
        assert wf.check_move("review", target, "plan", "owner") is MoveCheck.ALLOWED
    # Wildcard owner lanes + needs-input returns.
    for target in ("backlog", "planned", "in-progress", "waiting", "done"):
        assert wf.check_move("plan", target, "planned", "owner") is MoveCheck.ALLOWED
    assert wf.check_move("needs-input", "plan", "plan", "owner") is MoveCheck.ALLOWED
    assert (
        wf.check_move("needs-input", "check-in", "plan", "owner") is MoveCheck.ALLOWED
    )
    assert (
        wf.check_move("needs-input", "check-in", "check-in", "owner")
        is MoveCheck.ALLOWED
    )
    assert workflow_json(wf)["outcomes"] == {
        "plan": {
            "done": "review",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
        "check-in": {
            "done": "review",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
    }


def test_personal_workflow_lanes_and_transitions() -> None:
    wf = parse_workflow(personal())
    assert wf.start == "inbox"
    assert wf.slugs == (
        "inbox",
        "backlog",
        "up-next",
        "in-progress",
        "waiting",
        "done",
    )
    assert [lane.kind for lane in wf.lanes] == [
        "queue",
        "queue",
        "queue",
        "queue",
        "waiting",
        "done",
    ]
    assert [lane.slug for lane in wf.lanes if lane.display == "rail"] == ["done"]
    assert wf.owners == ("owner",)
    assert wf.dispatchers == ("dispatcher",)
    assert wf.outcomes == ()

    # Owner moves freely between any two distinct lanes.
    for lane_from, lane_to in permutations(wf.slugs, 2):
        assert wf.check_move(lane_from, lane_to, None, "owner") is MoveCheck.ALLOWED

    # Unlisted actor names (including "agent" and "agent:amy-capture") count as agent.
    assert wf.actor_kind("agent") == "agent"
    assert wf.actor_kind("agent:amy-capture") == "agent"

    # Agents may move from inbox only into backlog or up-next.
    assert wf.check_move("inbox", "backlog", None, "agent") is MoveCheck.ALLOWED
    assert wf.check_move("inbox", "up-next", None, "agent") is MoveCheck.ALLOWED
    for target in ("in-progress", "waiting", "done"):
        assert wf.check_move("inbox", target, None, "agent") is MoveCheck.WRONG_KIND
    for lane_from in ("backlog", "up-next", "in-progress", "waiting", "done"):
        for lane_to in wf.slugs:
            if lane_from == lane_to:
                continue
            assert wf.check_move(lane_from, lane_to, None, "agent") is (
                MoveCheck.WRONG_KIND
            )


# Lengths are counted in code points


def test_lengths_are_counted_in_code_points() -> None:
    data = document_review()
    lane(data, "drafted")["name"] = "\U0001f600" * 40  # 160 bytes in UTF-8
    lane(data, "revising")["skill"] = "\u00e9" * 100
    data["actors"]["owner"] = ["owner", "\u00e9" * 100]
    workflow = parse_workflow(data)
    assert workflow.lanes[0].name == "\U0001f600" * 40
    assert workflow.lanes[2].skill == "\u00e9" * 100
    lane(data, "drafted")["name"] = "\U0001f600" * 41
    with pytest.raises(InvalidValue, match=r"^workflow\.lanes\[0\]\.name"):
        parse_workflow(data)


def test_actor_names_are_at_most_100_code_points() -> None:
    data = document_review()
    data["actors"]["owner"] = ["owner", "o" * 101]
    with pytest.raises(InvalidValue, match=r"^workflow\.actors\.owner\[1\]"):
        parse_workflow(data)
    data["actors"]["owner"] = ["owner", "o" * 100]
    assert parse_workflow(data).owners[1] == "o" * 100


# skills_by_type


def test_skills_by_type_parsing_and_forms() -> None:
    data = document_review()
    lane(data, "revising")["skills_by_type"] = {
        "change": "revise-change",
        "duty:*": {"skill": "revise-duty"},
        "note": {"skill": "revise-note", "runner": "fast-writer"},
        "other": {"skill": "revise-other", "runner": None},
    }
    wf = parse_workflow(data)
    revising = wf.lane("revising")
    assert revising is not None
    assert revising.skills_by_type == (
        ("change", SkillRoute("revise-change")),
        ("duty:*", SkillRoute("revise-duty")),
        ("note", SkillRoute("revise-note", "fast-writer")),
        ("other", SkillRoute("revise-other", None)),
    )
    full = workflow_json(wf)
    assert full["lanes"][2]["skills_by_type"] == {
        "change": {"skill": "revise-change", "runner": None},
        "duty:*": {"skill": "revise-duty", "runner": None},
        "note": {"skill": "revise-note", "runner": "fast-writer"},
        "other": {"skill": "revise-other", "runner": None},
    }
    short = workflow_data(wf)
    assert short["lanes"][2]["skills_by_type"] == {
        "change": "revise-change",
        "duty:*": "revise-duty",
        "note": {"skill": "revise-note", "runner": "fast-writer"},
        "other": "revise-other",
    }
    assert parse_workflow(full) == wf
    assert parse_workflow(short) == wf


def test_empty_or_null_skills_by_type_on_agent_lane_is_unset() -> None:
    empties: tuple[Any, ...] = (None, {})
    for empty in empties:
        data = document_review()
        lane(data, "revising")["skills_by_type"] = empty
        wf = parse_workflow(data)
        revising = wf.lane("revising")
        assert revising is not None and revising.skills_by_type == ()
        assert workflow_json(wf)["lanes"][2]["skills_by_type"] is None
        assert "skills_by_type" not in workflow_data(wf)["lanes"][2]


@pytest.mark.parametrize(
    ("lane_slug", "value"),
    [
        ("drafted", {"change": "s"}),
        ("drafted", {}),
        ("open-for-comment", {"change": "s"}),
        ("awaiting-decision", {"change": "s"}),
        ("decided", {"change": "s"}),
    ],
)
def test_skills_by_type_refused_on_non_agent_lanes(
    lane_slug: str, value: Any
) -> None:
    data = document_review()
    lane(data, lane_slug)["skills_by_type"] = value
    with pytest.raises(InvalidValue, match=r"skills_by_type.*agent"):
        parse_workflow(data)


@pytest.mark.parametrize(
    "bad_routes",
    [
        ["change"],
        "change",
        {f"type-{i}": "skill" for i in range(51)},
        {"": "skill"},
        {"   ": "skill"},
        {"a\nb": "skill"},
        {"p" * 101: "skill"},
        {"change": None},
        {"change": 42},
        {"change": []},
        {"change": ""},
        {"change": "  "},
        {"change": "a\nb"},
        {"change": "s" * 101},
        {"change": {}},
        {"change": {"runner": "r"}},
        {"change": {"skill": None}},
        {"change": {"skill": ""}},
        {"change": {"skill": "a\nb"}},
        {"change": {"skill": "s" * 101}},
        {"change": {"skill": "s", "runner": ""}},
        {"change": {"skill": "s", "runner": "a\nb"}},
        {"change": {"skill": "s", "runner": "r" * 101}},
        {"change": {"skill": "s", "extra": "x"}},
    ],
)
def test_skills_by_type_validation_refusals(bad_routes: Any) -> None:
    data = document_review()
    lane(data, "revising")["skills_by_type"] = bad_routes
    with pytest.raises(InvalidValue) as caught:
        parse_workflow(data)
    assert str(caught.value).startswith("workflow.lanes[2].skills_by_type")


def test_skills_by_type_accepts_fifty_entries() -> None:
    data = document_review()
    lane(data, "revising")["skills_by_type"] = {
        f"duty:t{i}": f"skill-{i}" for i in range(50)
    }
    wf = parse_workflow(data)
    revising = wf.lane("revising")
    assert revising is not None and len(revising.skills_by_type) == 50


def test_resolve_skill_runner_exact_then_glob_then_fallback() -> None:
    lane_def = LaneDef(
        slug="process",
        name="Process",
        kind="agent",
        skill="default-skill",
        runner="default-runner",
        skills_by_type=(
            ("duty:*", SkillRoute("duty-glob")),
            ("duty:m*", SkillRoute("duty-m", "m-runner")),
            ("duty:morning", SkillRoute("duty-exact")),
            ("inbox:email", SkillRoute("email-skill", "restricted")),
        ),
    )
    # Exact match beats earlier glob patterns.
    assert lane_def.resolve_skill_runner("duty:morning") == (
        "duty-exact",
        "default-runner",
    )
    # Glob patterns match in declared order (`duty:*` comes before `duty:m*`).
    assert lane_def.resolve_skill_runner("duty:monday") == (
        "duty-glob",
        "default-runner",
    )
    # Case-sensitive glob matching.
    assert lane_def.resolve_skill_runner("Duty:monday") == (
        "default-skill",
        "default-runner",
    )
    # Runner override works when specified.
    assert lane_def.resolve_skill_runner("inbox:email") == (
        "email-skill",
        "restricted",
    )
    # Unmatched or empty/None falls back to lane defaults.
    assert lane_def.resolve_skill_runner("change") == (
        "default-skill",
        "default-runner",
    )
    assert lane_def.resolve_skill_runner("") == ("default-skill", "default-runner")
    assert lane_def.resolve_skill_runner(None) == ("default-skill", "default-runner")


def test_minimal_workflow_defaults_and_step2_rules() -> None:
    wf = parse_workflow(
        {
            "start": "inbox",
            "lanes": [
                {"slug": "later", "kind": "queue", "display": "rail"},
                {"slug": "inbox", "kind": "queue"},
                {"slug": "process", "kind": "agent", "skill": "amy-process"},
                {"slug": "done", "kind": "done", "display": "rail"},
            ],
            "transitions": [{"from": "inbox", "to": "process", "by": ["agent"]}],
            "outcomes": {"process": {"done": "done"}},
        }
    )
    assert (wf.owners, wf.dispatchers) == (("owner",), ("dispatcher",))
    assert [lane.name for lane in wf.lanes] == ["later", "inbox", "process", "done"]
    assert wf.actor_kind("owner") == "owner"
    assert wf.actor_kind("dispatcher") == "dispatcher"
    assert wf.actor_kind("agent:x") == "agent"

    # Owner moves freely between any two distinct valid lanes.
    for lane_from, lane_to in permutations(wf.slugs, 2):
        assert wf.check_move(lane_from, lane_to, None, "owner") is MoveCheck.ALLOWED
    assert wf.check_move("inbox", "inbox", None, "owner") is MoveCheck.NO_TRANSITION
    assert wf.check_move("inbox", "missing", None, "owner") is MoveCheck.NO_TRANSITION

    # Outcomes imply dispatcher moves even without a transition row.
    assert wf.check_move("process", "done", None, "dispatcher") is MoveCheck.ALLOWED
    assert wf.check_move("process", "done", None, "agent") is MoveCheck.WRONG_KIND
    assert wf.check_move("inbox", "process", None, "agent") is MoveCheck.ALLOWED
    assert wf.check_move("inbox", "process", None, "dispatcher") is (
        MoveCheck.WRONG_KIND
    )
    assert wf.check_move("later", "process", None, "dispatcher") is (
        MoveCheck.NO_TRANSITION
    )


def test_partial_actors_default_and_explicit_empty_stays_empty() -> None:
    only_owner = parse_workflow(
        {
            "start": "todo",
            "lanes": [
                {"slug": "todo", "kind": "queue"},
                {"slug": "done", "kind": "done"},
            ],
            "actors": {"owner": ["alice"]},
        }
    )
    assert (only_owner.owners, only_owner.dispatchers) == (("alice",), ("dispatcher",))
    assert workflow_data(only_owner)["actors"] == {"owner": ["alice"]}
    assert parse_workflow(workflow_data(only_owner)) == only_owner

    opted_out = parse_workflow(
        {
            "start": "todo",
            "lanes": [
                {"slug": "todo", "kind": "queue"},
                {"slug": "done", "kind": "done"},
            ],
            "actors": {"owner": [], "dispatcher": []},
        }
    )
    assert (opted_out.owners, opted_out.dispatchers) == ((), ())
    assert opted_out.actor_kind("owner") == "agent"
    assert opted_out.actor_kind("dispatcher") == "agent"
    assert workflow_data(opted_out)["actors"] == {"owner": [], "dispatcher": []}
    assert parse_workflow(workflow_data(opted_out)) == opted_out
