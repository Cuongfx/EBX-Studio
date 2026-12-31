from ebx_studio.core.program import Program, RestStep
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.storage.assignments import Assignment, AssignmentStore

LIMITS = ChannelLimits(1.9, 3.7, 10)


def item(channel, name="A"):
    return Assignment("T", channel, name, Program((RestStep(5),)), LIMITS, "cell")


def test_assignments_survive_a_restart(tmp_path):
    path = tmp_path / "assignments.json"
    store = AssignmentStore(path)
    store.save([item(3), item(1)])
    store.save([item(3, "B")])
    store.remove("T", 7)  # nothing there
    again = AssignmentStore(path)
    assert again.of_tester("T") == [item(1), item(3, "B")]
    again.remove("T", 1)
    assert AssignmentStore(path).get("T", 1) is None
